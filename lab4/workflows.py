from __future__ import annotations

from datetime import timedelta
import asyncio

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

INGEST_ACTIVITY = "ingest_batch_activity"
FINALIZE_ACTIVITY = "finalize_batch_activity"


@workflow.defn
class IngestWorkflow:
    @workflow.run
    async def run(self, batch_id: str, retry_initial_s: float = 5.0) -> dict:
        result = await workflow.execute_activity(
            INGEST_ACTIVITY, batch_id,
            start_to_close_timeout=timedelta(minutes=45),
            heartbeat_timeout=timedelta(seconds=45),
            retry_policy=RetryPolicy(initial_interval=timedelta(seconds=retry_initial_s), backoff_coefficient=2.0,
                                     maximum_interval=timedelta(minutes=1), maximum_attempts=5,
                                     non_retryable_error_types=["NonRetryable"]))
        await workflow.execute_activity(
            FINALIZE_ACTIVITY, batch_id,
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(maximum_attempts=3))
        return result

TOPICS_FREEZE = "topics_freeze_activity"
TOPICS_PART = "topics_part_activity"
TOPICS_MERGE = "topics_merge_activity"
TOPICS_PUBLISH = "topics_publish_activity"


@workflow.defn
class TopicReportWorkflow:
    @workflow.run
    async def run(self, parallel: int = 2, retry_initial_s: float = 5.0) -> dict:
        wf_id = workflow.info().workflow_id
        retry = RetryPolicy(initial_interval=timedelta(seconds=retry_initial_s), backoff_coefficient=2.0,
                            maximum_interval=timedelta(minutes=1), maximum_attempts=3,
                            non_retryable_error_types=["NonRetryable"])
        part_retry = RetryPolicy(initial_interval=timedelta(seconds=15), backoff_coefficient=2.0,
                                 maximum_interval=timedelta(minutes=2), maximum_attempts=4,
                                 non_retryable_error_types=["NonRetryable"])
        meta = await workflow.execute_activity(TOPICS_FREEZE, wf_id, start_to_close_timeout=timedelta(minutes=2),
                                               retry_policy=retry)
        run_key = meta["run_key"]
        gate = asyncio.Semaphore(max(1, parallel))
        failed: list[int] = []

        async def analyze(n: int) -> dict | None:
            async with gate:
                try:
                    return await workflow.execute_activity(
                        TOPICS_PART, args=[run_key, n], start_to_close_timeout=timedelta(minutes=15),
                        heartbeat_timeout=timedelta(seconds=45), retry_policy=part_retry)
                except ActivityError:
                    failed.append(n)
                    return None

        results = await asyncio.gather(*(analyze(n) for n in range(meta["parts"])))
        bad = sorted(set(failed) | {r["part_no"] for r in results if r and r["status"] != "done"})
        merged = await workflow.execute_activity(
            TOPICS_MERGE, run_key, start_to_close_timeout=timedelta(minutes=10),
            heartbeat_timeout=timedelta(seconds=45), retry_policy=retry)
        published = await workflow.execute_activity(
            TOPICS_PUBLISH, args=[run_key, bad], start_to_close_timeout=timedelta(minutes=5),
            heartbeat_timeout=timedelta(seconds=60), retry_policy=retry)
        return {"workflow_id": wf_id, **published, "failed_parts": bad, "drafts": merged["drafts"]}