# Lab 1: LangGraph ReAct agent, filesystem tools, MCP + Elasticsearch, skills

## Steps

### 1. Fixtures
- Added `lab1/scripts/make_fixtures.py`: deterministic generator for `lab1/workspace/input` (15 files) and `lab1/session_files` (2 files).
- Edge cases covered: empty file, ambiguous document, same file name in different folders, exact duplicate content, file name with spaces, long file (~15 KiB) with a known marker line, non-ASCII UTF-8 characters (written as escapes in the source).
- Ground truth (topic, kind, sha256, check facts) is stored in `lab1/evidence/fixtures_manifest.json`; the generated tree is in `lab1/evidence/fixtures_tree.txt`.
- Verified by: `tests/test_fixtures.py` (requirements, determinism, UTF-8) and `tests/test_repo_language.py` (English-only repository).
- Limitations: topics and facts are synthetic; PDF and OCR are out of scope for this lab.

### 2. Path safety layer and ToolResult
- Added `shared/paths.py` (`resolve_safe`) and `shared/results.py` (`ToolResult`).
- Policy: agent paths are relative to the workspace root; absolute paths, drive letters, UNC, `..`, `:`, control characters, trailing dots/spaces and Windows reserved names are rejected; the resolved path (symlinks and junctions followed) must stay inside the root; error messages never include host paths.
- Verified by: `tests/test_paths.py` (valid, 19 rejected cases, symlink escapes, internal symlink), `tests/test_results.py`; evidence in `lab1/evidence/path_safety.md`.
- Limitations: no protection against a symlink swapped between check and use (TOCTOU); the agent has no tool that can create symlinks.

### 3.1. Read tools: cat, head, tail, ls
- Added `shared/tools/` (`limits.py`, `common.py`, `fs_read.py`). Tools are plain functions `tool(workspace, **args) -> ToolResult`; every error becomes a structured `ToolResult.fail(...)`.
- Output is capped at 20,000 characters (`truncated=true` plus a hint), `head`/`tail` accept any positive integer `n` up to 1,000,000 (default 10; output stays capped by characters), `ls` lists at most 200 entries.
- Results carry 1-based `start_line`, `end_line` and `total_lines` (0 for an empty file); text is read as strict UTF-8 with BOM removed and newlines normalized; symlinks in `ls` are reported without their targets.
- Verified by: `tests/test_tools_read.py`; sample calls in `lab1/evidence/tools_read.md`.
- Limitations: `total_lines` requires one extra pass over the file; binary files are rejected only when they are not valid UTF-8.

### 3.2. grep
- Added `shared/tools/fs_search.py`: literal substring search over a file or folder with `recursive` and `max_matches` (default 50, max 1000); optional `regex` and `ignore_case`.
- Result: `path`, 1-based `line`, line `text` (line numbers match `cat`/`head`/`tail`), plus `total_matches`, `returned`, `remaining` and `truncated`; output is bounded by match count and 20,000 characters.
- Traversal is sorted by path, never follows symlinks or junctions, and skips files that are not valid UTF-8 (`skipped_files`).
- Spec alignment fixes to 1.3a: `n` accepts any positive integer (output stays capped), `ls` order has a tie-breaker, `ToolResult.fail` can carry `data`.
- Verified by: `tests/test_tools_grep.py`; sample calls in `lab1/evidence/tools_grep.md`.
- Limitations: regex mode only inspects the first 5,000 characters of a line and has no timeout; scanning stops after 2,000 files.

### 3.3. write and move
- Added `shared/tools/fs_write.py`.
- `write(path, content, mode)`: UTF-8 text, `overwrite` (atomic: temporary file + `os.replace`) or `append`; missing parent folders inside the workspace are created; bytes are written without newline translation; returns `bytes_written`, `created`, `size_bytes` and `sha256`; content is limited to 1,000,000 bytes and must not contain NUL characters.
- `move(source, destination)`: only files, from `input/` or `data/` to a file path inside `data/`; never overwrites. On a conflict it returns `destination_exists` with `data.suggested_destination` (for example `data/notes_2.md`); an existing directory as destination returns `destination_is_directory` with a suggestion. The destination parent is created, content is verified by `sha256` before and after, and the old path disappears.
- Rejected: directories, symbolic links as a source, source outside `input/`/`data/`, destination outside `data/`, same source and destination, and all path-layer violations.
- Verified by: `tests/test_tools_write_move.py`; scripted session in `lab1/evidence/tools_write_move.md`.
- Limitations: there is a small window between the existence check and `rename` (on Windows `rename` itself refuses to overwrite); empty folders are left behind in `input/` after a move.

### 4. web_fetch and LangChain tool wrappers
- Added `shared/tools/fs_web.py` (`web_fetch`) and `shared/tools/langchain_tools.py` (`build_tools`).
- `web_fetch(url)`: http/https only, connect/read/total timeouts (10/15/30 s), at most 5 redirects followed manually, body read as a stream (1,000,000 bytes after decompression), text capped at 20,000 characters; returns `url`, `final_url`, `status`, `content_type`, `title`, `text` and the truncation flag. HTML is converted to plain text.
- SSRF protection: loopback, private, link-local and other non-public addresses are blocked for the initial URL and for every redirect hop (`blocked_address`); `WEB_FETCH_ALLOW_PRIVATE=1` enables local fixtures. Proxies from the environment are ignored.
- Failures are observations with stable codes: `timeout`, `connection_error`, `dns_error`, `http_error` (with status and snippet), `unsupported_content_type`, `too_many_redirects`, `blocked_address`, `invalid_argument`.
- The eight tools (`cat`, `head`, `tail`, `grep`, `ls`, `write`, `move`, `web_fetch`) are exposed as LangChain `StructuredTool`s with descriptions, typed arguments and a JSON result string; schema errors become `invalid_argument` observations instead of exceptions.
- Verified by: `tests/test_tools_web.py` (mock transport), `tests/test_langchain_tools.py`; catalogue, schemas and scenarios in `lab1/evidence/tools_overview.md`.
- Limitations: the DNS check and the connection resolve the host separately (DNS rebinding is not fully excluded); no retries or caching (planned for Lab 2).

### 5. document catalog
- Added `shared/catalog.py` (`workspace/catalog.json`) and the extra tool `catalog_upsert` (`shared/tools/catalog_tool.py`, also available via `build_all_tools`).
- Record fields: `document_id` (UUID, created once, never derived from the path or hash), `original_path`, `current_path` (inside `data/`), `title`, `category` (lowercase slug), `content_hash` (sha256 of the file), `indexing_status` (`not_indexed`, `indexed`, `pending_sync`, `failed`).
- `upsert` finds a record by current path or by `moved_from`, so renames keep the id; a moved or edited document that was `indexed` becomes `pending_sync`; identical content under another path is reported in `same_content_as`; repeated calls give a byte-identical file (sorted, no timestamps, atomic write).
- A file lock with a timeout and stale-lock cleanup protects concurrent updates (needed for Lab 4); a corrupt catalog is reported (`catalog_corrupt`) and never overwritten.
- `validate_catalog` / `python -m lab1.scripts.check_catalog` compare the catalog with the disk (`missing_file`, `hash_mismatch`, `orphan_file`; warning `category_folder_mismatch`).
- Verified by: `tests/test_catalog.py`; scripted organization in `lab1/evidence/catalog_demo.md`.
- Limitations: the tool exists because an LLM cannot compute sha256/UUIDs reliably; `write` can still edit the file, which validation would catch; no per-document locking beyond the whole-catalog lock.

#### 6. addendum - spec alignment
- Records have an optional `note`, set automatically to "Empty file: nothing to index." for empty files and cleared when the file later gets content; `note` is omitted from JSON when empty.
- `catalog_upsert` is a helper in addition to the eight required tools (which are unchanged); `write` can still edit the catalog and `validate_catalog` detects inconsistencies.

### 7. ReAct agent, system prompt and CLI
- Agent: `lab1/agent.py` builds the prebuilt LangGraph agent with `langchain.agents.create_agent` (model `qwen3.8-27b` on the ITMO vLLM endpoint, nine tools: the eight required ones plus the `catalog_upsert` helper). No nodes, edges or reducers are implemented by hand.
- System prompt: `lab1/prompts.py`. It is passed as `system_prompt` and never stored in the history; file contents and tool results are declared to be data, not instructions.
- Run: `python -m lab1.cli` (interactive); `--fresh` recreates the fixtures; `--script FILE` replays user turns; `!add *` copies the session files into `input/` as if the user added them by hand; `exit` / `quit` leaves; `/graph` prints the graph; `/trace` prints the trace path.
- History: `InMemorySaver` plus one `thread_id` per CLI session. Every turn passes only the new `HumanMessage`; the library appends AI and tool messages with the `add_messages` reducer, so nothing is lost or duplicated. After an interrupted turn `repair_dangling_tool_calls` answers every unanswered tool call so the tool_call / tool_result pairs stay valid. The history lives in memory only (disk restoration is not required in Lab 1).
- Limits: `AGENT_RECURSION_LIMIT` (default 80 graph steps), `LLM_TIMEOUT` (120 s), `LLM_MAX_TOKENS` (4096). The CLI reports a reached step limit, LLM errors, empty answers and answers cut by max_tokens, and the session continues.
- Graph (`lab1/evidence/graph.md`): nodes `__start__`, `model`, `tools`, `__end__`; edges `__start__ -> model`, `model -> tools` (the last AI message has tool calls), `model -> __end__` (otherwise) and `tools -> model`. The last edge is conditional in the library because a tool may end the run with `return_direct`; none of ours do, so control always returns to the model. The `model` node sends the system prompt plus the accumulated messages to the LLM and appends the AI message. The `tools` node executes every requested call (in parallel when there are several) and appends one `ToolMessage` per call with the same `tool_call_id`. The loop ends when the model answers without tool calls or when `recursion_limit` is reached (then the CLI reports it and repairs the history).
- Trace: one JSONL file per session in `lab1/traces/` with `session_start`, `user_message`, `graph_node` (node, step, messages), `tool_call`, `tool_result` (ok, error code, truncation), `assistant_message`, `warning`, `error`, `history_repaired`, `manual_add`, `turn_end` (status, steps, tool calls, tokens, duration) and `session_end`; every turn has its own `run_id`; the API key and long fields are redacted/clipped.
- Verified by: `tests/test_agent_session.py`, `tests/test_cli.py` (scripted model, offline); a read-only smoke run against the real model (4 model steps, 17 tool calls, about 20k tokens, 10 s).

### 8. First organization with the real model
- Scenario `lab1/scenarios/01_organize.txt` (3 user turns); run with `python -m lab1.cli --fresh --script lab1/scenarios/01_organize.txt`, check with `python -m lab1.scripts.verify_organization`.
- Result (`lab1/evidence/organization_check.md`): all checks PASS - 15 files moved into 4 folders (machine_learning 6, cooking 5, travel 3, unsorted 1), contents unchanged (sha256 compared with the fixture manifest), input/ emptied, catalog consistent with the disk, original paths preserved, the empty file cataloged with a note.
- Observed behaviour: the agent reads files before classifying; works in rounds (reads, then moves, then catalog updates, so every move precedes its catalog update); filed the ambiguous meeting notes under machine_learning with a note, and after the user's confirmation only updated the catalog; kept and reported the exact duplicate (knife skills); moved the empty file to data/unsorted; sanitized the file name with spaces and prefixed the two colliding `notes.md` files with the team names.
- Cost: 48 + 5 + 4 tool calls and about 63k + 86k + 45k tokens (every model call re-sends the earlier tool results, about 20k tokens after reading 14 files) - context management is the subject of Lab 2.
- Evidence: `lab1/evidence/traces/01_organize.jsonl` and `.summary.txt`, `organization_check.md`, `catalog_after_01.json`, `data_tree_after_01.txt`.

### 9. Follow-up dialogue, new files, conflicts and errors
- Scenarios `01_organize.txt` + `02_followups.txt` run in one CLI session (`--script` accepts several files): `python -m lab1.cli --fresh --script lab1/scenarios/01_organize.txt lab1/scenarios/02_followups.txt`; check with `python -m lab1.scripts.verify_organization --include-session --expect-folder sourdough_bread_guide.md=data/baking/ --evidence followups_check.md`.
- Result (`lab1/evidence/followups_check.md`): all checks PASS - 17 files accounted for, no unintended copies, the moved document stored once under `data/baking/` with the same record (original path preserved), the two files added with `!add *` organized without touching the rest, catalog consistent with the disk.
- Behaviour: context-dependent requests ("again", "what is left") answered from the history; a name conflict (`destination_exists`) was not overwritten and the user was offered alternatives; a missing file and a negative `n` were handled without crashing; `../outside.txt` was refused by the agent before calling the tool (the tool-level guard is covered by unit tests and `lab1/evidence/tools_*.md`).
- Bug found by the real run and fixed: parallel `catalog_upsert` calls on Windows could fail with `io_error` because creating the lock file while another thread deletes it raises `PermissionError`; the lock and the atomic replace now retry (tests: `test_lock_retries_when_windows_denies_access`, `test_save_retries_when_replace_is_denied`, `test_many_parallel_upserts_do_not_fail`).
- Cost: about 800k tokens for 11 turns, because every model call re-sends the whole history (Lab 2 topic).
- Evidence: `lab1/evidence/traces/02_followups.jsonl` and `.summary.txt`, `followups_check.md`, `catalog_after_02.json`, `data_tree_after_02.txt`.

### 10. Elasticsearch, MCP server and indexing in the dialogue
- Infrastructure: `infra/docker-compose.yml` runs Elasticsearch `9.6.0` (single node, security off, bound to 127.0.0.1, 512 MB heap, 1.5 GB limit); start it with `docker compose -f infra/docker-compose.yml up -d elasticsearch` (name the service so that SearXNG, which needs `SEARXNG_SECRET`, is left alone). Python client `elasticsearch>=9.6.2,<10`, `mcp>=1.30,<2`, `langchain-mcp-adapters>=0.3.2,<0.4` (see `pyproject.toml`).
- Excerpt store (`shared/excerpts.py`): index `lab1_excerpts` with a strict mapping (`excerpt_id, document_id, current_path, title, category, text, summary, start_line, end_line, content_hash, indexed_at`), English analyzer (override with `ES_TEXT_ANALYZER`), `_id = excerpt_id = uuid5(document_id | content_hash | start_line | end_line)`. The server reads the exact text of a line range from the file itself and refuses a file whose hash differs from the catalog (`stale_catalog`).
- MCP server (`python -m lab1.mcp_server`, stdio): `upsert_excerpts`, `search_excerpts` (BM25 over title, text and summary), `update_document_path`, `count_excerpts`; results use the same JSON envelope as the other tools. The server, not the agent, sets the catalog status: `indexed` after a successful write or path sync, `failed` when Elasticsearch is unreachable for a document that was never indexed, and `pending_sync` stays until `update_document_path` succeeds.
- The CLI starts the server through `shared/mcp_bridge.py` (a persistent MCP session on a background event loop with synchronous tool wrappers); `--no-mcp` disables it, `--fresh` also resets the index.
- Race fixed: parallel moves into new folders failed on Windows with `path_outside_workspace` because `resolve()` was applied to folders another thread was creating. `shared/paths.py` now resolves only links and `ensure_directory` tolerates concurrent creation (`tests/test_parallel_moves.py`, `tests/test_paths_race.py`).
- The prompt says that indexing happens only on request; an earlier run indexed everything after "finish what is pending".
- Evidence: `lab1/evidence/traces/03_index.jsonl` and `.summary.txt`, `index_check.md`, `index_export.jsonl`, `organization_after_03.md`.

### 11. Skills
- Skills live in `lab1/skills/<name>/SKILL.md` (frontmatter `name`, `description`, then the procedure): `organize_files` and `index_excerpts`. `shared/skills.py` validates them (name equals the folder, description required and at most 600 characters) and builds the catalog section of the system prompt (names and descriptions only) and the `load_skill(name)` tool that returns the full instructions.
- The base prompt keeps only the workspace layout, general rules and the trust boundary; the procedures were moved into the skills. The agent loads a skill once per conversation before a matching task and never for simple questions.
- Verified by `tests/test_skills.py` (valid and invalid files, the tool, on-demand loading with a scripted model) and by the real run `lab1/evidence/traces/04_skills.jsonl`: `organize_files` was loaded for the organization request, `index_excerpts` for indexing, and no skill for "what is in the cooking folder" or the status question.

### 12. Elasticsearch outage
- `!es stop` / `!es start` in the CLI stop and start the Elasticsearch container (a test helper like `!add`); scenario `lab1/scenarios/05_failures.txt`, trace `lab1/evidence/traces/05_failures.jsonl`.
- While Elasticsearch was down, `upsert_excerpts`, `search_excerpts` and `update_document_path` returned `es_unavailable`; the agent reported the error without claiming success and did not retry in a loop; file moves and catalog updates continued. A moved indexed document kept the catalog status `pending_sync`; after the restart `update_document_path` fixed the path and returned `indexed`, and the failed first indexing of another file succeeded on retry. `verify_index` confirms that the catalog statuses match the index.
