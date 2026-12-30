from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from lab3 import ingest_runner as R
from shared.catalog import find_documents, load_catalog
from shared.harness.lock import TaskLock
from shared.harness.runner import run_task
from shared.harness.state import TaskStatus
from shared.levels.chunker import chunk_text
from shared.levels.schema import L0, L1, L2


@dataclass
class IngestResult:
    status: str  # needs_resume | nothing_to_ingest | <harness task status>
    task_id: str | None = None
    new_paths: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("completed", "nothing_to_ingest") and not self.problems


def data_scopes(workspace: Path) -> list[str]:
    return sorted(p.name for p in (workspace / "data").iterdir() if p.is_dir())


CONTINUE_PROMPT = (
    "The completion check failed: {missing}. Continue the same task. For every document under data/ that is "
    "registered in the catalog but not yet indexed, call index_document with a title, a one-sentence "
    "description and a 2-3 sentence summary written from what you read. Do not move files and do not "
    "register them again. If a tool fails, report the exact error code and message."
)


def run_task_resumable(rt: SimpleNamespace, goal: str, check: Callable[[], str | None], *,
                       resume_id: str | None = None, lock_timeout: float = 0.0,
                       on_task: Callable[[str], None] | None = None, recursion_limit: int = 400,
                       continue_prompt: str = CONTINUE_PROMPT, fresh: bool = False):
    """From lab3.ingest_runner.run_task_for, added: raises TaskLocked, reports task_id before the run, and
    sends a continue message when the agent had already ended its turn but the check still fails."""
    if resume_id:
        task = rt.store.get(resume_id)
        if task.status == TaskStatus.PAUSED:
            task = rt.store.update(resume_id, lambda s: s.transition(TaskStatus.QUEUED, "resume"))
    else:
        task = rt.store.create(goal)
    if on_task:
        on_task(task.task_id)
    lock = TaskLock(rt.state_dir / f"{task.task_id}.lock")
    lock.acquire(timeout_s=lock_timeout)
    try:
        agent, middleware, _ = rt.make_agent(task.task_id)
        resuming = bool(resume_id) and not fresh
        user_text = None if resuming else goal
        if resuming:
            snapshot = agent.get_state({"configurable": {"thread_id": task.thread_id}})
            values = getattr(snapshot, "values", None)
            if isinstance(values, dict) and not values.get("messages"):
                user_text = goal  
            else:
                missing = check()
                if missing is not None and not snapshot.next:
                    user_text = continue_prompt.format(missing=missing)
        return run_task(agent, rt.store, task.task_id, user_text, tracer=rt.tracer, middleware=middleware,
                        recursion_limit=recursion_limit, completion_check=check)
    finally:
        lock.release()


def verify_paths(rt: SimpleNamespace, paths: list[str]) -> list[str]:
    ws, es = rt.workspace, rt.es
    cat = load_catalog(ws)
    problems: list[str] = []
    for p in paths:
        recs = find_documents(cat, path=p)
        if not recs:
            problems.append(f"{p}: not in catalog")
            continue
        r = recs[0]
        text = (ws / p).read_text(encoding="utf-8", errors="replace")
        expected = len(chunk_text(text))
        l2 = es.count(index=L2, query={"term": {"document_id": r.document_id}})["count"]
        try:
            l1 = es.get(index=L1, id=r.document_id)["_source"]
            es.get(index=L0, id=r.document_id)
        except Exception:  # noqa: BLE001
            problems.append(f"{p}: missing L0 or L1 record")
            continue
        if r.indexing_status != "indexed":
            problems.append(f"{p}: catalog status {r.indexing_status}")
        if l2 != expected:
            problems.append(f"{p}: L2 has {l2} fragments, expected {expected}")
        if l1.get("summary_source") != "llm":
            problems.append(f"{p}: L1 summary is not written by the agent")
    return problems


def ingest_batch(rt: SimpleNamespace, files: list[Path], *, resume_id: str | None = None,
                 lock_timeout: float = 0.0, on_task: Callable[[str], None] | None = None,
                 log: Callable[[str], None] = print) -> IngestResult:
    ws = rt.workspace
    batch: dict[str, str] = {}  # sha256 -> file name (first occurrence wins)
    src: dict[str, Path] = {}
    skipped: list[str] = []
    for p in sorted(files):
        h = R.sha256_file(p)
        if h in batch:
            log(f"skipped {p.name} (duplicate inside the batch)")
            skipped.append(p.name)
            continue
        batch[h], src[h] = p.name, p
    known = R.catalog_status(ws)
    if all(h in known and known[h][1] == "indexed" for h in batch):
        return IngestResult("nothing_to_ingest", skipped=skipped, new_paths=[known[h][2] for h in batch])
    if not resume_id and any(h in known and known[h][1] != "indexed" for h in batch):
        return IngestResult("needs_resume", skipped=skipped)
    to_copy = [h for h in batch if h not in known]
    if not resume_id:
        (ws / "input").mkdir(parents=True, exist_ok=True)
        for h in to_copy:
            shutil.copy2(src[h], ws / "input" / batch[h])
    goal = R.input_goal(data_scopes(ws), len(to_copy))

    def check() -> str | None:
        cat = R.catalog_status(ws)
        left = [n for n in batch.values() if (ws / "input" / n).exists()]
        if left:
            return f"input/ still holds {left[:3]}"
        missing = [n for h, n in batch.items() if h not in cat or cat[h][1] != "indexed"]
        return f"{len(missing)} documents are not indexed yet, for example {missing[:3]}" if missing else None

    final = run_task_resumable(rt, goal, check, resume_id=resume_id, lock_timeout=lock_timeout, on_task=on_task)
    log(f"{final.status.value} {final.status_reason}")
    cat = R.catalog_status(ws)
    res = IngestResult(final.status.value, task_id=getattr(final, "task_id", None), skipped=skipped,
                       new_paths=[cat[h][2] for h in batch if h in cat], reason=str(final.status_reason))
    if final.status.value == "completed":
        res.problems = verify_paths(rt, res.new_paths)
    return res