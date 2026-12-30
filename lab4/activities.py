from __future__ import annotations

import contextvars
import shutil
import threading

from temporalio import activity
from temporalio.exceptions import ApplicationError

from lab3 import ingest_runner as R
from lab4.config import INGEST_TAG, LOCK_TIMEOUT
from lab4.detector import STAGING_DIR, read_manifest
from lab4.ingest_core import ingest_batch
from lab4.registry import BatchRegistry
from lab4.workflows import FINALIZE_ACTIVITY, INGEST_ACTIVITY
from shared.harness.lock import TaskLocked


def _start_heartbeats(stop: threading.Event) -> threading.Thread:
    ctx = contextvars.copy_context()

    def loop() -> None:
        while not stop.wait(10):
            activity.heartbeat("running")

    t = threading.Thread(target=ctx.run, args=(loop,), daemon=True)
    t.start()
    return t


@activity.defn(name=INGEST_ACTIVITY)
def ingest_batch_activity(batch_id: str) -> dict:
    info = activity.info()
    bdir = STAGING_DIR / batch_id
    if not (bdir / "batch.json").exists():
        if (STAGING_DIR / "_done" / batch_id).exists():
            return {"batch_id": batch_id, "status": "already_finalized", "documents": 0}
        raise ApplicationError(f"batch {batch_id} not found in staging", type="NonRetryable", non_retryable=True)
    files = [bdir / f["name"] for f in read_manifest(bdir)["files"] if (bdir / f["name"]).exists()]
    reg = BatchRegistry()
    resume_id = reg.task_for(batch_id)
    stop = threading.Event()
    _start_heartbeats(stop)
    rt = None
    try:
        rt = R.open_runtime(INGEST_TAG, working_limit=32768, max_tokens=2048, workspace=R.WORKSPACE)
        res = ingest_batch(
            rt, files, resume_id=resume_id, lock_timeout=LOCK_TIMEOUT,
            on_task=lambda t: reg.record(batch_id, info.attempt, t, resume_id is not None,
                                         info.workflow_id, info.workflow_run_id),
            log=lambda m: activity.logger.info(m))
    except SystemExit as exc:
        raise ApplicationError(f"runtime unavailable: {exc}", type="RuntimeUnavailable") from exc
    except TaskLocked as exc:
        raise ApplicationError(str(exc), type="TaskLocked") from exc
    finally:
        stop.set()
        if rt is not None:
            rt.close()
        reg.close()
    if res.status == "needs_resume":
        raise ApplicationError("documents are registered but not indexed and no harness task is recorded",
                               type="NonRetryable", non_retryable=True)
    if not res.ok:
        raise ApplicationError(f"ingest incomplete: status={res.status} reason={res.reason} "
                               f"problems={res.problems[:3]}", type="IngestIncomplete")
    return {"batch_id": batch_id, "status": res.status, "task_id": res.task_id,
            "documents": len(res.new_paths), "paths": res.new_paths[:50]}


@activity.defn(name=FINALIZE_ACTIVITY)
def finalize_batch_activity(batch_id: str) -> dict:
    src, dst = STAGING_DIR / batch_id, STAGING_DIR / "_done" / batch_id
    if not src.exists():
        return {"batch_id": batch_id, "finalized": dst.exists()}
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.move(str(src), str(dst))
    return {"batch_id": batch_id, "finalized": True}