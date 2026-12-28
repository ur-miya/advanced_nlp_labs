# Durable registry of subtasks, frozen scopes and scan cursors (shared by the parent and child processes).
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS subtasks(task_id TEXT PRIMARY KEY, parent_task_id TEXT, kind TEXT, request TEXT, "
    "folder TEXT, budget_tokens INTEGER, cfg TEXT, pid INTEGER, created_at REAL, result TEXT, forwarded TEXT DEFAULT '{}')",
    "CREATE TABLE IF NOT EXISTS scope_meta(task_id TEXT PRIMARY KEY, folder TEXT, mode TEXT)",
    "CREATE TABLE IF NOT EXISTS scope_docs(task_id TEXT, document_id TEXT, path TEXT, content_hash TEXT, "
    "fragments INTEGER, PRIMARY KEY(task_id, document_id))",
    "CREATE TABLE IF NOT EXISTS scans(task_id TEXT, key TEXT, cursor TEXT, done INTEGER, pages INTEGER, "
    "docs_scanned INTEGER, PRIMARY KEY(task_id, key))",
]


class Registry:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as c:
            for stmt in SCHEMA:
                c.execute(stmt)
            c.commit()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def _exec(self, sql: str, args: tuple = ()) -> None:
        with closing(self._conn()) as c:
            c.execute(sql, args)
            c.commit()

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def add_subtask(self, task_id: str, parent: str, kind: str, request: str, folder: str, budget: int, cfg: dict) -> None:
        self._exec("INSERT INTO subtasks(task_id,parent_task_id,kind,request,folder,budget_tokens,cfg,created_at) "
                   "VALUES(?,?,?,?,?,?,?,?)", (task_id, parent, kind, request, folder, budget, json.dumps(cfg), time.time()))

    def get_subtask(self, task_id: str) -> dict | None:
        rows = self._all("SELECT * FROM subtasks WHERE task_id=?", (task_id,))
        return rows[0] if rows else None

    def children(self, parent: str | None = None) -> list[dict]:
        if parent:
            return self._all("SELECT * FROM subtasks WHERE parent_task_id=? ORDER BY created_at", (parent,))
        return self._all("SELECT * FROM subtasks ORDER BY created_at")

    def set_pid(self, task_id: str, pid: int) -> None:
        self._exec("UPDATE subtasks SET pid=? WHERE task_id=?", (pid, task_id))

    def set_budget(self, task_id: str, budget: int) -> None:
        self._exec("UPDATE subtasks SET budget_tokens=? WHERE task_id=?", (budget, task_id))

    def set_result(self, task_id: str, result: dict) -> None:
        self._exec("UPDATE subtasks SET result=? WHERE task_id=?", (json.dumps(result, ensure_ascii=False), task_id))

    def clear_result(self, task_id: str) -> None:
        self._exec("UPDATE subtasks SET result=NULL WHERE task_id=?", (task_id,))

    def set_forwarded(self, task_id: str, usage: dict) -> None:
        self._exec("UPDATE subtasks SET forwarded=? WHERE task_id=?", (json.dumps(usage), task_id))

    def freeze(self, task_id: str, folder: str, mode: str, docs: list[dict]) -> None:
        self._exec("INSERT OR IGNORE INTO scope_meta(task_id,folder,mode) VALUES(?,?,?)", (task_id, folder, mode))
        for d in docs:
            self._exec("INSERT OR IGNORE INTO scope_docs VALUES(?,?,?,?,?)",
                       (task_id, d["document_id"], d["path"], d["content_hash"], d["fragments"]))

    def scope(self, task_id: str) -> tuple[dict | None, list[dict]]:
        meta = self._all("SELECT * FROM scope_meta WHERE task_id=?", (task_id,))
        docs = self._all("SELECT * FROM scope_docs WHERE task_id=? ORDER BY path", (task_id,))
        return (meta[0] if meta else None), docs

    def record_scan(self, task_id: str, key: str, cursor_given: bool, next_cursor: str | None, done: bool, docs: int) -> None:
        rows = self._all("SELECT * FROM scans WHERE task_id=? AND key=?", (task_id, key))
        pages, seen = (rows[0]["pages"] + 1, rows[0]["docs_scanned"] + docs) if rows and cursor_given else (1, docs)
        self._exec("INSERT OR REPLACE INTO scans VALUES(?,?,?,?,?,?)",
                   (task_id, key, next_cursor, int(done), pages, seen))

    def scans(self, task_id: str) -> list[dict]:
        return self._all("SELECT key,cursor,done,pages,docs_scanned FROM scans WHERE task_id=? ORDER BY key", (task_id,))
