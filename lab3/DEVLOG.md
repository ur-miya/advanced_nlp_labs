# Lab 3 development log

## Steps

### 1. Scaffold and environment

- Directories `lab3/`, `shared/levels/`, evidence and scenarios created.
- DeepAgents is not used: `deepagents==0.7.58` requires `langchain-core>=1.9.7`, the lock pins 1.9.6. Subagents are an own non-blocking runtime (background task, `task_id`, registry with parent/child, budgets and checkpoints).
- Elasticsearch server 9.6.0; `requirements.lock` moved the client from 8.19.3 to `elasticsearch==9.6.2` (and `elastic-transport` 9.6.2) to match.

### 2. L0/L1/L2 storage and ingestion

- Indices `lab3_l0` (catalog), `lab3_l1` (structure, summary, vectors) and `lab3_l2` (all source fragments with line ranges, neighbours and vectors); embeddings `multilingual-e5-small`, 384 dims, cosine.
- Agentic ingestion: Lab 1 agent + Lab 2 harness, skill `ingest_corpus`, CLI `python -m lab3.cli ingest [--folder | --new-folder] [--resume] [--fresh]`.
- Files already in the catalog (SHA-256) are skipped, so repeated loading creates no duplicates.
- Final catalog: 56 documents (52 base + 4 from `new_files/observability`), 56 L1 records, 314 L2 fragments.

### 3. Search tools and agents

- Navigation `l0_overview`, `l0_list`, `l1_read`, `l2_list`, `l2_read`, `l2_fragment`; `search` for fulltext, grep and vector on L1 and L2; `scan` (no top-k, no ranking, no vector) for the exhaustive agent.
- Main agent delegates in natural language with `delegate_deep` and `delegate_exhaustive`, and follows tasks with `task_status`, `task_result`, `task_resume`, `list_tasks`.
- Exhaustive agent: frozen scope, tracked reads in a durable visited registry, coverage from processed ranges and from completed scans.

### 4. Problems found during verification

- First exhaustive runs exhausted their budget (`25a260e2`: `range_not_read` for 25 `save_evidence` calls; `0a8b0963`: partial after 132,341 tokens with no evidence). Tools and prompt were changed so evidence is recorded against ranges that were actually read.
- Exhaustive `scan` mode did not reach `covered` (`scope_status` showed 0 read fragments after a complete grep) -> coverage is derived from the completed L2 scan, the prompt finishes on `covered: true`.
- Four `_2` copies appeared in `data/observability` (60 documents instead of 56) -> `lab3/scripts/dedupe_catalog.py` removed them (L0/L1 and 7 L2 fragments for each copy).
- `verify_tools` compared against a hard-coded document count -> no hard-coded count remains in `verify_tools.py`.
- The kill-resume scenario purges and reloads `observability`, so its document_ids change; `ingest_idempotent.md` and `catalog_manifest.json` were regenerated from the final catalog.

### 5. Results

- Exhaustive scope `operations/runbooks`: 12 documents, 84 fragments, 7 runbooks contain `LEGACY-MARKER-7F3`.
- Complete run: 12/12 documents, 84/84 fragments, 7 matches, `covered=true`.
- Pause and resume (`02b_resume.txt`): budget 30000 -> `paused`; resumed with 400000 more (total 430000) -> `completed`, 52,734 tokens, 6 model calls, 17 tool calls, 7 evidence records.
- Six method x level combinations are present in the traces (`search_combinations.md`, 6 of 6).
- `pytest -q`: 488 passed.

- Pagination: earlier traces read the 7 matches in one page (page size 50/100); scenario `05_pagination` asks for pages of 5, the scan took 2 pages and followed the cursor until `done`.
- Lab 1 documents are now a snapshot in `lab3/corpus/lab1_data/`: `make_fixtures --reset` of Lab 1 creates only `input/`, the organized `data/` tree comes from the LLM agent and is not in git.
