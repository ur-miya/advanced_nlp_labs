from __future__ import annotations

import asyncio
import time

from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError

from lab4.config import ADDRESS, NAMESPACE, TASK_QUEUE
from lab4.detector import (INPUT_DIR, SCAN_INTERVAL, STABLE_SECONDS, STAGING_DIR, StabilityTracker,
                           pending_batches, scan_once)
from lab4.workflows import IngestWorkflow


async def submit(client: Client, batch_id: str) -> None:
    try:
        await client.start_workflow(IngestWorkflow.run, batch_id, id=batch_id, task_queue=TASK_QUEUE)
        print(f"started workflow {batch_id}", flush=True)
    except WorkflowAlreadyStartedError:
        print(f"workflow {batch_id} is already running", flush=True)


async def main() -> None:
    client = await Client.connect(ADDRESS, namespace=NAMESPACE)
    tracker, submitted = StabilityTracker(STABLE_SECONDS), set()
    print(f"watching {INPUT_DIR} (interval {SCAN_INTERVAL}s, stable {STABLE_SECONDS}s)", flush=True)
    while True:
        for batch_id, bdir in await asyncio.to_thread(scan_once, tracker, INPUT_DIR, STAGING_DIR, time.monotonic()):
            print(f"claimed {batch_id}", flush=True)
            submitted.discard(batch_id)
        for d in pending_batches(STAGING_DIR):
            if d.name not in submitted:
                await submit(client, d.name)
                submitted.add(d.name)
        await asyncio.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())