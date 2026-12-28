# Lab 3 - L0/L1/L2 hybrid navigational search

An ingestion agent organizes a corpus into three levels in Elasticsearch. A main agent answers questions
and delegates complex ones to two subagents (deep search and exhaustive search without top-k), each with its
own prompt, context and tools. Everything runs inside the Lab 2 harness (budgets, hooks, checkpoints, resume)
and reuses the Lab 1 organizer, catalog, skills and Elasticsearch MCP server. No ready-made corpus organizers
(OpenViking etc.) are used.

## Setup

    cp .env.example .env                                                   # fill LLM_*, EMBEDDING_MODEL_PATH, ES_URL
    docker compose --env-file .env -f infra/docker-compose.yml up -d      # Elasticsearch 9.6 (needs .env)
    pip install -r requirements.lock                                       # pinned, incl. elasticsearch==9.6.2

Embeddings: `multilingual-e5-small` (local path `EMBEDDING_MODEL_PATH`), 384 dims, cosine similarity,
prefixes `passage: ` (documents) and `query: ` (queries), normalized vectors. The settings are also stored in the
`_meta` of every index.

## Storage scheme (Elasticsearch, `shared/levels/schema.py`)

| Index | One record = | Fields |
|---|---|---|
| `lab3_l0` | a document (catalog) | document_id, path, folder, title (+raw), content_hash, bytes, lines, sections, fragments |
| `lab3_l1` | a document structure | document_id, path, folder, title, description, summary, summary_source, toc_text, structure_text, toc (sections with fragment_id and line ranges), summary_vector, structure_vector |
| `lab3_l2` | a source fragment | fragment_id, document_id, path, folder, section_idx, section_title, part, start_line, end_line, prev_id, next_id, text, vector |

All L2 fragments of every document are stored (not selected excerpts), with parent document, section, position and
neighbour links, so each fragment maps back to its original file and line range. L1 summaries guide reading but are
never evidence: conclusions cite L2 document_id, fragment_id and line range.

## Corpus and manifest

- `python -m lab3.scripts.make_corpus --reset` builds the deterministic corpus (`--verify` checks it against the saved manifest): the 17 Lab 1 documents (a snapshot of the organized Lab 1 workspace in `lab3/corpus/lab1_data/`, because Lab 1 builds that tree with an LLM), technical documents
  (agents, elasticsearch, retrieval, security, machine_learning, operations/runbooks) and control facts.
- Base corpus: 52 documents and 286 L2 fragments in 11 topic folders (agents, baking, cooking, elasticsearch, machine_learning, operations/runbooks, personal_finance, retrieval, security, stews, travel); the exhaustive scope operations/runbooks has 12 runbooks (84 fragments), 7 of them with `LEGACY-MARKER-7F3`. The generator requires more matches than the page size 5, so a scan must follow the cursor to a second page. The frozen manifest (document_id, path, title, hash)
  is saved as `lab3/evidence/corpus_manifest.json` (control facts: `control_facts.json`); the catalog manifest with the assigned document_ids is `lab3/evidence/catalog_manifest.json`, produced by `python -m lab3.scripts.export_manifest`); 4 more documents (28 fragments) are in `lab3/new_files/observability/`; after loading them the corpus has 56 documents and 314 fragments.
- `python -m lab3.scripts.build_index --reset` is the reference loader (`--verify` is the no-LLM check) (writes `evidence/index_check.md`
  for the base corpus). `python -m lab3.scripts.dedupe_catalog` removed four duplicate copies created by a repeated copy.

## Ingestion (agentic, Lab 1 agent + Lab 2 harness)

    python -m lab3.cli ingest --fresh                              # whole corpus from data/
    python -m lab3.cli ingest --folder operations/runbooks         # one folder
    python -m lab3.cli ingest --new-folder lab3/new_files/observability   # add NEW files
    python -m lab3.cli ingest --resume TASK_ID                     # continue a paused/killed task
    options: --tag TAG  --working-limit N  --max-tokens N

The agent (skill `lab3/skills/ingest_corpus/SKILL.md`) lists the scope, moves new files from `input/` into
`data/<folder>/`, reads each file in ranges, writes title/description/summary from the real content and calls the
MCP tools `ls`, `read_range`, `move`, `catalog_upsert`, `index_document`, `level_counts`. Deterministic code
splits the file into L2 fragments, validates IDs, positions and schemas, embeds and writes L0/L1/L2. Unchanged files
(same content hash) are skipped, so repeated loading creates no duplicates (`lab3/evidence/ingest_idempotent.md`: the second run of the new folder skipped all four files, 56 documents / 314 fragments unchanged; see also `ingest_new_folder.md` and `ingest_kill_resume.txt`). A killed process resumes with its task
state and token spending.

## Tools per agent

| Agent | Tools |
|---|---|
| Main | `l0_overview`, `l0_list`, `l1_read`, `l2_list`, `l2_read`, `l2_fragment`, `search` (level L1/L2 x method fulltext/grep/vector, optional folder/document), delegation tools |
| Deep | main navigation + `search` + `record_finding`, `save_open_question`, `save_plan`, `budget_status` |
| Exhaustive | `l0_overview`, `l0_list`, `l1_read`, `l2_list`, tracked `l2_read` (<= 120 lines per call) and `l2_fragment`, `freeze_scope`, `scope_status`, `scan`, `record_finding`, `save_open_question`, `budget_status` |

The exhaustive agent has no `search` tool: no top-k, no ranking, no vector filtering. `scan` returns EVERY match
page by page (fulltext requires all words, grep is literal/regex over original lines); the page size bounds one response,
and `next_cursor` continues until `done=true`. `freeze_scope` fixes a finite scope from L0; every read is written to a
durable visited registry. `scope_status` reports documents/fragments read, scans and cursors and the unread ranges.
In `scan` mode a completed L2 scan over all documents of the scope counts as covered.

## Delegation and execution mode

Own implementation instead of DeepAgents (`deepagents==0.7.58` needs `langchain-core>=1.9.7`, the lock pins 1.9.6).
It is non-blocking: `delegate_deep` / `delegate_exhaustive` take the user's request in natural language (plus
`folder`, `budget_tokens` as metadata) and return a `task_id` immediately; the subagent runs in the background with
its own prompt, context and tools. The main agent keeps talking to the user and uses `task_status`, `task_result`,
`task_resume` and `list_tasks`. The registry stores parent/child relations, budgets and checkpoints; a subagent budget is capped by the parent's remaining budget (defaults: 300000 for deep, 400000 for exhaustive). A result contains status, conclusions, evidence references, open questions, usage and,
for exhaustive, covered/uncovered scope.

## Pause and resume

An exhaustive task that spends its budget finishes as `paused` (partial) with the processed documents/ranges and the
remainder. `task_resume(task_id, extra_budget_tokens)` continues from the stored cursors and visited registry; completion
is claimed only when the whole scope is covered. Scenario `02b_resume.txt`: budget 30000 -> paused -> resume with 400000
-> completed, 12/12 documents, 84/84 fragments.

## Running and verifying

    python -m lab3.cli chat --tag s01 --new-session                 # interactive CLI with history
    python -m lab3.cli chat --tag s02d --new-session --script lab3/scenarios/02b_resume.txt
    python -m lab3.scripts.tasks --tag s02d                         # subagent status, spending, coverage
    python -m lab3.scripts.verify_tools                             # deterministic L0->L1->L2 and tool checks
    python -m lab3.scripts.check_trace_methods                      # all six method x level combinations in traces
    python -m pytest -q

Scenarios: `01_simple`, `02_deep`, `02b_resume`, `03_exhaustive`, `04_six_methods`, `05_pagination` (`lab3/scenarios/`; the last one reads the scan in pages of 5 and follows the cursor: `chat_05_pagination.txt`, `trace_05_pagination_subagent.jsonl`).
Evidence and traces (no secrets): `lab3/evidence/` (`corpus_check.md`, `index_check.md`, chat transcripts,
subagent traces `trace_*_subagent.jsonl`, task results).

## Limitations

Updating/deleting documents and version management are not implemented (not required). The token budget of a
subagent is a technical limit of the harness; it is unrelated to any budget described inside the corpus documents.
