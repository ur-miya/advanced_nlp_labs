from __future__ import annotations

import functools
import hashlib
from pathlib import Path
from typing import Any, Callable

from shared.paths import PathSecurityError
from shared.results import ToolResult


class ToolArgumentError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ToolFailure(Exception):
    def __init__(self, code: str, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def tool_guard(fn: Callable[..., ToolResult]) -> Callable[..., ToolResult]:
    """Convert every failure into a ToolResult; tools never raise to the agent."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
        try:
            return fn(*args, **kwargs)
        except PathSecurityError as exc:
            return ToolResult.fail(exc.code, exc.message)
        except ToolFailure as exc:
            return ToolResult.fail(exc.code, exc.message, exc.data)
        except ToolArgumentError as exc:
            return ToolResult.fail("invalid_argument", exc.message)
        except UnicodeDecodeError:
            return ToolResult.fail("not_utf8", "file is not valid UTF-8 text")
        except OSError as exc:
            return ToolResult.fail("io_error", f"I/O error: {type(exc).__name__}")

    return wrapper


def check_int(name: str, value: Any, *, lo: int, hi: int, default: int | None = None) -> int:
    if value is None:
        if default is None:
            raise ToolArgumentError(f"{name} is required")
        return default
    if isinstance(value, bool):
        raise ToolArgumentError(f"{name} must be an integer between {lo} and {hi}")
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value)
    elif isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or not lo <= value <= hi:
        raise ToolArgumentError(f"{name} must be an integer between {lo} and {hi}")
    return value


def check_bool(name: str, value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no"}:
            return False
    raise ToolArgumentError(f"{name} must be true or false")


def clip(text: str, limit: int) -> tuple[str, bool]:
    return (text[:limit], True) if len(text) > limit else (text, False)


def count_lines(text: str) -> int:
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()
