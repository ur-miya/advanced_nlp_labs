from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

from shared.paths import SafePath, resolve_safe
from shared.results import ToolResult
from shared.tools import limits
from shared.tools.common import ToolFailure, check_int, clip, count_lines, tool_guard


def _open_text(path: Path):
    return open(path, "r", encoding="utf-8-sig", newline=None)


def _existing_file(workspace: Path, path: Any) -> SafePath:
    sp = resolve_safe(workspace, path, must_exist=True)
    if sp.absolute.is_dir():
        raise ToolFailure("is_a_directory", f"path is a directory, use ls: {sp.rel!r}")
    return sp


def _total_lines(path: Path) -> int:
    with _open_text(path) as fh:
        return sum(1 for _ in fh)


def _slice(rel: str, text: str, start_line: int, total_lines: int) -> dict:
    n = count_lines(text)
    return {
        "path": rel,
        "text": text,
        "start_line": start_line if n else 0,
        "end_line": start_line + n - 1 if n else 0,
        "total_lines": total_lines,
    }


@tool_guard
def cat(workspace: Path, path: Any) -> ToolResult:
    """Return the file text (up to MAX_OUTPUT_CHARS characters)."""
    sp = _existing_file(workspace, path)
    with _open_text(sp.absolute) as fh:
        text = fh.read(limits.MAX_OUTPUT_CHARS + 1)
    text, truncated = clip(text, limits.MAX_OUTPUT_CHARS)
    data = _slice(sp.rel, text, 1, _total_lines(sp.absolute))
    if truncated:
        data["hint"] = "output truncated; use head, tail or grep to read specific parts"
    return ToolResult.success(data, truncated=truncated)


@tool_guard
def head(workspace: Path, path: Any, n: Any = None) -> ToolResult:
    """Return the first n lines (default 10)."""
    n = check_int("n", n, lo=1, hi=limits.MAX_HEAD_TAIL_LINES, default=limits.DEFAULT_HEAD_TAIL_LINES)
    sp = _existing_file(workspace, path)
    lines: list[str] = []
    total = 0
    with _open_text(sp.absolute) as fh:
        for line in fh:
            total += 1
            if total <= n:
                lines.append(line)
    text, truncated = clip("".join(lines), limits.MAX_OUTPUT_CHARS)
    return ToolResult.success(_slice(sp.rel, text, 1, total), truncated=truncated)


@tool_guard
def tail(workspace: Path, path: Any, n: Any = None) -> ToolResult:
    """Return the last n lines (default 10)."""
    n = check_int("n", n, lo=1, hi=limits.MAX_HEAD_TAIL_LINES, default=limits.DEFAULT_HEAD_TAIL_LINES)
    sp = _existing_file(workspace, path)
    window: deque[str] = deque(maxlen=n)
    total = 0
    with _open_text(sp.absolute) as fh:
        for line in fh:
            total += 1
            window.append(line)

    kept = list(window)
    start = total - len(kept) + 1
    limit = limits.MAX_OUTPUT_CHARS
    chars = sum(len(x) for x in kept)
    truncated = False
    while chars > limit and len(kept) > 1:
        chars -= len(kept.pop(0))
        start += 1
        truncated = True
    text = "".join(kept)
    if len(text) > limit:
        text, truncated = text[-limit:], True
    return ToolResult.success(_slice(sp.rel, text, start, total), truncated=truncated)


@tool_guard
def ls(workspace: Path, path: Any = ".") -> ToolResult:
    """List a directory: directories first, then files, sorted by name."""
    sp = resolve_safe(workspace, path, must_exist=True, allow_root=True)
    if not sp.absolute.is_dir():
        raise ToolFailure("not_a_directory", f"path is not a directory: {sp.rel or '.'!r}")

    children = sorted(sp.absolute.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower(), c.name))
    entries = []
    for child in children[: limits.MAX_LS_ENTRIES]:
        if child.is_symlink():
            entries.append({"name": child.name, "type": "symlink", "size": None})
        elif child.is_dir():
            entries.append({"name": child.name, "type": "dir", "size": None})
        else:
            entries.append({"name": child.name, "type": "file", "size": child.stat().st_size})
    data = {"path": sp.rel or ".", "entries": entries, "total_entries": len(children)}
    return ToolResult.success(data, truncated=len(children) > limits.MAX_LS_ENTRIES)
