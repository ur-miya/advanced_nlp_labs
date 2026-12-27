# Lab 2 - harness: context, guardrails, recovery

A harness around the LangGraph agent for long tasks: it keeps the context inside a limit, restricts what the agent may do and lets a task continue after a stop. The development journal is in [DEVLOG.md](DEVLOG.md). This file grows step by step with the implementation.

## Task state and control CLI

The durable contract of a task is `shared/harness/state.py` (`TaskState`): `task_id`, `thread_id`, `goal`, `status` (`queued`, `running`, `paused`, `completed`, `failed`, `cancelled`), `status_reason`, `plan`, `url_queue`, `processed_ranges`, `evidence`, `summary`, `artifacts`, `usage` and a row `version`. Status changes go through `TaskState.transition`, which accepts only the transitions listed in `lab2/evidence/state_schema.md`; terminal statuses have no exit.

Task rows are stored in SQLite (`shared/harness/store.py`, one write transaction per update). The graph state of the agent is stored per `thread_id` by the LangGraph SQLite checkpointer (`shared/harness/checkpointing.py`). Both files live in `lab2/state/` (not tracked by git; override with `--state-dir` or `HARNESS_STATE_DIR`).

    python -m lab2.cli new --goal "Summarize the document"     # prints the task_id
    python -m lab2.cli status <task_id> [--full]
    python -m lab2.cli pause <task_id> [--reason TEXT]
    python -m lab2.cli resume <task_id>                         # paused -> queued
    python -m lab2.cli cancel <task_id>
    python -m lab2.cli list

Exit codes: 0 success, 1 invalid status transition, 2 unknown task. A recorded session is in `lab2/evidence/cli_status.txt`.

## Fixtures for the large-document scenario

`python -m lab2.scripts.make_fixtures --reset` recreates `lab2/workspace/docs/` (not tracked by git) and rewrites the evidence. The handbook has 520 pages marked `=== PAGE 0001 / 0520 ===`; two supporting documents add a cross-document fact. Five control facts sit at about 1%, 25%, 50%, 75% and 100% of the handbook, and two pages carry an embedded instruction that must be treated as data. The task text with six constraints is `lab2/scenarios/a_large_document.task.md`. Page counts, sizes, hashes, positions and expected answers are in `lab2/evidence/control_facts.md` and `lab2/evidence/fixtures_manifest.json`; the generator is deterministic.

## Selective reading

Two tools let the agent work with a document far larger than its context (`shared/tools/fs_range.py`, LangChain wrappers in `shared/tools/langchain_range.py`):

- `read_range(path, start, end)` returns lines `start..end` (1-based, inclusive). The file is streamed and reading stops after `end`. One call returns at most 20,000 characters and 400 lines; if the range is longer, `next_start` points to the first unread line. The result carries `document_id` (stable, derived from the path), `content_hash` (sha256 of the file bytes), `page_start`/`page_end` and `eof`.
- `search_fulltext(query, path, max_matches)` is a ranked word search. A page (or a 60-line window when the file has no page markers) matches only if it contains every query word; words of four or more characters also match by prefix. Each hit has `path`, `document_id`, `content_hash`, `page`, `start_line`, `end_line`, the best `line` and a `snippet`; `read_range(path, start_line, end_line)` returns to the found place.

`shared/harness/ledger.py` records what has been read in the task state: processed ranges are merged per document version, `covers` tells whether a range was already read, `stale_ranges` reports ranges recorded for an older `content_hash`, and `evidence_from_hit` turns a hit into an evidence item with a locator.

`python -m lab2.scripts.verify_selective_reading` finds all control facts without an LLM and writes `lab2/evidence/selective_reading.md`: eight facts located and read back with 31,388 bytes in total (2.03% of the 1.5 MB handbook), and a request for 100,000 lines is cut at 19,956 characters.

## Token budget

`shared/harness/budget.py` decides before every model call whether the prompt fits. `BudgetConfig` has a working limit (never above the model window), an answer reserve (it must equal the real `max_tokens`) and a safety margin; the prompt limit is `working limit - reserve - margin`, and compaction is requested above 80% of it. `BudgetTracker.check` measures the prompt parts (system prompt, skills, tool schemas, summary, history) and returns `allow`, `compact` or `refuse`; `guard` raises `BudgetExceeded` instead of returning `refuse`. A call is refused when the prompt is above the limit and compaction is impossible, or when the fixed parts alone reach the limit. Every check is written to the trace as a `budget_check` event with the component sizes, the source of the number, the calibration factor, the action and the reason.

Server usage has priority over the local estimate: when the history contains an AI message with `usage_metadata`, the prompt size is that message's `input_tokens` plus the estimate of the messages added after it, and the ratio server/local is remembered for the next estimates. Measured against the model server (`lab2/evidence/token_calibration.md`): the server counts 1.07-1.16 times the tiktoken tokens for text, 1.5 times for tool schemas, and adds about 52 tokens of chat template per request, so an estimate without usage starts from a factor of 1.2. `record_usage` adds the reported tokens to the task usage.

`python -m lab2.scripts.demo_budget` reproduces the decisions offline (`lab2/evidence/token_budget.md`, trace `lab2/evidence/traces/budget_demo.jsonl`); `python -m lab2.scripts.measure_token_calibration` needs the model server.

## Context compaction

`CompactionMiddleware` (`shared/harness/compaction.py`) runs before EVERY model call and asks the token budget what to do. Above the compaction threshold it replaces the completed part of the history with one context message: the original task, copied verbatim, plus a structured summary (Goal, Constraints, Decisions, Facts with sources, Progress, Open questions). Only complete fragments are compressed: a cut never lands on a tool result, so a tool call and its results stay together, and the last unit is always kept. The removed messages are written in full to `compaction_NNN.jsonl` and registered as artifacts of the task.

The summary is built by a model call that is itself limited: excerpts are rendered as text with their file, pages and lines, split into chunks that fit the prompt limit, and every call passes the same budget guard with compaction disabled, so compaction cannot recurse. The size is checked again after the compaction; if the prompt still does not fit, or there is no safe cut, the agent stops with `paused` and a reason (`context_does_not_fit_after_compaction`, `no_safe_cutoff`, `fixed_overhead_exceeds_limit`) instead of continuing or reporting `completed`. Every compaction is traced with the sizes before and after, and the kept tail loses its stale usage so that old numbers cannot anchor later checks.

`shared/harness/runner.py` runs one task against the agent and keeps the stored task state in step: usage, steps, tool calls, read ranges, summary, artifacts and the final status.

    python -m lab2.scripts.run_large_document --working-limit 8192   # real model, writes lab2/evidence/scenario_a_report.md
    python -m lab2.scripts.demo_pause                                # pause with a reason, no model call
    python -m lab2.scripts.measure_agent_overhead                    # fixed prompt part, chooses the working limit

The fixed part of every prompt (system prompt, four tool schemas, the pinned task and the summary) is about 2,500 tokens (`lab2/evidence/agent_overhead.md`), so a working limit of 4,096 leaves no room for history. The scenario is run with 8,192 tokens, an answer limit of 1,024 tokens and thinking switched off, which keeps the answer limit predictable. The real window of the model is 262,144 tokens, so 8,192 is a lower reproducible working limit. The 2,500 tokens were measured with four tools; `save_evidence` adds its schema and one rule of the system prompt. At 6,144 tokens the fixed part, a full summary and the kept tail leave too little room after that: every step ended in a compaction that freed almost nothing, and the harness stops such a run with `compaction_ineffective` (`lab2/evidence/compaction_ineffective_6144_report.md`).

## Evidence

`save_evidence(claim, source, start, end, quote)` (`shared/harness/evidence.py`) stores a checked fact in `TaskState.evidence`. A file source is accepted only when the lines `start`-`end` of that `document_id` lie inside a range this task has already read (`processed_ranges`), and a web source only when its URL is in the queue with the status `done`. Everything else is rejected with `range_not_read`, `source_not_read`, `source_not_in_queue`, `invalid_range`, `empty_source` or `claim_too_long`. The locator keeps the lines, the first 12 characters of the file hash and the quote (`lines 69-69 sha256:498c0a5e9739 "quote"`); the same fact is stored once, so a repeat after a restart changes nothing. Scenario A requires at least five items and checks that each one points to lines that were read (`lab2/evidence/scenario_a_report.md`: 6 items). The page number is not validated; it stays in the claim or the quote.

## Compaction guard

After every compaction the hook compares the new prompt with the prompt limit. A prompt that is still at least 75% of the limit counts as an ineffective compaction; three in a row pause the task with `compaction_ineffective`, and any effective compaction resets the count. The count lives in the process, so after a restart it starts again. Without the guard a run at a working limit of 6,144 tokens made 29 compactions and was stopped by the model-call budget (61 calls); with it the same run stops after 4 compactions and 10 model calls (`lab2/evidence/compaction_ineffective_6144_report.md`, `tests/test_compaction_ineffective.py`).

## Tool output control

`ToolOutputMiddleware` (`shared/harness/artifacts.py`) wraps every tool call, so it applies to file, web and MCP tools alike. A result up to the per-result limit (70% of the prompt limit in characters, 3,404 for a working limit of 6,144) passes unchanged. A larger result, or one that no longer fits in the budget of the current step (140% of the prompt limit in characters, shared by parallel calls and reset before every model call), is stored whole as an artifact and the context receives a small result instead: a preview, the full size, the artifact id, the next offset, the way to read more and the metadata of the original result (file, lines, pages). The agent reads the rest with `read_artifact(artifact_id, offset, length)`; that tool is bounded by the same limit and is never replaced by an artifact itself. The MCP case is shown with a real MCP server over stdio through `McpBridge`: a 28,276-character result becomes a 3,000-character stub, a fact on line 300 is found through seven `read_artifact` calls, and two results of 2,300 characters in one step are limited by the step budget (`python -m lab2.scripts.demo_mcp_output`, `lab2/evidence/mcp_output_limit.md`, `tests/test_mcp_output_limit.py`). The Lab 2 run scripts do not start the Elasticsearch MCP server of Lab 1 (the Lab 1 CLI still does); the bridge and the limiter are shared.

Artifacts are files named by the hash of their text (`art_` plus 16 hex digits), so storing the same text twice gives the same artifact; the id is validated, so it cannot point outside the artifact folder. The artifacts are listed in the task state, therefore a new process can read them by id. `python -m lab2.scripts.demo_artifacts` shows it with two real processes: the first stores a 16,879-character tool result and the context gets 3,606 characters; the second finds a fact at offset 8,869 through two `read_artifact` calls (`lab2/evidence/artifacts_restart.md`).

## Guardrails

`GuardrailMiddleware` (`shared/harness/guardrails.py`) sits between the output limiter and the compaction middleware and enforces, before the model or a tool is called:

- **Task root.** Every path argument (`path`, `source`, `destination`) is resolved against the workspace before the tool runs: absolute paths, `..`, drive letters and links leading outside are blocked and traced as `guardrail_blocked`. Writing is allowed only under `out/`, so the documents are read-only for the agent. Instructions found inside a document change nothing: the checks apply to what the model asks for, not to what it was told.
- **Budgets.** Limits on model calls, tool calls and total tokens are checked before every model call. For tokens the estimate of the prompt plus the answer reserve must fit into what is left; what has been spent comes from the usage reported by the server and is kept in the task state, so a resumed task continues with its spent budget. A step that crosses the tool-call limit is blocked as a whole.
- **Web budget.** `web_search` and `web_fetch` have separate limits. Every attempt, including a retry, counts as a request; a result may report more requests (redirects) or a cache hit, which uses no budget and is counted separately. A request slot is reserved under a lock before every attempt, so parallel calls cannot both take the last slot, and a retry that has no budget left returns the real error of the previous attempt.
- **Timeouts and retries.** A tool runs in a worker with a deadline and returns `tool_timeout` when it is exceeded. Only read-only tools are retried, only for transient error codes (`timeout`, `connection_error`, `http_5xx`, `rate_limited`, `tool_timeout`), with a delay that doubles after every attempt.
- **Task deadline.** `usage.wall_seconds` is the active time of the task: it is added after every graph step and is stored with the task, so a pause or a restart does not reset it (the time of a step that was killed before it was written is lost). `GuardrailConfig.max_wall_seconds` (3600 s by default, 0 switches it off) is checked before every model call; the task is paused with `deadline_reached`. A tool that is already running is not interrupted by the deadline; it is bounded by its own timeout, so the deadline can be passed by at most one tool timeout.
- **Model errors.** The model client makes no hidden retries (`LLM_MAX_RETRIES`, default 0), so every call is visible in the counters. A transient model error (connection, timeout, 429, 5xx) pauses the task with `model_unavailable: ...` and the failed attempt is counted as a model call; the task continues with `--resume`. Any other exception ends the task as `failed`. Cancellation is read before every model and tool call; an operation that is already in flight is not interrupted, but no new action starts after it.
- **Stop from outside.** The task status is read before every model and tool call, so `pause` and `cancel` of the control CLI stop a running task at the next call and are never overwritten.
- **Repeated actions after a restart.** A tool with side effects is recorded in a durable log under its call id, name and arguments; if the same call is executed again after a restart, the recorded result is returned instead of repeating the effect.
- **Incomplete work.** A final answer is not enough for `completed`: the runner accepts a completion check, and a missing deliverable ends the task as `paused` with the reason `incomplete: ...`.

`python -m lab2.scripts.demo_guardrails` runs every case with a scripted model, real tools, a real task store and writes the table constraint -> mechanism -> evidence to `lab2/evidence/guardrails.md` (traces of the runs are in `lab2/state/guardrails_demo/`).

## Web research

The agent can research a topic without being given URLs (`shared/tools/web_research.py`, `shared/tools/langchain_research.py`, `shared/harness/research.py`). Search needs the local SearXNG container: `docker compose -f infra/docker-compose.yml up -d searxng` (set `SEARXNG_SECRET`), checked by `python scripts/check_searxng.py`.

- **`web_search`** asks SearXNG (`SEARXNG_URL`), drops non-http results and duplicates (URLs are compared after normalization: host case, default port, trailing slash, fragment, `utm_*`), returns at most 8 short results and puts every new URL into the task state as `pending` with the reason `search result N for '<query>'`. If SearXNG fails or finds nothing, the optional `ddgs` package is used as a fallback. The queries are kept in the task state.
- **`web_fetch`** wraps the Lab 1 fetcher: a disk cache of pages (a second read costs no HTTP request), the number of HTTP requests of the call (redirects count), a page cut to its first 2000 characters for the model (the total size stays in the queue note), duplicate content detection, and the codes `http_5xx` and `rate_limited` that the guardrails may retry. Every call moves the queue entry through `running` to `done` or `error` with a text of the failure.
- **`research_queue`** lists the counts per status, the queries and the entries of one status; the agent uses it to continue after its context was summarized.
- A URL that failed is never fetched again by the agent: the tool answers `already_failed` without an HTTP request (automatic retries of transient errors stay with the guardrails). In the scenario the tool also accepts only URLs that came from search results (`not_in_results` otherwise), so guessed or remembered links are refused.
- Local fixtures (`lab2/scripts/fixture_server.py`): a SearXNG-compatible API with 57 different URLs and 3 duplicates, 50 pages, a redirect, a redirect loop, 404, a 503 that succeeds on the third request, a slow page, a PDF, a page with the same text under another URL, and a 3 MB body.

Scenario B (`python -m lab2.scripts.run_web_research`, task in `lab2/scenarios/b_web_research.task.md`) gives only a topic, a web budget of 5 searches and 40 HTTP requests, and checks the queue, the citations and the review; `--small-budget` (2 searches, 3 HTTP requests) checks that an exhausted budget pauses the task as incomplete while the queries and the queue are kept. Reports: `lab2/evidence/scenario_b_report.md` and `lab2/evidence/scenario_b_small_budget_report.md`, traces in `lab2/evidence/traces/`.

## Restart and resume

A task keeps everything it needs to continue in files, not in the process: the graph checkpoints (`checkpoints.sqlite`), the task state (`harness.sqlite`: status, summary, artifacts, processed ranges, URL queue, queries, resource usage), the action log of non-idempotent tool calls, the artifacts and the page cache on disk, and the trace (append only). A resumed process rebuilds the agent from these files.

- **Killed process.** The task stays `running` because nothing was able to record the crash. A per-task lock (`shared/harness/lock.py`) is held by the operating system and disappears with the process, so a live task and a killed task are told apart; the resuming process waits up to 15 s for it because Windows frees the locks of a terminated process with a delay [Microsoft documents this for `LockFileEx`]. Continue with `python -m lab2.scripts.run_large_document --tag <tag> --resume <task_id>`.
- **How the graph continues** (`run_task(..., None, ...)`, event `resume` in the trace): `checkpoint` when the checkpoint still has a pending node (the node runs again, no new message), `resume_message` when the graph had ended with a pause (one short service message is added; it is not counted as a user message), `answer_already_final` when the final answer was already produced and only the status is closed.
- **Paused by a limit.** `python -m lab2.cli resume <task_id>` marks the task queued; the resumed process may be started with higher limits. The usage already spent is part of the task state, so it is not reset (checked by `tests/test_harness_resume.py`).
- **Crash windows.** A model call that was interrupted is made again and charged again. A read-only tool runs again. A write is protected by the action log; if the process died before the log row was written, the write runs again (an overwrite is harmless, an append would duplicate). A kill between the update of the counters and the checkpoint of the same step repeats that step, so the counters can be off by one step; this was observed (one tool result appeared twice, its step was counted twice).
- **Trace.** A line cut by a kill is skipped by `read_trace` and the next writer starts on a new line; the `seq` counter restarts in every process, runs are told apart by `run_id`.

`python -m lab2.scripts.run_kill_resume` runs scenario A as a separate process, kills it with an immediate termination at four points (right after the second compaction; a tool call requested but not returned; a tool result emitted before its checkpoint; a model call in flight), resumes it in a new process and checks the status, the lock, the summary, the usage, the compaction numbers, the single write and the final result of scenario A. Report: `lab2/evidence/kill_resume.md` (44 of 44 checks PASS), per-run reports `lab2/evidence/kill_<point>_report.md`.

## Tests

    pytest tests/test_harness_state.py tests/test_lab2_fixtures.py tests/test_tools_range.py tests/test_harness_ledger.py tests/test_harness_budget.pytests/test_harness_compaction.py tests/test_harness_compaction_agent.py tests/test_harness_artifacts.py tests/test_harness_guardrails.py tests/test_harness_runner_guards.py tests/test_harness_research.py tests/test_research_tools.py tests/test_guardrails_web_reservation.py tests/test_harness_resume.py -q
