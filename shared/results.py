from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ToolError:
    code: str
    message: str


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: Any = None
    error: ToolError | None = None
    truncated: bool = False

    @classmethod
    def success(cls, data: Any = None, *, truncated: bool = False) -> "ToolResult":
        return cls(ok=True, data=data, truncated=truncated)

    @classmethod
    def fail(cls, code: str, message: str, data: Any = None) -> "ToolResult":
        return cls(ok=False, data=data, error=ToolError(code=code, message=message))

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)
