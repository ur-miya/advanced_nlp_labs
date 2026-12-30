# Lab 4 DEVLOG

A step is closed only when its code is committed, a check is saved under `lab4/evidence/`, and this log is updated.

## Steps

### 4.0 Recon and environment
- Recon of Labs 1-3: ingestion logic lives inside `cmd_ingest` (lab3/cli.py); primitives in
  `lab3/ingest_runner.py` (`open_runtime`, `run_task_for`, `catalog_status`).
- Temporal dev server added to `infra/docker-compose.yml`, image pinned by digest; `temporalio` 1.38.0 as extra `lab4`.
- First start of the Temporal container failed: "unable to open database file (14)" for
  `/data/temporal.db`. Fixed with `user: "0"` and a fresh volume.
- Decision: reuse `lab3/workspace` and the `lab3_*` indices; Lab 4 uses its own state tags.
- Evidence: `smoke.txt`, `recon.md`.

### 4.1 Detection of new files
- `lab4/detector.py`, `lab4/watcher.py`: periodic scan of `input/` (2 s), a file is stable after 3 s without a size or mtime change and must be readable. Only non-empty `.md` and `.txt` files whose names do not start with `.` or `~` are taken.
- Stable files are claimed into `lab4/state/staging/<batch_id>/` with a `batch.json` manifest. The batch ID is derived from the file content hashes, so a repeated event gives the same Workflow ID and Temporal rejects the second start while the first one runs.
- Recovery: on start the watcher submits every batch still in `staging/`; a crash in the middle of a claim is repaired by the next scan.
- Tests: `tests/lab4/test_detector.py`.
- Rescan after a restart: an already indexed file was copied into `input/` and the watcher started. It claimed `ing-7083a2393463070e`, started the Workflow, which finished as `nothing_to_ingest` without an agent task; `input/` and `staging/` were left empty and the indices stayed at 74/74/558 (`watcher_restart_rescan_clean.txt`). An earlier trace (`watcher_restart_rescan.txt`) was taken while an older watcher was still running: the new watcher got "already running" from Temporal and nothing was duplicated.

### 4.2 Ingestion Workflow
- `IngestWorkflow` runs the ingest Activity (45 min, heartbeat 45 s, 5 attempts) and then a finalize Activity that moves the batch to `staging/_done/`.
- The Activity calls the Lab 3 ingestion agent through `run_task_resumable` instead of copying its logic. A retry resumes the saved harness task: it continues from the checkpoint, or sends a continue message if the agent had already ended its turn while documents were still missing.
- Attempts are recorded in the registry; the result is verified against the catalog and the indices before the batch is closed.
- Evidence: automatic ingestion (`wf_list_after_ingest.txt`, `verify_ing_batch.txt`, `es_indices.txt`), duplicate event (`wf_duplicate_event.*`), repeated submission (`wf_noop_ingest.txt`), Worker killed with `lab4/scripts/kill_worker.py`; harness task `86796b1243c74d5aa824d98b9a415677` was continued across three Workflow runs of `ing-d75b7f62d5f7d7f6` (5 + 5 + 1 recorded attempts, only the first one fresh) (`wf_kill_resume.*`, `wf_ing_resumed_run.txt`, `attempts_ing-d75b7f62d5f7d7f6.txt`, `resume_modes.txt`).
- Finding (resume after a final answer): the first version of the wrapper resumed the task without sending anything when the agent had already ended its turn but two documents were still not indexed. In the trace (`traces/ingest/trace.jsonl`) this appears as nine `resume` events with mode `answer_already_final`, each followed by a `paused incomplete` turn with 0 steps. Retries were bounded (5 attempts in the first Workflow run, 5 in the second, 17:48-17:50 and 18:03-18:05 UTC), so both runs ended without a result. The wrapper was then changed to send `CONTINUE_PROMPT` with the missing documents in this case (test `test_resume_after_final_answer_sends_continue_message`), and the third run of the same Workflow ID completed on its first attempt (18:18:57 UTC, 15 steps).
- Finding: a completed batch (`ing-aeed2243cd3345fb`) was seen again in `staging/` after the Worker-kill scenario. It is now in `staging/_done/`, and two later batches moved there normally. The most likely cause is an interruption between indexing and the move; a repeated run is a no-op because the files are already indexed. The exact cause was not isolated.

### 4.3 Topic report Workflow
- `TopicReportWorkflow`: freeze the L0 list, analyse parts in parallel (semaphore, default 2), merge, publish. Everything heavy runs in Activities; parts, drafts and reports are artifacts under `lab4/state/topics/<run_key>/`, history carries only IDs and counts.
- Run identity: the run key is derived from the Workflow ID. Freeze, parts, merge and publication reuse existing artifacts and register the report by path, so a retry does not create another report.
- Publication: `_reports/topics_<run_key>.md`, `_reports/latest.md` (run with the latest freeze time), `_reports/history.md`. `_reports/` is excluded when the corpus is frozen.
- Partial results: a part that cannot be completed is saved as `partial` on its last attempt, or recorded as failed; the report then lists the unassigned documents and cannot be labelled `complete`.
- Merge: the model groups draft IDs; unmentioned drafts stay separate; invalid JSON falls back to merging drafts with the same normalized title and records `merge_problem`.
- Budget exhaustion was reproduced and saved (`topics_budget_exhausted_trace.jsonl`). Limits were then raised: `PART_BUDGET=250_000`, `MERGE_BUDGET=100_000`, answer limit 6144 tokens, working limit 32768 kept.
- Early reports were partial (0 of 62 and 6 of 62 documents covered). After the limit change a manual run (`topics-manual-1798658707-47a570`) covered 63 of 63 documents, 11 parts done, 29 topics from 32 drafts.
- Tests: `tests/lab4/test_topics_core.py`, `test_ingest_core.py`, `test_ingest_workflow.py` (29 passed).

### 4.4 Schedule and corpus growth
- `lab4/scripts/schedule.py`: interval from `--every` or `LAB4_TOPICS_INTERVAL_S`, overlap policy `SKIP`, catch-up window equal to the interval; commands `create`, `describe`, `run-once`, `pause`.
- Two Schedule runs after the limit change: `topics-schedule-run-2026-12-30T19:36:00Z` (complete, 63 of 63) and `topics-schedule-run-2026-12-30T19:48:00Z` (complete, 64 of 64). Between them `volcano_monitoring.md` was added to `input/`; ingestion finished (`ing-7083a2393463070e`) and only the second report mentions it. The manual report already contains the exoplanet topic.
- The Schedule is paused; two actions were taken after it was recreated and none was skipped because of overlap.
- Index state after the runs: `lab3_l0=74`, `lab3_l1=74`, `lab3_l2=558` (64 corpus documents plus 10 service entries: eight reports, `latest.md`, `history.md`).
- Opening a report from L0: `lab4/scripts/open_report.py` follows `_reports/latest.md` to the full report (`open_report_from_l0.txt`).
- Idempotent publication: the completed run `topics-schedule-run-2026-12-30T19:48:00Z` was reset to its first task. The run key stayed the same, `_reports` kept 10 documents and 10 files, `latest.md` was unchanged and `history.md` kept one entry (`wf_reset_idempotent_publish.txt`, `reports_count_*.txt`).
- Evidence: `temporal/` (descriptions, histories, Schedule state), `reports/`.

### 4.5 Documentation and cleanup
- Traces: the JSONL traces of the ingestion runs (`ingest/trace.jsonl`, 375 lines) and of all parts and merges of the eight topic runs (95 files) were copied from `lab3/state/` to `lab4/evidence/traces/` (2.4 MB) with `INDEX.txt`. `lab1.scripts.trace_summary` cannot read them (the `turn_end` event has no `tool_calls`), so the README describes the event types and gives `python -c` examples instead.
- `lab4/README.md` rewritten from the code: start commands, ingestion and report rules, retry and overlap table, failure handling, evidence index, limitations.
- Secrets check: the values of all key-like variables from `.env` were searched in `lab4/` and `lab3/workspace`; none found. `.env` and `lab4/state/` are git-ignored.

## Problems and decisions

| Problem | Cause | Decision |
|---|---|---|
| Temporal container could not open its database | image user cannot create the file in a fresh named volume | run the container as root, new volume |
| Retried ingestion restarted the agent budget | Lab 3 runner always created a new task | `run_task_resumable` resumes the saved task and sends a continue message when needed |
| Topic parts ended with exhausted budget | limits too small (trace saved in `topics_budget_exhausted_trace.jsonl`) | raised budgets and answer limit (see 4.3) |
| `bash: syntax error near unexpected token 'newline'` | a documentation placeholder `<queue name>` was typed literally | real command: `docker exec temporal temporal task-queue describe --task-queue lab4` |
| Batch seen again in `staging/` | see 4.2 | batch moves to `_done/`; repeated run is a no-op |

## Limitations
- Development server with SQLite; replacement and deletion of indexed documents are not handled.
- Topic analysis needs the model API; incomplete parts are not retried after the last attempt.
- `kill_worker.py` is Windows-only (PowerShell).
