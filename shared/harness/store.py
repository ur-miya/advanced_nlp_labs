from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Callable

from shared.harness.state import TaskState, utc_now

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    status TEXT NOT NULL,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    state_json TEXT NOT NULL
)
"""


class TaskNotFound(KeyError):
    pass


class TaskStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path), isolation_level=None, check_same_thread=False, timeout=30
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "TaskStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @staticmethod
    def _decode(raw: str) -> TaskState:
        return TaskState.model_validate_json(raw)

    def create(self, goal: str, *, plan: list[str] | None = None) -> TaskState:
        state = TaskState.new(goal, plan=plan)
        with self._lock:
            self._conn.execute(
                "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?)",
                (state.task_id, state.thread_id, state.status.value, state.version,
                 state.created_at, state.updated_at, state.model_dump_json()),
            )
        return state

    def get(self, task_id: str) -> TaskState:
        with self._lock:
            row = self._conn.execute(
                "SELECT state_json FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        if row is None:
            raise TaskNotFound(task_id)
        return self._decode(row[0])

    def list(self) -> list[TaskState]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT state_json FROM tasks ORDER BY created_at, task_id"
            ).fetchall()
        return [self._decode(r[0]) for r in rows]

    def update(self, task_id: str, mutate: Callable[[TaskState], TaskState]) -> TaskState:
        """Read-modify-write in one write transaction; a failing mutate changes nothing."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    "SELECT state_json FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if row is None:
                    raise TaskNotFound(task_id)
                current = self._decode(row[0])
                new = mutate(current).model_copy(
                    update={"version": current.version + 1, "updated_at": utc_now()}
                )
                self._conn.execute(
                    "UPDATE tasks SET status = ?, version = ?, updated_at = ?, state_json = ? "
                    "WHERE task_id = ?",
                    (new.status.value, new.version, new.updated_at, new.model_dump_json(), task_id),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
        return new
