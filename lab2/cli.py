from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from shared.config import ROOT
from shared.harness.state import InvalidTransition, TaskState, TaskStatus
from shared.harness.store import TaskNotFound, TaskStore

DB_NAME = "harness.sqlite"

_ACTIONS = {
    "pause": (TaskStatus.PAUSED, "user_request"),
    "resume": (TaskStatus.QUEUED, "resumed_by_user"),
    "cancel": (TaskStatus.CANCELLED, "user_request"),
}


def default_state_dir() -> Path:
    override = os.environ.get("HARNESS_STATE_DIR", "").strip()
    return Path(override) if override else ROOT / "lab2" / "state"


def summarize(state: TaskState) -> dict:
    return {
        "task_id": state.task_id,
        "thread_id": state.thread_id,
        "goal": state.goal,
        "status": state.status.value,
        "status_reason": state.status_reason,
        "version": state.version,
        "updated_at": state.updated_at,
        "usage": state.usage.model_dump(),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m lab2.cli", description="Harness task control")
    parser.add_argument("--state-dir", default=None, help="directory with harness.sqlite")
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="create a queued task")
    new.add_argument("--goal", required=True)
    sub.add_parser("list", help="list all tasks")
    status = sub.add_parser("status", help="show one task")
    status.add_argument("task_id")
    status.add_argument("--full", action="store_true", help="print the whole state")
    for name in _ACTIONS:
        action = sub.add_parser(name, help=f"{name} a task")
        action.add_argument("task_id")
        action.add_argument("--reason", default="")
    return parser


def _emit(payload: object) -> None:
    print(json.dumps(payload, indent=2))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state_dir = Path(args.state_dir) if args.state_dir else default_state_dir()
    store = TaskStore(state_dir / DB_NAME)
    try:
        if args.command == "new":
            _emit(summarize(store.create(args.goal)))
        elif args.command == "list":
            _emit([summarize(s) for s in store.list()])
        elif args.command == "status":
            state = store.get(args.task_id)
            _emit(state.model_dump(mode="json") if args.full else summarize(state))
        else:
            target, default_reason = _ACTIONS[args.command]
            reason = args.reason or default_reason
            _emit(summarize(store.update(args.task_id, lambda s: s.transition(target, reason))))
        return 0
    except TaskNotFound as exc:
        print(f"error: task not found: {exc.args[0]}", file=sys.stderr)
        return 2
    except InvalidTransition as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
