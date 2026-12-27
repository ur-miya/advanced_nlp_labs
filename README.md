# Agent labs

Four labs in one repository:

| Lab | Topic | Directory |
|-----|-------|-----------|
| 1 | LangGraph ReAct agent, filesystem tools, MCP + Elasticsearch, skills | `lab1/` |
| 2 | Agent harness: hooks, context compaction, guardrails, checkpoints | `lab2/` |
| 3 | L0/L1/L2 retrieval, deep and exhaustive search | `lab3/` |
| 4 | Temporal workflows, schedules, topic report over L0 | `lab4/` |

## Quick start

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows (Git Bash)
pip install -r requirements.lock && pip install -e ".[dev]"
cp .env.example .env                                    # then fill in LLM_API_KEY
docker compose --env-file .env -f infra/docker-compose.yml up -d
pytest -q
```

The embedding model is not stored in git. Download it once:

```bash
python -c "from huggingface_hub import snapshot_download as d; d('intfloat/multilingual-e5-small', local_dir='models/e5-small')"
```

The LLM server is reachable only from the ITMO network. Tests that need it are skipped unless `RUN_LLM_TESTS=1`.

## Layout

- `shared/` - reusable package: config, paths, tools, catalog, MCP bridge, skills, tracing and the Lab 2 harness (`shared/harness/`)
- `lab1/` ... `lab4/` - one directory per lab with its own README, CLI and `evidence/`
- `infra/` - docker-compose (Elasticsearch, SearXNG) and HTTP fixtures
- `scripts/` - environment smoke tests
- `docs/env_check.md` - measured environment facts (context window, reachability, etc.)

## Shared contracts

- Tool result envelope (`shared/results.py`): `ToolResult(ok, data, error{code,message}, truncated)`; tools never raise to the agent.
- Path rules (`shared/paths.py`): paths are relative to the workspace root; `..`, absolute paths, `:` and symlink escapes are rejected with stable error codes (`parent_traversal`, `absolute_path_not_allowed`, `invalid_path`, `symlink_escape`, `path_outside_workspace`, `not_found`).

## Tools (Lab 1)

Eight tools live in `shared/tools/`: `cat`, `head`, `tail`, `grep`, `ls`, `write`, `move`, `web_fetch`. Each is a plain function `tool(workspace, **args) -> ToolResult`; `shared/tools/langchain_tools.py::build_tools(workspace)` exposes them to LangChain/LangGraph with typed arguments. Tool failures are observations (`ok=false`, `error.code`), never exceptions. `web_fetch` blocks private addresses unless `WEB_FETCH_ALLOW_PRIVATE=1`.

See [lab1/README.md](lab1/README.md) for Lab 1 (the file organizer agent).

## Harness (Lab 2)

Lab 2 wraps the Lab 1 agent in a harness for long tasks: it keeps every model call inside the context limit, limits what the agent may do and lets a task continue after a stop. The harness is in `shared/harness/`: task state and its SQLite store, checkpoints and the process lock, the token budget, the compaction hook, the tool-output limiter with durable artifacts, the guardrails (task root, token and step budgets, web budget, timeouts, retries, stop from outside), evidence with locators, the read ledger and the task runner. The tools for large documents (`read_range`, `search_fulltext`) and for web research (search and fetch with a queue) are in `shared/tools/`. Lab 1 components (catalog, Elasticsearch MCP, skills) run under the harness too.

```bash
python -m lab2.scripts.make_fixtures --reset                  # 520-page handbook and two supporting documents
python -m lab2.scripts.run_large_document                      # scenario A: a large local document
python -m lab2.scripts.run_web_research [--small-budget]       # scenario B: web research from a topic (needs SearXNG from infra/)
python -m lab2.scripts.run_excerpts --working-limit 16384      # scenario C: Lab 1 catalog, Elasticsearch MCP and skills
python -m lab2.cli new|status|pause|resume|cancel|list         # control of a stored task
python -m lab2.scripts.compare_baseline                        # baseline against harness tables
```

See [lab2/README.md](lab2/README.md) for the design, the measured results, the table of requirements with evidence and the limits of the checks; the development journal is [lab2/DEVLOG.md](lab2/DEVLOG.md).
