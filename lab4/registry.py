from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from lab4.config import STATE_DIR


class BatchRegistry:
    def __init__(self, path: Path | None = None) -> None:
        path = path or STATE_DIR / "batches.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS attempts (batch_id TEXT, attempt INTEGER, task_id TEXT, "
                        "resumed INTEGER, workflow_id TEXT, run_id TEXT, ts REAL, "
                        "PRIMARY KEY (batch_id, attempt, run_id))")
        self.db.commit()

    def task_for(self, batch_id: str) -> str | None:
        row = self.db.execute("SELECT task_id FROM attempts WHERE batch_id=? AND task_id IS NOT NULL "
                              "ORDER BY ts DESC LIMIT 1", (batch_id,)).fetchone()
        return row[0] if row else None

    def record(self, batch_id: str, attempt: int, task_id: str, resumed: bool, workflow_id: str, run_id: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?)",
                        (batch_id, attempt, task_id, int(resumed), workflow_id, run_id or "", time.time()))
        self.db.commit()

    def rows(self, batch_id: str) -> list[tuple]:
        return self.db.execute("SELECT attempt, task_id, resumed, workflow_id, run_id FROM attempts "
                               "WHERE batch_id=? ORDER BY ts", (batch_id,)).fetchall()

    def close(self) -> None:
        self.db.close()