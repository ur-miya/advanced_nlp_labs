# Lab 4: Temporal ingestion and corpus topic reports

Two Temporal Workflows run on top of Labs 1-3:

- **IngestWorkflow** - a watcher detects new files in `lab3/workspace/input`, stages them as a batch and starts a Workflow that calls the Lab 3 ingestion agent (L0/L1/L2 and Elasticsearch).
- **TopicReportWorkflow** - a Temporal Schedule starts it periodically. It freezes the L0 document list, analyses the corpus in parts with the Lab 2 harness, merges the drafts and publishes a Markdown report as a separate L0 document.

Workflows only coordinate. All LLM, Elasticsearch and filesystem work runs in Activities. Large texts stay in artifacts under `lab4/state/`; Temporal history carries only IDs and small metadata.

## Environment

- Temporal dev server: Docker image `temporalio/temporal` pinned by digest in `infra/docker-compose.yml` (CLI 1.11.0, server 1.33.0, UI 2.61.0). Persistence is a SQLite file in the named volume `infra_temporal-data`; the container runs as root because the image user cannot create the database file in a fresh volume.
- Python SDK: `temporalio` 1.38.0 (extra `lab4` in `pyproject.toml`).
- Ports on localhost: 7233 (gRPC), 8233 (Web UI).
- The topic analysis needs the model API. If it is unreachable (on the author's machine a VPN was required), the parts end as `model_unavailable`; see "Failure handling".

## Start

Run each long-lived process in its own terminal from the repository root:

    docker compose --env-file .env -f infra/docker-compose.yml up -d temporal
    python -m lab4.worker          # task queue "lab4"
    python -m lab4.watcher         # watches lab3/workspace/input (scan 2 s, stable 3 s)

Add `.md` or `.txt` files to `lab3/workspace/input`. Empty files, names starting with `.` or `~`, and other extensions are ignored, so a file can be copied under such a temporary name and renamed when complete. A file is also considered ready only after its size and modification time stay unchanged for 3 s and it can be opened. No manual indexing command is needed. Files already in `input/` when the watcher starts are picked up by the first scan.

## Schedule

    python -m lab4.scripts.schedule create --every 720 --replace   # interval in seconds (default 600); --replace deletes an existing Schedule first
    python -m lab4.scripts.schedule describe                        # paused flag, actions, skipped (overlap), next times, recent actions
    python -m lab4.scripts.schedule pause                           # stop the periodic runs
    python -m lab4.scripts.schedule resume                          # start them again
    python -m lab4.scripts.schedule trigger                         # make the Schedule start one run now (overlap policy SKIP applies)
    python -m lab4.scripts.schedule run-once                        # start one manual run outside the Schedule and wait for its result
    python -m lab4.scripts.schedule delete

The interval can also be set with `LAB4_TOPICS_INTERVAL_S`. Other settings: `LAB4_TOPICS_SCHEDULE_ID` (default `topics-schedule`), `LAB4_TOPICS_PARALLEL` (parallel parts, default 2), `TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `TEMPORAL_TASK_QUEUE`.

Inspect Workflows (on the author's machine the CLI inside the container needed the explicit address):

    docker exec temporal temporal workflow list --limit 10 --address 127.0.0.1:7233
    docker exec temporal temporal workflow show --workflow-id <ID> --address 127.0.0.1:7233

## Ingestion

1. The watcher moves all files that became stable in one scan from `input/` into `lab4/state/staging/<batch_id>/` and writes `batch.json` with the file names and SHA-256 hashes. The batch ID is `ing-` plus the first 16 hex characters of the SHA-256 of the sorted file hashes, so the same content always gives the same ID. A file whose content is already in a pending batch, or repeated inside the batch, is not copied twice.
2. The watcher starts `IngestWorkflow` with the batch ID as the Workflow ID. A duplicate start while the Workflow is running is rejected by Temporal ("already running"). On restart the watcher submits every batch directory still in `staging/`; if its Workflow had already finished before the directory was moved, the repeated run finds all files indexed and changes nothing.
3. The Activity runs the Lab 3 ingestion agent through a resumable wrapper (`run_task_resumable` in `lab4/ingest_core.py`) instead of copying its logic. On a retry it resumes the saved harness task and does not reset its budget: if the stored history is empty the goal is sent again; if the history exists, the completion check still fails and no graph node is pending (the agent had already given its final answer), a continue message listing the documents that are not indexed yet is sent; otherwise the graph continues from the checkpoint. A task that is locked by another process raises `TaskLocked`.
4. The Activity checks that every document of the batch is present in the catalog and the indices. A second Activity (`FINALIZE_ACTIVITY`) moves the finished batch to `lab4/state/staging/_done/`.

Idempotency: the batch ID identifies the Workflow, the registry (`lab4/registry.py`) keeps the attempts, and files that are already indexed are not indexed again. Submitting a batch whose files are already indexed returns `nothing_to_ingest` without starting an agent task (`wf_noop_ingest.txt`).

## Topic reports

Workflow steps: `topics_freeze_activity` -> `topics_part_activity` for every part (up to `LAB4_TOPICS_PARALLEL` at a time) -> `topics_merge_activity` -> publish.

- **Freeze.** The list of L0 documents is frozen once per run and split into parts. Generated reports (`_reports/`) are excluded from the input. Files added after the freeze go into the next report.
- **Parts.** Each part gets the L1 cards of its documents and may read L2 fragments for evidence. Harness limits: working limit 32,768 tokens, answer limit 6,144 tokens, budget 250,000 tokens per part and 100,000 for the merge.
- **Merge.** Draft topics from all parts are merged by the model (with zero or one draft the model is not called). The model answer lists groups of draft IDs (`members`); drafts it does not mention stay as separate topics, so no document is lost. If the answer is not valid JSON, drafts with the same normalized title are merged instead, and the problem is stored as `merge_problem` and added to the report notes. The result is saved as `analysis.json`; an existing file is reused.
- **Run identity.** The run key is derived from the Workflow ID, so a retried or reset run reuses the same artifacts and the same report file `lab3/workspace/data/_reports/topics_<run_key>.md`.
- **Publication.** The report is registered in L0 under `_reports/` (upsert by path). `_reports/latest.md` points to the run with the latest freeze time, not to the run that was published last, and `_reports/history.md` lists all runs with status and coverage.
- **Report content.** Run ID, frozen corpus time, status (`complete` or `partial`), coverage (`N of M documents assigned`), topics with descriptions, document paths and IDs, L2 excerpts with fragment IDs and line ranges, and the list of unassigned documents and problems.

A report is marked `complete` only when every frozen document is assigned to a topic. Otherwise it is marked `partial` with the reason.

## Retry, timeout and overlap policy

`retry_initial_s` is a Workflow argument (default 5 s). The standard policy is: backoff 2, maximum interval 1 min, errors of type `NonRetryable` are not retried.

| Item | Timeout and heartbeat | Retry |
|---|---|---|
| Schedule overlap | - | `SKIP`: a run that would start while the previous one is active is skipped and counted; catch-up window equals the interval |
| Ingest Activity | 45 min, heartbeat 45 s | standard policy, 5 attempts; a retry resumes the harness task |
| Finalize Activity | 30 s | 3 attempts |
| Topics freeze | 2 min | standard policy, 3 attempts |
| Topics part | 15 min, heartbeat 45 s | initial 15 s, backoff 2, maximum 2 min, 4 attempts |
| Topics merge | 10 min, heartbeat 45 s | standard policy, 3 attempts |
| Topics publish | 5 min, heartbeat 60 s | standard policy, 3 attempts |

## Failure handling

- **Model unavailable.** A part or merge job that pauses with `model_unavailable` raises `ModelUnavailable`, and Temporal retries the Activity. The harness task resumes from its checkpoint instead of starting again.
- **Incomplete part.** A part that ends with an invalid answer, a non-completed status or a budget problem raises `PartIncomplete` (or `PartFailed` for failed statuses) and is retried. The last allowed attempt saves the part as `partial`, with its documents listed as unassigned, so the report cannot be marked complete.
- **Part that never succeeds.** If all attempts of a part fail, the Workflow records the part as failed and continues. The merge uses the parts that exist, and the report is published as `partial` with the failed parts in the coverage section; a run in which every part failed still produces one report (0 documents assigned).
- **Merge or publish failure.** After their 3 attempts the Workflow itself fails and no report is published for that run.
- **Retry and reset.** Freeze, parts, merge and publication reuse existing artifacts for the same run key, and the report is registered by path. Resetting the completed run `topics-schedule-run-2026-12-30T19:48:00Z` to its first task produced no new report: the number of `_reports` documents stayed at 10, `latest.md` still pointed to the same run, and `history.md` kept one entry for it.

## Reproducing the demo

The base corpus comes from Lab 3 (`python -m lab3.cli ingest --fresh`, see the root README). The files used by Lab 4 are in `lab4/demo_files/batch1` ... `batch4` (two files each; `batch4` holds the new-topic files `exoplanet_transit_method.md` and `volcano_monitoring.md`).

1. Start Temporal, the Worker and the watcher, and create the Schedule (commands above).
2. Copy one batch at a time into `lab3/workspace/input`. No other command is needed; the watcher starts one `IngestWorkflow` per batch.
3. Check the result: `curl -s "localhost:9200/_cat/indices/lab3_*?h=index,docs.count&s=index"` (L0, L1 and L2 counts grow) and `python -m lab4.scripts.open_report` (L0 folder `_reports` with the generated reports and the start of the latest one).
4. The next Schedule run (or `schedule trigger`) produces a report that covers the new files; the earlier reports remain and are listed in `_reports/history.md`.

## Tests

    python -m pytest tests/lab4 -q

## Traces

All JSONL traces of the agent runs behind the evidence are in `lab4/evidence/traces/` (about 2.4 MB; `INDEX.txt` lists every file with its size and number of lines; `secrets_check.txt` is the result of searching them for the values of the secrets from `.env`).

- `ingest/trace.jsonl` - all ingestion runs of the tag `lab4_ingest` in one file, including the runs interrupted by killing the Worker.
- `topics/trace_<run_key>_p<NN>.jsonl` and `topics/trace_<run_key>_merge.jsonl` - one file for every part and for the merge of a topic run. The run key is the Workflow ID with `:` replaced by `-` plus a short suffix, for example `topics-schedule-run-2026-12-30T19-48-00Z-145b39` for the Workflow `topics-schedule-run-2026-12-30T19:48:00Z`; the same key is in the name of the report `topics_<run_key>.md`. The eight runs in `_reports/history.md` (three manual and five from the Schedule) all have traces.

A trace line has `ts`, `seq`, `session_id`, `run_id` and a `type`:

| Type | Content |
|---|---|
| `user_message` | the task text of the turn |
| `graph_node` | agent graph step with the messages of the node; tool calls and tool results are inside the messages |
| `budget_check` | prompt size, limit, calibration and the decision (`allow`, `compact`, `refuse`) before a model call |
| `resume` | a harness task continued after a stop: mode, messages restored from the checkpoint, pending nodes, usage before the stop |
| `turn_end` | status, reason, number of steps, duration and token usage of the turn |
| `ingest_runtime` | start of an ingestion process: tools and working limit |

Examples:

    python -c "import json;[print(e['ts'],e['mode'],e['checkpoint_messages']) for e in map(json.loads,open('lab4/evidence/traces/ingest/trace.jsonl',encoding='utf-8')) if e['type']=='resume']"
    python -c "import json,sys;[print(e['ts'],e['run_id'],e['status'],e['reason'],e['steps']) for e in map(json.loads,open(sys.argv[1],encoding='utf-8')) if e['type']=='turn_end']" lab4/evidence/traces/ingest/trace.jsonl

The Temporal side (Workflow ID, run ID, Activity attempts) is in `lab4/evidence/temporal/`; the harness `task_id` appears in `attempts_*.txt` and in the registry.

## Evidence (`lab4/evidence/`)

| File | Shows |
|---|---|
| `wf_list_after_ingest.txt`, `verify_ing_batch.txt`, `es_indices.txt` | automatic ingestion of new files and index counts |
| `wf_duplicate_event.*`, `wf_noop_ingest.txt` | duplicate event and repeated submission of the same files |
| `watcher_restart_rescan_clean.txt`, `watcher_restart_rescan.txt`, `reports_excluded_from_scope.txt` | watcher restart with a file already in `input/` (no duplicate; second trace with two watchers running), `_reports/` excluded from the frozen scope |
| `wf_kill_resume.*`, `wf_ing_resumed_run.txt`, `attempts_ing-d75b7f62d5f7d7f6.txt`, `resume_modes.txt` | Worker killed during ingestion: one harness task continued across three Workflow runs of the same batch (5 + 5 + 1 recorded attempts, only the first attempt started fresh) |
| `topics_budget_exhausted_trace.jsonl` | budget exhaustion in a topic part |
| `wf_reset_idempotent_publish.txt`, `reports_count_before.txt`, `reports_count_after.txt` | reset of a completed topic run: no duplicate report |
| `temporal/` | Workflow descriptions and histories of the Schedule runs, Schedule state |
| `reports/` | all generated reports, `latest.md`, `history.md` |
| `traces/` | JSONL traces of all ingestion runs and of every part and merge of the eight topic runs |
| `open_report_from_l0.txt` | opening the latest report starting from the L0 folder `_reports` (`python -m lab4.scripts.open_report`) |

Demo data: `lab4/demo_files/batch1..3` (files added for ingestion), `batch4/exoplanet_transit_method.md` and `batch4/volcano_monitoring.md` (new-topic files added between Schedule runs).

Worker kill demo: `python -m lab4.scripts.kill_worker --after-records 12` (Windows, uses PowerShell). Single part check: `python -m lab4.scripts.smoke_part --part 2 --run-key smoke`.

## Limitations

- Development server with SQLite, not a production deployment.
- Replacement and deletion of already indexed documents are not handled.
- Part analysis depends on model availability. Parts that stay incomplete after all attempts are not re-run automatically; the report lists their documents as unassigned and is marked `partial`.
- `kill_worker.py` works on Windows only.
