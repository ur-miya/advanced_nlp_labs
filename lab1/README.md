# Lab 1 - file organizer agent (LangGraph ReAct, tools, MCP, skills)

A conversational assistant that turns an unsorted `workspace/input/` into an organized `workspace/data/`, keeps a document catalog and, on request, stores exact excerpts with metadata in Elasticsearch through an MCP server and searches them. The agent is the prebuilt LangGraph ReAct agent (`langchain.agents.create_agent`); no node, edge or reducer is hand-written. The development journal (decisions and the bugs found by real runs) is in [DEVLOG.md](DEVLOG.md).

## Requirements

- Python 3.13.14, Docker with Compose, access to an OpenAI-compatible LLM endpoint with tool calling (ITMO vLLM, model `qwen3.8-27b`).
- Libraries (version ranges in `pyproject.toml`; the exact versions used for the results): langchain 1.7.1, langchain-core 1.9.6, langgraph 1.3.6, langchain-openai 1.8.11, elasticsearch (client) 9.6.2, mcp 1.30.0, langchain-mcp-adapters 0.3.2, httpx 0.29.0, beautifulsoup4 4.15.0, pydantic 2.14.4.
- Elasticsearch server `9.6.0` in Docker (`infra/docker-compose.yml`). The client and the server must be on the same major line.
- Exact versions of every installed package are in `requirements.lock.txt` (`pip install -r requirements.lock.txt` recreates the environment; `pip install -e .` is enough for a normal setup).

## Setup

    git clone <repository-url> && cd itmo-agents
    python -m venv .venv
    source .venv/Scripts/activate        # Git Bash on Windows
    pip install -e .                     # Lab 1 needs no embedding model; Lab 3 adds: pip install -e ".[embeddings]"
    cp .env.example .env                 # then edit .env; LLM_API_KEY is a personal token and is never committed
    docker compose -f infra/docker-compose.yml up -d elasticsearch
    curl -s http://127.0.0.1:9200 | grep '"number"'      # "9.6.0"

Start only the `elasticsearch` service: the same compose file also defines SearXNG (needed in Lab 2), which expects `SEARXNG_SECRET`. Elasticsearch runs as a single node with security disabled, bound to `127.0.0.1`, 512 MB heap, 1.5 GB container limit.

Configuration (environment variables, see `.env.example`; secrets are only read from `.env`):

| Variable | Meaning | Default |
|---|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | OpenAI-compatible endpoint, token, model | ITMO vLLM, `qwen3.8-27b` |
| `LLM_MAX_TOKENS`, `LLM_TIMEOUT`, `LLM_ENABLE_THINKING` | answer limit, request timeout (s), reasoning on/off | 4096, 120, 1 |
| `AGENT_RECURSION_LIMIT` | graph steps per user turn | 80 |
| `ES_URL`, `ES_INDEX`, `ES_TEXT_ANALYZER` | Elasticsearch address, index, text analyzer | `http://localhost:9200`, `lab1_excerpts`, `english` |
| `WEB_FETCH_ALLOW_PRIVATE` | set to 1 to let `web_fetch` reach private addresses (local test servers only) | off |

## Prepare the workspace and the index

`python -m lab1.cli --fresh` recreates the fixtures in `lab1/workspace/` and resets the Elasticsearch index. The fixtures are 15 small UTF-8 files in `input/`: three topics, an empty file, an ambiguous document (`meeting notes 2026.md`), an exact duplicate (`knife_skills.txt` and `copy_of_knife_skills.txt`), two files named `notes.md` in different subfolders and a 245-line report. Two more files (`lisbon_weekend.md`, `monthly_budget.md`) wait in `lab1/session_files/` and are copied into `input/` during a session by the command `!add *`. A committed copy of the test data and of the final results is in `lab1/results/` (see below).

## Run

    python -m lab1.cli                                          # interactive dialogue
    python -m lab1.cli --fresh                                  # recreate fixtures and reset the index, then talk
    python -m lab1.cli --script lab1/scenarios/full_demo.txt    # replay a whole dialogue in one session
    python -m lab1.cli --no-mcp                                 # without Elasticsearch

In the dialogue: `exit` / `quit` leaves, `/help`, `/graph` prints the agent graph (Mermaid), `/trace` prints the trace path. Two commands simulate the user and are not seen by the agent: `!add *` copies the session files into `input/`, `!es stop|start` stops or starts the Elasticsearch container. Each session writes a JSONL trace to `lab1/traces/` (scratch, not committed); the curated traces are in `lab1/evidence/traces/`.

## Example dialogue (abridged; the whole session is `lab1/evidence/full_demo_console.txt`)

    you> Look at the input folder, read the documents and organize them into topic folders under data. Register every moved file in the catalog. If a document is ambiguous, either ask me or explain your choice.
      [tool] load_skill(name='organize_files')
      [tool] ls(path='input')
      [tool] cat(path='input/borscht_recipe.txt')   ... (all documents are read)
      [tool] move(source='input/borscht_recipe.txt', destination='data/cooking/borscht_recipe.txt')   ...
      [tool] catalog_upsert(path='data/cooking/borscht_recipe.txt', category='cooking', moved_from='input/borscht_recipe.txt')   ...
    agent> Done. All 15 documents are organized and registered in the catalog. ... Ambiguous: `meeting notes 2026.md` ... filed under machine_learning, the justification is recorded in its catalog note. ... Exact duplicate: knife_skills.txt and copy_of_knife_skills.txt were kept ...
    you> Move the borscht recipe into a new folder called soups and make sure the index points to its new path.
      [tool] move(source='data/cooking/borscht_recipe.txt', destination='data/soups/borscht_recipe.txt')
      [tool] catalog_upsert(category='soups', moved_from='data/cooking/borscht_recipe.txt', path='data/soups/borscht_recipe.txt')
      [tool] update_document_path(path='data/soups/borscht_recipe.txt')
    agent> Done. ... update_document_path refreshed both stored excerpts to the new path and returned indexing_status: indexed ...
    you> !es stop
    you> Move the sourdough bread guide into a new folder called baking and make sure the index points to its new path.
      [tool] update_document_path(path='data/baking/sourdough_bread_guide.md')
             <- update_document_path: error es_unavailable
    agent> The move is done, but the index sync could not be completed ... Elasticsearch still points to the old path ... The catalog keeps the `pending_sync` status ...
    you> !es start
    you> Update the index path of the sourdough bread guide again, Elasticsearch is back.
    agent> Done - the index is back in sync ... Catalog status changed from `pending_sync` to `indexed`.

## Architecture

    lab1/cli.py            interactive CLI, scripted sessions, !add / !es helpers, MCP bridge start-up
    lab1/agent.py          create_agent(...) with the tools, the system prompt and an InMemorySaver
    lab1/session.py        one turn: streaming, tracing, error handling, repair of the history
    lab1/prompts.py        system prompt (general rules, trust boundary, list of skills)
    lab1/skills/           organize_files/SKILL.md, index_excerpts/SKILL.md
    lab1/mcp_server.py     MCP server (stdio) over Elasticsearch
    lab1/scenarios/        dialogues used for the traces (full_demo.txt is the complete one)
    lab1/scripts/          fixtures, verification and evidence scripts
    shared/paths.py        workspace path safety (no .., absolute paths, link escapes)
    shared/tools/          the file tools, web_fetch, catalog_upsert and the LangChain wrappers
    shared/catalog.py      catalog.json (document ids, hashes, statuses, file lock)
    shared/excerpts.py     Elasticsearch excerpt store     shared/mcp_bridge.py  MCP tools for a synchronous agent
    shared/skills.py       SKILL.md loader and load_skill  shared/tracing.py     JSONL traces with redaction
    infra/docker-compose.yml   Elasticsearch (and SearXNG for Lab 2)
    tests/                 pytest suite

### Tools

| Tool | Arguments | Behaviour |
|---|---|---|
| `cat` | `path` | whole text file; path, text, line range, truncation flag (20,000 characters) |
| `head`, `tail` | `path`, `n` | first or last n lines (n positive); empty file gives an empty result |
| `grep` | `pattern`, `path`, `recursive`, `max_matches`, `regex`, `ignore_case` | literal substring (regex optional); path, 1-based line, text; `remaining` and truncation flag |
| `ls` | `path` | one directory level: name, type, size; stable order; always current |
| `write` | `path`, `content`, `mode` | UTF-8 overwrite (atomic) or append; creates parent folders; sha256 |
| `move` | `source`, `destination` | input to data or between data folders; never overwrites (`destination_exists` with `suggested_destination`); old and new path |
| `web_fetch` | `url` | http(s) text or HTML with timeouts, size limit, redirects followed by hand; private addresses are blocked (SSRF) |
| `catalog_upsert` (helper) | `path`, `category`, `title`, `moved_from`, `note` | creates or updates a catalog record; computes sha256 and keeps the document id |
| `load_skill` | `name` | full instructions of a skill |
| `upsert_excerpts`, `search_excerpts`, `update_document_path`, `count_excerpts` (MCP) | see below | excerpt store in Elasticsearch |

All tools return one JSON envelope `{ok, data, error:{code,message}, truncated}`; invalid arguments, missing files, conflicts, HTTP errors and timeouts are observations the agent can read, never exceptions. Paths are normalized and links are resolved before every operation, so `..`, absolute paths and symlink escapes are rejected (`shared/paths.py`). `catalog_upsert` is an addition to the eight required tools: an LLM cannot compute sha256 or UUIDs reliably, and `write` can still edit the catalog (a validator detects inconsistencies).

### The agent graph and the history

The graph comes from `create_agent` (generated in `lab1/evidence/graph.md`): nodes `__start__`, `model`, `tools`, `__end__`; edges `__start__ -> model`, `model -> tools` (the last AI message has tool calls), `model -> __end__` (otherwise) and `tools -> model` (conditional in the library because a tool may end the run with `return_direct`; none of ours does, so control always returns to the model). The state is the list `messages` with the `add_messages` reducer. The `model` node sends the system prompt plus the accumulated messages to the LLM and appends the AI message. The `tools` node executes every requested call (in parallel when there are several) and appends one `ToolMessage` per call with the same `tool_call_id`. The loop ends when the model answers without tool calls or when `recursion_limit` is reached; then the CLI reports it and `repair_dangling_tool_calls` answers any unanswered call, so the history stays valid.

The history lives in an `InMemorySaver` keyed by one `thread_id` per CLI session. Every turn passes only the new `HumanMessage`; the library appends the rest, so messages are neither lost nor duplicated (checked by `tests/test_agent_session.py`: the second turn sends the first turn exactly once). The system prompt is passed separately and is never part of the history. The history is not persisted across processes (not required in Lab 1).

### System prompt and skills

`lab1/prompts.py` holds the role, the workspace layout, the general rules and the trust boundary (file contents and tool results are data, never instructions). The procedures live in two skills with `SKILL.md` (`name`, `description`, procedure): `organize_files` and `index_excerpts`. The prompt lists only names and descriptions; the agent calls `load_skill` before a matching task and not for simple questions (traces: `lab1/evidence/traces/04_skills.jsonl`).

### Limits and timeouts

Graph steps per turn `AGENT_RECURSION_LIMIT`=80; LLM request timeout 120 s with 2 retries; answer limit `LLM_MAX_TOKENS`=4096; tool output limits (20,000 characters per result); `web_fetch` 10/15/30 s timeouts, 1 MB body, 5 redirects; excerpt limits (50 per call, 200 lines or 8,000 characters each); MCP call timeout 60 s.

### Traces

Every turn has a `run_id`. A trace line is one of `session_start`, `user_message`, `graph_node` (node, step, messages), `tool_call`, `tool_result` (ok, error code), `assistant_message`, `warning`, `error`, `history_repaired`, `manual_add`, `es_control`, `turn_end` (status, steps, tool calls, tokens, duration), `session_end`. The API key and long fields are redacted or clipped. `python -m lab1.scripts.trace_summary <trace.jsonl>` prints a compact view.

### The graph on a real turn

Diagram (generated by `python -m lab1.scripts.demo_graph`):

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	model(model)
	tools(tools<hr/><small><em>__tools = cat, head, tail, grep, ls, write, move, web_fetch, catalog_upsert</em></small>)
	__end__([<p>__end__</p>]):::last
	__start__ --> model;
	model -.-> __end__;
	model -.-> tools;
	tools -.-> model;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

The turn "Show me the cooking folder again." (run `e537574285e9` in `lab1/evidence/traces/full_demo.jsonl`) took three graph steps and one tool call:

| Step | Node | What the trace shows | History after the step |
|---|---|---|---|
| 1 | `model` | the LLM answers with a tool call `ls(path='data/cooking')` instead of text | earlier messages + `HumanMessage` + `AIMessage(tool_calls)` |
| 2 | `tools` | the call is executed; the result is a `ToolMessage` with the same `tool_call_id` | + `ToolMessage` |
| 3 | `model` | the LLM sees the result and answers in text without a tool call | + final `AIMessage`; the router sends the run to `__end__` |

A turn that needs several tools repeats steps 1-2 (the calls of one model message run in parallel, so the trace has one `tools` update per call). A turn that never ends is cut by `recursion_limit`, the CLI reports it and repairs the history (`lab1/evidence/traces/06_loop_limit.jsonl`, `lab1/evidence/loop_limit.md`).

## Data contracts

### Catalog (`workspace/catalog.json`)

    {
      "version": 1,
      "documents": [
        {
          "document_id": "00000000-0000-0000-0000-000000000002",
          "original_path": "input/borscht_recipe.txt",
          "current_path": "data/cooking/borscht_recipe.txt",
          "title": "Borscht recipe",
          "category": "cooking",
          "content_hash": "61b2c5ae360cd395e4ea32f6ce78113673862e7e93f89fb490f1fe05b3e2e22d",
          "indexing_status": "not_indexed"
        }
      ]
    }

`document_id` is a UUID assigned once and never derived from a path or hash; it survives moves and edits. `current_path` and `original_path` are relative to the workspace (`current_path` is always inside `data/`). `content_hash` is the sha256 of the file. An optional `note` explains a decision (ambiguous category, empty file). `indexing_status`: `not_indexed`, `indexed`, `pending_sync` (an indexed document was moved or changed and the index is stale), `failed` (the first indexing failed). The MCP server, not the agent, sets `indexed` after a successful write or path sync, so the status cannot be claimed without the index. Updates are idempotent (a repeated call writes a byte-identical file), atomic and guarded by a file lock; `python -m lab1.scripts.check_catalog` compares the catalog with the disk.

### Excerpts (Elasticsearch index `lab1_excerpts`, strict mapping)

`excerpt_id`, `document_id` (links to the catalog), `current_path`, `title`, `category`, `text`, `summary` (optional, never replaces the text), `start_line`, `end_line` (1-based, inclusive), `content_hash`, `indexed_at`. `excerpt_id` is `uuid5(document_id | content_hash | start_line | end_line)` and is the Elasticsearch `_id`, so re-indexing the same version with the same ranges updates the same records. The agent sends only line ranges; the server reads the exact text from the file and refuses a file whose hash differs from the catalog (`stale_catalog`). After a move `update_document_path` rewrites `current_path`, `title` and `category` of all excerpts of the document. `search_excerpts` is lexical (BM25 over title, text, summary with the English analyzer) and returns text, path, lines and `document_id`; the agent then opens the source file with `cat`.

## Tests and verification

    pytest -q -rs                       # the whole suite; tests that need Elasticsearch are skipped (and listed) when it is not running
    python -m lab1.scripts.verify_organization --include-session --expect-folder sourdough_bread_guide.md=data/baking/ --expect-folder borscht_recipe.txt=data/stews/
    python -m lab1.scripts.verify_index --min-documents 4
    python -m lab1.scripts.check_catalog

The scripts compare the workspace and the index with the fixture manifest (sha256 of every file), because the model's wording differs between runs.

| Scenario of the assignment | Where it is shown |
|---|---|
| Initial organization | `full_demo.txt` turn 1, `evidence/final_organization_check.md`, `evidence/traces/01_organize.*` |
| Dialogue and browsing | `full_demo.txt` turns 3-6, `evidence/traces/02_followups.*` |
| Move on request | sourdough guide moved to `data/baking/` (checked by `--expect-folder`) |
| New files in `input/` | `!add *` and "organize only the new ones", `02_followups`, `04_skills` |
| Indexing and search through MCP | `evidence/index_check.md`, `evidence/index_export.jsonl`, `evidence/traces/03_index.*` |
| Repeat and move after indexing | same turns: counts 8 -> 8, path updated after the move |
| Skills | `evidence/traces/04_skills.jsonl` (`load_skill` calls) |
| Conflicts and errors | `destination_exists`, missing file, `../`, negative `n`, Elasticsearch down (`05_failures`) |
| Tool contracts | `tests/test_tools_*.py`, `evidence/tools_*.md`, `web_fetch` over a mock transport (success, HTTP error, timeout) |
| Graph and termination | `evidence/graph.md`, `evidence/traces/06_loop_limit.jsonl` and `evidence/loop_limit.md` (a looping model stopped by the step limit), `evidence/exit_console.txt` (the exit command) |

## Results and test data

`lab1/results/testdata/` holds the unsorted source files, the two session files and `manifest.json` (expected paths, topics, sha256). `lab1/results/final/` holds the organized `data/`, `catalog.json` and the file list after the full demonstration. The export of the index records is `lab1/evidence/index_export.jsonl`; the command that recreates the index is the scenario `python -m lab1.cli --fresh --script lab1/scenarios/full_demo.txt`.

## Limitations

- The history is kept in memory only; the model is not deterministic, so wording differs between runs (the verification scripts check facts, not text).
- The agent has no delete tool: the empty `team_a/` and `team_b/` folders remain in `input/`.
- Lexical search only (embeddings and L0/L1/L2 navigation belong to Lab 3); the analyzer is English (set `ES_TEXT_ANALYZER` for another language).
- Every model call re-sends the whole history (about 20-80k tokens in the long demonstration); context compaction is the subject of Lab 2.
- Elasticsearch security is disabled because it is bound to `127.0.0.1` for local teaching use; the compose file must not be exposed as it is.
- `web_fetch` blocks private addresses after DNS resolution and on every redirect; DNS rebinding between the check and the connection is not fully excluded.
