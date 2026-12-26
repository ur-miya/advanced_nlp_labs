from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.harness.state import ArtifactRef
from shared.results import ToolResult
from shared.tools.langchain_tools import _validation_error
from shared.tracing import TraceWriter, message_text

ARTIFACT_ID_RE = re.compile(r"art_[0-9a-f]{16}")


class ArtifactStore:
    """Content-addressed text files: the same text always gets the same id."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, artifact_id: str) -> Path:
        if not ARTIFACT_ID_RE.fullmatch(artifact_id or ""):
            raise ValueError("invalid artifact id")
        return self.root / f"{artifact_id}.txt"

    def save(self, text: str) -> ArtifactRef:
        data = text.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        artifact_id = f"art_{digest[:16]}"
        path = self._path(artifact_id)
        if not path.exists() or path.stat().st_size != len(data):
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        return ArtifactRef(artifact_id=artifact_id, path=str(path), size_bytes=len(data), sha256=digest)

    def read(self, artifact_id: str, offset: int = 0, length: int = 3000) -> dict:
        path = self._path(artifact_id)
        if not path.exists():
            raise FileNotFoundError(artifact_id)
        text = path.read_bytes().decode("utf-8")
        end = min(len(text), offset + length)
        chunk = text[offset:end]
        return {"artifact_id": artifact_id, "offset": offset, "length": len(chunk), "size_chars": len(text),
                "text": chunk, "next_offset": end if end < len(text) else None, "eof": end >= len(text)}


class ReadArtifactArgs(BaseModel):
    artifact_id: str = Field(description="Identifier from a truncated tool result, for example 'art_0123456789abcdef'.")
    offset: int = Field(default=0, description="Character offset to start from; use next_offset of the previous result.")
    length: int = Field(default=3000, description="Number of characters to read; larger values are cut to the limit.")


def build_artifact_tools(store: ArtifactStore, max_chars: int) -> list[StructuredTool]:
    def _read_artifact(artifact_id: str, offset: int = 0, length: int = 3000) -> str:
        if offset < 0 or length < 1:
            return ToolResult.fail("invalid_argument", "offset must be >= 0 and length >= 1").to_json()
        try:
            data = store.read(artifact_id, offset, min(length, max_chars))
        except ValueError:
            return ToolResult.fail("invalid_argument", "invalid artifact id").to_json()
        except FileNotFoundError:
            return ToolResult.fail("artifact_not_found", f"no artifact {artifact_id}").to_json()
        if offset > data["size_chars"]:
            return ToolResult.fail("offset_out_of_range", f"the artifact has {data['size_chars']} characters").to_json()
        return ToolResult.success(data).to_json()

    return [StructuredTool.from_function(
        func=_read_artifact, name="read_artifact", args_schema=ReadArtifactArgs,
        handle_validation_error=_validation_error,
        description=("Read a slice of a stored tool output by character offset. Use it when a tool result says it "
                     "was truncated and gives an artifact_id and next_offset. One call returns a limited number "
                     "of characters; continue from next_offset until it is null."))]


def _split(text: str) -> tuple[dict, str]:
    """Separate the readable body of a tool result from its metadata."""
    try:
        env = json.loads(text)
    except ValueError:
        return {}, text
    data = env.get("data") if isinstance(env, dict) else None
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        return {k: v for k, v in data.items() if k != "text"}, data["text"]
    return {}, text


class ToolOutputMiddleware(AgentMiddleware):
    """Caps every tool result and the sum of results per step; the full text goes to an artifact."""

    def __init__(self, store: ArtifactStore, *, max_result_chars: int, max_step_chars: int,
                 exempt: tuple[str, ...] = ("read_artifact",), tracer: TraceWriter | None = None,
                 on_artifact: Callable[[ArtifactRef], None] | None = None) -> None:
        super().__init__()
        self.store = store
        self.max_result_chars = max_result_chars
        self.max_step_chars = max_step_chars
        self.exempt = exempt
        self.tracer = tracer
        self.on_artifact = on_artifact
        self.run_id: str | None = None
        self._lock = threading.Lock()
        self._used = 0

    def before_model(self, state: Any, runtime: Any) -> None:
        with self._lock:
            self._used = 0
        return None

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        return self._limit(request, handler(request))

    async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        return self._limit(request, await handler(request))

    def _limit(self, request: Any, result: Any) -> Any:
        if not isinstance(result, ToolMessage):
            return result
        name = request.tool_call.get("name", "")
        text = message_text(result)
        with self._lock:
            allowed = min(self.max_result_chars, max(0, self.max_step_chars - self._used))
            if name in self.exempt or len(text) <= allowed:
                self._used += len(text)
                return result
        meta, body = _split(text)
        ref = self.store.save(body)
        shown = min(allowed, len(body))
        more = shown < len(body)
        reason = "result_too_large" if len(text) > self.max_result_chars else "step_budget_exhausted"
        stub = ToolResult.success({
            "artifact_id": ref.artifact_id, "size_chars": len(body), "shown_chars": shown,
            "preview": body[:shown], "next_offset": shown if more else None,
            "read_with": (f"read_artifact(artifact_id='{ref.artifact_id}', offset={shown})" if more else None),
            "reason": reason, "meta": meta,
        }, truncated=True).to_json()
        with self._lock:
            self._used += len(stub)
        if self.tracer is not None:
            self.tracer.event(self.run_id, "tool_output_limited", tool=name, call_id=request.tool_call.get("id"),
                              original_chars=len(text), size_chars=len(body), shown_chars=shown,
                              artifact_id=ref.artifact_id, reason=reason)
        if self.on_artifact is not None:
            self.on_artifact(ref)
        return result.model_copy(update={"content": stub})
