from __future__ import annotations

import argparse
import asyncio
import time
from datetime import timedelta

from temporalio.client import (Client, Schedule, ScheduleActionStartWorkflow, ScheduleIntervalSpec,
                               ScheduleOverlapPolicy, SchedulePolicy, ScheduleSpec, ScheduleState)

from lab4.config import (ADDRESS, NAMESPACE, TASK_QUEUE, TOPICS_INTERVAL_S, TOPICS_PARALLEL, TOPICS_SCHEDULE_ID)
from lab4.workflows import TopicReportWorkflow


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["create", "describe", "pause", "resume", "trigger", "delete", "run-once"])
    ap.add_argument("--every", type=int, default=TOPICS_INTERVAL_S, help="interval in seconds")
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    client = await Client.connect(ADDRESS, namespace=NAMESPACE)
    handle = client.get_schedule_handle(TOPICS_SCHEDULE_ID)
    if a.cmd == "run-once":
        res = await client.execute_workflow(TopicReportWorkflow.run, args=[TOPICS_PARALLEL],
                                            id=f"topics-manual-{int(time.time())}", task_queue=TASK_QUEUE)
        print(res)
    elif a.cmd == "create":
        if a.replace:
            try:
                await handle.delete()
            except Exception:
                pass
        action = ScheduleActionStartWorkflow(TopicReportWorkflow.run, args=[TOPICS_PARALLEL],
                                             id=f"{TOPICS_SCHEDULE_ID}-run", task_queue=TASK_QUEUE)
        await client.create_schedule(TOPICS_SCHEDULE_ID, Schedule(
            action=action,
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(seconds=a.every))]),
            policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=timedelta(seconds=a.every)),
            state=ScheduleState(note=f"topic reports every {a.every}s, overlap=SKIP")))
        print(f"created schedule {TOPICS_SCHEDULE_ID} every {a.every}s overlap=SKIP")
    elif a.cmd == "describe":
        d = await handle.describe()
        info = d.info
        print("paused:", d.schedule.state.paused, "| actions:", info.num_actions,
              "| skipped (overlap):", info.num_actions_skipped_overlap)
        print("next:", [t.isoformat() for t in info.next_action_times[:2]])
        for r in info.recent_actions[-5:]:
            print(" ", r.scheduled_at.isoformat(), getattr(r.action, "workflow_id", "?"),
                  getattr(r.action, "first_execution_run_id", "?"))
    elif a.cmd == "pause":
        await handle.pause(note="paused from CLI")
    elif a.cmd == "resume":
        await handle.unpause(note="resumed from CLI")
    elif a.cmd == "trigger":
        await handle.trigger(overlap=ScheduleOverlapPolicy.SKIP)
    elif a.cmd == "delete":
        await handle.delete()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))