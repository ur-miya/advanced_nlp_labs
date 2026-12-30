from __future__ import annotations

import os
import sys
from pathlib import Path

_log = Path(__file__).resolve().parent / "state" / "worker_stderr.log"
_log.parent.mkdir(parents=True, exist_ok=True)
_fh = open(_log, "a", encoding="utf-8", buffering=1)
os.dup2(_fh.fileno(), 2)
sys.stderr = _fh

import asyncio
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from lab4.activities import finalize_batch_activity, ingest_batch_activity
from lab4.config import ADDRESS, NAMESPACE, TASK_QUEUE
from lab4.topics_activities import (topics_freeze_activity, topics_merge_activity, topics_part_activity,
                                    topics_publish_activity)
from lab4.workflows import IngestWorkflow, TopicReportWorkflow


async def main() -> None:
    client = await Client.connect(ADDRESS, namespace=NAMESPACE)
    with ThreadPoolExecutor(max_workers=6) as pool:
        worker = Worker(client, task_queue=TASK_QUEUE, workflows=[IngestWorkflow, TopicReportWorkflow],
                        activities=[ingest_batch_activity, finalize_batch_activity, topics_freeze_activity,
                                    topics_part_activity, topics_merge_activity, topics_publish_activity],
                        activity_executor=pool, max_concurrent_activities=4)
        print(f"worker started: {ADDRESS} namespace={NAMESPACE} queue={TASK_QUEUE}", flush=True)
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())