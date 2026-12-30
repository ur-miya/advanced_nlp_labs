import uuid

import pytest
from temporalio import activity
from temporalio.client import Client, WorkflowFailureError
from temporalio.worker import Worker

from lab4 import workflows as W
from lab4.config import ADDRESS, NAMESPACE


async def _client() -> Client:
    try:
        return await Client.connect(ADDRESS, namespace=NAMESPACE)
    except Exception:  # noqa: BLE001
        pytest.skip("Temporal service is not reachable")


async def _run(fail_first: int):
    client = await _client()
    calls = {"ingest": 0, "finalize": 0}

    @activity.defn(name=W.INGEST_ACTIVITY)
    async def ingest(batch_id: str) -> dict:
        calls["ingest"] += 1
        if calls["ingest"] <= fail_first:
            raise RuntimeError("simulated failure")
        return {"batch_id": batch_id, "status": "completed", "documents": 2}

    @activity.defn(name=W.FINALIZE_ACTIVITY)
    async def finalize(batch_id: str) -> dict:
        calls["finalize"] += 1
        return {"batch_id": batch_id, "finalized": True}

    queue = f"test-{uuid.uuid4().hex[:8]}"
    async with Worker(client, task_queue=queue, workflows=[W.IngestWorkflow], activities=[ingest, finalize]):
        handle = await client.start_workflow(W.IngestWorkflow.run, args=["ing-test", 0.05],
                                             id=f"test-{uuid.uuid4().hex[:8]}", task_queue=queue)
        try:
            result = await handle.result()
        except WorkflowFailureError:
            result = None
    return result, calls


async def test_retries_then_succeeds_and_finalizes_once():
    result, calls = await _run(fail_first=2)
    assert result["status"] == "completed"
    assert calls == {"ingest": 3, "finalize": 1}


async def test_retries_are_bounded_and_nothing_is_finalized():
    result, calls = await _run(fail_first=100)
    assert result is None
    assert calls == {"ingest": 5, "finalize": 0}