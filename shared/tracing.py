from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

MAX_FIELD_CHARS = 4000


def redact(value: Any, secrets: Iterable[str] = (), max_chars: int = MAX_FIELD_CHARS) -> Any:
    secret_list = [s for s in secrets if s and len(s) >= 6]

    def walk(item: Any) -> Any:
        if isinstance(item, str):
            for secret in secret_list:
                item = item.replace(secret, "[REDACTED]")
            if len(item) > max_chars:
                item = item[:max_chars] + f"...[truncated {len(item) - max_chars} chars]"
            return item
        if isinstance(item, dict):
            return {str(k): walk(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [walk(v) for v in item]
        if item is None or isinstance(item, (bool, int, float)):
            return item
        return walk(str(item))

    return walk(value)


def message_text(msg: BaseMessage) -> str:
    content = msg.content
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def parse_tool_envelope(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {"ok": None}
    if isinstance(data, dict) and "ok" in data:
        error = data.get("error") or {}
        return {"ok": data["ok"], "error_code": error.get("code"), "truncated": data.get("truncated")}
    return {"ok": None}


def summarize_message(msg: BaseMessage) -> dict:
    out: dict[str, Any] = {"role": msg.type, "id": msg.id, "text": message_text(msg)}
    if isinstance(msg, AIMessage):
        out["tool_calls"] = [{"id": tc["id"], "name": tc["name"], "args": tc["args"]} for tc in msg.tool_calls]
        usage = msg.usage_metadata or {}
        out["usage"] = {k: usage.get(k, 0) for k in ("input_tokens", "output_tokens", "total_tokens")}
        out["finish_reason"] = (msg.response_metadata or {}).get("finish_reason")
    if isinstance(msg, ToolMessage):
        out["tool_call_id"] = msg.tool_call_id
        out["name"] = msg.name
        out.update(parse_tool_envelope(out["text"]))
    return out


class TraceWriter:
    def __init__(self, path: Path | str, session_id: str, secrets: Iterable[str] = ()) -> None:
        self.path = Path(path)
        self.session_id = session_id
        self._secrets = list(secrets)
        self._lock = threading.Lock()
        self._seq = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size:
            with open(self.path, "rb+") as fh:
                fh.seek(-1, 2)
                if fh.read(1) != b"\n":
                    fh.write(b"\n")

    def event(self, run_id: str | None, type_: str, **fields: Any) -> None:
        with self._lock:
            self._seq += 1
            record = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "seq": self._seq,
                "session_id": self.session_id,
                "run_id": run_id,
                "type": type_,
                **fields,
            }
            line = json.dumps(redact(record, self._secrets), ensure_ascii=False)
            with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line + "\n")


def read_trace(path: Path | str) -> list[dict]:
    """Trace records; a line cut by a killed process is skipped."""
    records = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    return records
