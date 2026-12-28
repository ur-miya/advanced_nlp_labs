# Start new-folder ingestion, kill the process mid-run, resume the same task and report spending.
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import threading
import time

from lab3.runtime import STATE_ROOT
from shared.harness.store import TaskStore

NOISE = re.compile(r"INFO|Loading weights")


def snapshot(tag: str, task_id: str) -> str:
    s = TaskStore(STATE_ROOT / tag / "harness.sqlite").get(task_id)
    u = s.usage
    return (f"status={s.status.value} reason={s.status_reason!r} model_calls={u.model_calls} tool_calls={u.tool_calls} "
            f"input_tokens={u.input_tokens} output_tokens={u.output_tokens}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--tag", default="main")
    ap.add_argument("--after", type=float, default=8.0, help="seconds to let the run work before it is killed")
    a = ap.parse_args()
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    base = [sys.executable, "-u", "-m", "lab3.cli", "ingest", "--new-folder", a.folder, "--tag", a.tag]

    proc = subprocess.Popen(base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", env=env)
    found: dict[str, str] = {}

    def pump() -> None:
        for line in proc.stdout:
            if not NOISE.search(line):
                print("  run1|", line.rstrip())
            m = re.search(r"task_id=([0-9a-f]{32})", line)
            if m:
                found.setdefault("id", m.group(1))

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    t0 = time.time()
    while "id" not in found and proc.poll() is None and time.time() - t0 < 120:
        time.sleep(0.2)
    if "id" not in found:
        print("FAIL: no task_id seen")
        proc.kill()
        return 1
    time.sleep(a.after)
    if proc.poll() is not None:
        print(f"FAIL: the run finished before the kill (exit {proc.returncode}); use a smaller --after")
        return 1
    proc.kill()
    proc.wait()
    t.join(timeout=5)
    tid = found["id"]
    print(f"KILLED process of task {tid}")
    print("AFTER KILL :", snapshot(a.tag, tid))

    r = subprocess.run(base + ["--resume", tid], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    for line in (r.stdout + r.stderr).splitlines():
        if not NOISE.search(line):
            print("  run2|", line)
    print(f"RESUME exit code {r.returncode}")
    print("AFTER RESUME:", snapshot(a.tag, tid))
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
