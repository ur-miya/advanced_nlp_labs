# Print subagent tasks of a state tag: status, spending, result summary, coverage (no LLM).
from __future__ import annotations

import argparse
import json

from lab3.registry import Registry
from lab3.runtime import STATE_ROOT
from shared.harness.store import TaskStore


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="main")
    ap.add_argument("--task", help="print the full result of this task_id prefix")
    a = ap.parse_args()
    reg = Registry(STATE_ROOT / a.tag / "subtasks.sqlite")
    st = TaskStore(STATE_ROOT / a.tag / "harness.sqlite")
    for r in reg.children():
        s = st.get(r["task_id"])
        u = s.usage
        print(f"{r['task_id'][:8]} {r['kind']:<10} {s.status.value:<9} reason={s.status_reason!r:<20} "
              f"result={'yes' if r['result'] else 'no':<3} tokens={u.input_tokens + u.output_tokens} calls={u.model_calls}/{u.tool_calls} "
              f"evidence={len(s.evidence)} parent={r['parent_task_id'][:8]}")
        if a.task and r["task_id"].startswith(a.task) and r["result"]:
            print(json.dumps(json.loads(r["result"]), indent=2, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
