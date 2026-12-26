from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

SCHEMA_VERSION = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED})

ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.QUEUED: frozenset(
        {TaskStatus.RUNNING, TaskStatus.PAUSED, TaskStatus.CANCELLED, TaskStatus.FAILED}
    ),
    TaskStatus.RUNNING: frozenset(
        {TaskStatus.PAUSED, TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}
    ),
    TaskStatus.PAUSED: frozenset({TaskStatus.QUEUED, TaskStatus.CANCELLED, TaskStatus.FAILED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


class InvalidTransition(ValueError):
    pass


class UrlStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


class UrlItem(BaseModel):
    url: str
    status: UrlStatus = UrlStatus.PENDING
    reason: str = ""  # why the URL was selected or rejected
    attempts: int = 0
    error: str = ""


class ProcessedRange(BaseModel):
    document_id: str
    content_hash: str
    start: int
    end: int
    unit: str = "line"


class EvidenceItem(BaseModel):
    claim: str
    source: str  # document_id or URL
    locator: str = ""  # range, page or quote anchor


class ArtifactRef(BaseModel):
    artifact_id: str
    path: str
    size_bytes: int = 0
    sha256: str = ""


class Usage(BaseModel):
    wall_seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    steps: int = 0
    web_searches: int = 0
    http_requests: int = 0
    cache_hits: int = 0


class TaskState(BaseModel):
    schema_version: int = SCHEMA_VERSION
    task_id: str
    thread_id: str
    goal: str = Field(min_length=1)
    status: TaskStatus = TaskStatus.QUEUED
    status_reason: str = ""
    plan: list[str] = Field(default_factory=list)
    url_queue: list[UrlItem] = Field(default_factory=list)
    queries: list[str] = Field(default_factory=list)
    processed_ranges: list[ProcessedRange] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    summary: str = ""
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    version: int = 0  # row version, bumped by the store on every update
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)

    @classmethod
    def new(cls, goal: str, *, plan: list[str] | None = None) -> "TaskState":
        task_id = uuid.uuid4().hex
        return cls(task_id=task_id, thread_id=task_id, goal=goal, plan=list(plan or []))

    def transition(self, new_status: TaskStatus, reason: str = "") -> "TaskState":
        allowed = ALLOWED_TRANSITIONS[self.status]
        if new_status not in allowed:
            raise InvalidTransition(
                f"cannot change status from {self.status.value} to {new_status.value}"
            )
        return self.model_copy(
            update={"status": new_status, "status_reason": reason, "updated_at": utc_now()}
        )
