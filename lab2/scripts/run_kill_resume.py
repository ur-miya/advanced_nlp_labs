"""Hard-kill scenario A at three points, resume it in a new process and check what was kept and what was repeated."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import time

from lab2.scripts.make_fixtures import EVIDENCE_DIR
from shared.config import ROOT
from shared.harness.lock import TaskLock
from shared.harness.store import TaskStore
from shared.tracing import read_trace

POINTS = {
    "after_second_compaction": "the second compaction has just been recorded",
    "tool_call_pending": "the model asked for a tool and the tool has not returned yet",
    "tool_result_before_checkpoint": "a tool result has just been emitted; the checkpoint of that step is not written yet",
    "model_call_in_flight": "the budget check before a model call has just run; the call is in flight",
}
COUNTERS = ("input_tokens", "output_tokens", "model_calls", "tool_calls", "steps")
CRASH_WINDOWS = """\
- Kill during a model call: the call is made again after the resume and charged again, so the usage can be higher by that call; no file is affected.
- Kill during a read-only tool: the tool runs again and returns the same result.
- Kill during a write: if the action log already holds the call, the stored result is returned and the file is not written again; if the process died before the log row was written, the write runs again (an overwrite gives the same file, an append would duplicate).
- Kill between the update of the task counters and the graph checkpoint of the same step: the step runs again after the resume and its usage is counted twice; the opposite order loses the usage of one step. The counters can be off by at most one step.
"""


def hit(point: str, rec: dict, seen: dict) -> bool:
    if rec["type"] == "compaction":
        seen["compactions"] += 1
        return point == "after_second_compaction" and seen["compactions"] == 2
    if point == "model_call_in_flight":
        return rec["type"] == "budget_check" and seen["compactions"] >= 1
    if point == "after_second_compaction" or rec["type"] != "graph_node" or seen["compactions"] < 1:
        return False
    roles = [(m.get("role"), bool(m.get("tool_calls"))) for m in rec.get("messages", [])]
    if point == "tool_call_pending":
        return rec["node"] == "model" and ("ai", True) in roles
    return rec["node"] == "tools" and any(role == "tool" for role, _ in roles)


def run_point(point: str, args: argparse.Namespace) -> dict:
    tag = f"kill_{point}"
    state_dir = ROOT / "lab2" / "state" / tag
    shutil.rmtree(state_dir, ignore_errors=True)
    state_dir.mkdir(parents=True)
    trace = state_dir / "trace.jsonl"
    base = [sys.executable, "-m", "lab2.scripts.run_large_document", "--tag", tag, "--working-limit", str(args.working_limit)]
    row: dict = {"point": point, "checks": [], "facts": {}}

    def check(name: str, ok: bool, detail: str = "") -> None:
        row["checks"].append((name, bool(ok), detail))

    seen, pos, killed = {"compactions": 0}, 0, False
    started = time.monotonic()
    with open(state_dir / "run1.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(base, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        while proc.poll() is None and not killed and time.monotonic() - started < args.timeout:
            time.sleep(0.05)
            if not trace.exists():
                continue
            with open(trace, "rb") as fh:
                fh.seek(pos)
                chunk = fh.read()
            cut = chunk.rfind(b"\n") + 1
            pos += cut
            for line in chunk[:cut].splitlines():
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if hit(point, rec, seen):
                    proc.kill()
                    killed = True
                    break
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    check("the process was killed at the chosen point", killed, f"{point}: {POINTS[point]}")
    if not killed:
        return row

    store = TaskStore(state_dir / "harness.sqlite")
    before = store.list()[0]
    store.close()
    check("status after the kill is still running (nothing recorded the crash)", before.status.value == "running", before.status.value)
    waited = time.monotonic()
    try:
        TaskLock(state_dir / f"{before.task_id}.lock").acquire(timeout_s=15).release()
        released = True
    except Exception:  # noqa: BLE001
        released = False
    check("the lock was released by the operating system", released, f"free {time.monotonic() - waited:.1f} s after the kill")
    check("summary survived the kill", len(before.summary) > 0, f"{len(before.summary)} characters")

    try:
        with open(state_dir / "run2.log", "w", encoding="utf-8") as log:
            code = subprocess.run(base + ["--resume", before.task_id], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=args.timeout).returncode
    except subprocess.TimeoutExpired:
        code = -1
    store = TaskStore(state_dir / "harness.sqlite")
    after = store.get(before.task_id)
    store.close()

    records = read_trace(trace)
    resumes = [r for r in records if r["type"] == "resume"]
    indexes = [r["compaction_index"] for r in records if r["type"] == "compaction"]
    tool_ids = [m["tool_call_id"] for r in records if r["type"] == "graph_node" and r["node"] == "tools"
                for m in r["messages"] if m.get("tool_call_id")]
    write_ids = {m["tool_call_id"] for r in records if r["type"] == "graph_node" and r["node"] == "tools"
                 for m in r["messages"] if m.get("name") == "write" and m.get("tool_call_id")}
    con = sqlite3.connect(state_dir / "actions.sqlite")
    write_rows = con.execute("SELECT COUNT(*) FROM actions WHERE tool = 'write'").fetchone()[0]
    con.close()
    user_messages = sum(r["type"] == "user_message" for r in records)
    grew = all(getattr(after.usage, k) >= getattr(before.usage, k) for k in COUNTERS)

    check("the resumed process continued the same task", after.task_id == before.task_id and len(resumes) == 1,
          f"resume mode: {resumes[0]['mode'] if resumes else 'none'}, pending nodes: {resumes[0]['pending_nodes'] if resumes else '-'}")
    check("no second user message", user_messages == 1, f"{user_messages} user messages")
    check("usage was kept and kept growing", grew,
          f"before {{{', '.join(f'{k}={getattr(before.usage, k)}' for k in COUNTERS)}}}; after {{{', '.join(f'{k}={getattr(after.usage, k)}' for k in COUNTERS)}}}")
    check("compaction numbers are unique and ascending", indexes == sorted(set(indexes)), f"{indexes}")
    check("every write call is recorded exactly once", write_rows == len(write_ids), f"{write_rows} log rows, {len(write_ids)} distinct write calls")
    check("task completed after the resume", after.status.value == "completed", f"{after.status.value}: {after.status_reason}")
    check("all scenario A checks passed in the resumed process", code == 0, f"exit code {code}")
    row["facts"] = {"tool results seen twice": len(tool_ids) - len(set(tool_ids)), "compactions in total": len(indexes),
                    "report": f"lab2/evidence/{tag}_report.md"}
    return row


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", default=",".join(POINTS))
    parser.add_argument("--working-limit", type=int, default=6144)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    rows = [run_point(p.strip(), args) for p in args.points.split(",") if p.strip()]
    lines = ["# Process kill and resume (scenario A)", "",
             "Each run starts scenario A as a separate process, kills it with `Popen.kill()` (an immediate termination, "
             "like `kill -9`) at the point below, then starts a new process with `--resume <task_id>`. "
             "Generated by `python -m lab2.scripts.run_kill_resume`.", ""]
    for row in rows:
        lines += [f"## Kill point: {row['point']}", "", POINTS.get(row["point"], ""), "",
                  "| Check | Result | Detail |", "|---|---|---|"]
        lines += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in row["checks"]]
        lines += ["", "Facts: " + "; ".join(f"{k}: {v}" for k, v in row["facts"].items()), ""]
    lines += ["## Crash windows and possible repeats", "", CRASH_WINDOWS]
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / "kill_resume.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0 if all(ok for row in rows for _, ok, _ in row["checks"]) else 1


if __name__ == "__main__":
    sys.exit(main())
