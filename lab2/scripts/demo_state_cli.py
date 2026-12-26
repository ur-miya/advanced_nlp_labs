from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from shared.harness.state import ALLOWED_TRANSITIONS, TERMINAL_STATUSES, TaskState, TaskStatus

ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = ROOT / "lab2" / "state" / "demo"
EVIDENCE = ROOT / "lab2" / "evidence"


def run(log: list[str], *args: str, expect: int = 0) -> str:
    cmd = [sys.executable, "-m", "lab2.cli", "--state-dir", str(STATE_DIR), *args]
    done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    shown = " ".join(args)
    log.append(f"$ python -m lab2.cli --state-dir lab2/state/demo {shown}")
    log.append(done.stdout.rstrip() or done.stderr.rstrip())
    log.append(f"[exit code {done.returncode}]")
    log.append("")
    assert done.returncode == expect, (shown, done.returncode, done.stderr)
    return done.stdout


def write_cli_evidence() -> None:
    shutil.rmtree(STATE_DIR, ignore_errors=True)
    log: list[str] = []
    created = json.loads(run(log, "new", "--goal", "Demo task for the control CLI"))
    tid = created["task_id"]
    run(log, "status", tid)
    run(log, "pause", tid, "--reason", "operator_pause")
    run(log, "status", tid)
    run(log, "resume", tid)
    run(log, "resume", tid, expect=1)
    run(log, "cancel", tid)
    run(log, "resume", tid, expect=1)
    run(log, "status", "does-not-exist", expect=2)
    run(log, "list")
    (EVIDENCE / "cli_status.txt").write_text("\n".join(log), encoding="utf-8", newline="\n")


def write_schema_evidence() -> None:
    lines = [
        "# Task state schema and status transitions",
        "",
        f"Schema version: {TaskState.model_fields['schema_version'].default}",
        "",
        "## Fields of `TaskState`",
        "",
        "| Field | Type |",
        "|---|---|",
    ]
    for name, field in TaskState.model_fields.items():
        lines.append(f"| `{name}` | `{field.annotation}` |")
    lines += ["", "## Allowed status transitions", "", "| From | To |", "|---|---|"]
    for src in TaskStatus:
        targets = ", ".join(sorted(t.value for t in ALLOWED_TRANSITIONS[src])) or "(terminal)"
        lines.append(f"| {src.value} | {targets} |")
    terminal = ", ".join(sorted(s.value for s in TERMINAL_STATUSES))
    lines += ["", f"Terminal statuses: {terminal}.", ""]
    (EVIDENCE / "state_schema.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_cli_evidence()
    write_schema_evidence()
    print("written: lab2/evidence/cli_status.txt, lab2/evidence/state_schema.md")
