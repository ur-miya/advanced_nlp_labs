from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable

from shared.paths import resolve_safe
from shared.results import ToolResult
from shared.tools import limits
from shared.tools.common import ToolArgumentError, ToolFailure, check_bool, check_int, tool_guard

_is_junction = getattr(os.path, "isjunction", lambda p: False)


def _is_link(path: str) -> bool:
    return os.path.islink(path) or _is_junction(path)


def _make_matcher(pattern: str, regex: bool, ignore_case: bool) -> Callable[[str], bool]:
    if regex:
        try:
            rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as exc:
            raise ToolFailure("invalid_pattern", f"invalid regular expression: {exc}")
        return lambda line: rx.search(line[: limits.MAX_REGEX_LINE_CHARS]) is not None
    if ignore_case:
        needle = pattern.casefold()
        return lambda line: needle in line.casefold()
    return lambda line: pattern in line


def _collect_files(base: Path, recursive: bool) -> tuple[list[Path], bool]:
    found: list[Path] = []
    capped = False
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        if recursive:
            dirnames[:] = [d for d in dirnames if not _is_link(os.path.join(dirpath, d))]
        else:
            dirnames[:] = []
        for name in filenames:
            full = os.path.join(dirpath, name)
            if _is_link(full):
                continue
            if len(found) >= limits.MAX_FILES_SCANNED:
                capped = True
                break
            found.append(Path(full))
        if capped:
            break
    return found, capped


@tool_guard
def grep(
    workspace: Path,
    pattern: Any,
    path: Any = ".",
    recursive: Any = None,
    max_matches: Any = None,
    regex: Any = None,
    ignore_case: Any = None,
) -> ToolResult:
    """Find a literal substring (or a regex when regex=true) in a file or folder."""
    if not isinstance(pattern, str) or not pattern:
        raise ToolArgumentError("pattern must be a non-empty string")
    if len(pattern) > limits.MAX_PATTERN_CHARS:
        raise ToolArgumentError(f"pattern is longer than {limits.MAX_PATTERN_CHARS} characters")
    recursive = check_bool("recursive", recursive)
    regex = check_bool("regex", regex)
    ignore_case = check_bool("ignore_case", ignore_case)
    max_matches = check_int(
        "max_matches", max_matches, lo=1, hi=limits.MAX_MATCHES_LIMIT, default=limits.DEFAULT_MAX_MATCHES
    )

    sp = resolve_safe(workspace, path, must_exist=True, allow_root=True)
    matcher = _make_matcher(pattern, regex, ignore_case)
    root_real = Path(workspace).resolve()

    if sp.absolute.is_dir():
        files, capped = _collect_files(sp.absolute, recursive)
    else:
        files, capped = [sp.absolute], False
    files.sort(key=lambda f: f.relative_to(root_real).as_posix().casefold())

    matches: list[dict] = []
    total = scanned = skipped = used = 0
    budget_full = False
    for f in files:
        rel = f.relative_to(root_real).as_posix()
        found: list[tuple[int, str]] = []
        try:
            with open(f, "r", encoding="utf-8-sig", newline=None) as fh:
                for number, line in enumerate(fh, 1):
                    text = line.rstrip("\n")
                    if matcher(text):
                        found.append((number, text))
        except (UnicodeDecodeError, OSError):
            skipped += 1
            continue
        scanned += 1
        for number, text in found:
            total += 1
            if budget_full or len(matches) >= max_matches:
                continue
            shown = text[: limits.MAX_LINE_CHARS]
            cost = len(rel) + len(shown) + 20
            if used + cost > limits.MAX_OUTPUT_CHARS:
                budget_full = True
                continue
            used += cost
            matches.append({"path": rel, "line": number, "text": shown})

    remaining = total - len(matches)
    data: dict[str, Any] = {
        "pattern": pattern,
        "path": sp.rel or ".",
        "recursive": recursive,
        "regex": regex,
        "files_scanned": scanned,
        "skipped_files": skipped,
        "total_matches": total,
        "returned": len(matches),
        "remaining": remaining,
        "matches": matches,
    }
    if capped:
        data["hint"] = "file scan limit reached; narrow the path"
    return ToolResult.success(data, truncated=remaining > 0 or capped)
