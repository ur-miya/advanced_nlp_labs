from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from shared.paths import ensure_directory, normalize_relative, resolve_safe
from shared.results import ToolResult
from shared.tools import limits
from shared.tools.common import ToolArgumentError, ToolFailure, sha256_file, tool_guard

MODES = ("overwrite", "append")
SOURCE_ZONES = ("input", "data")
DEST_ZONE = "data"


def _prepare_parent(target: Path, rel: str) -> None:
    for ancestor in reversed(target.parents):
        if ancestor.exists() and not ancestor.is_dir():
            raise ToolFailure("not_a_directory", f"a parent of the path is a file: {rel!r}")
    ensure_directory(target.parent)


@tool_guard
def write(workspace: Path, path: Any, content: Any, mode: Any = None) -> ToolResult:
    """Write UTF-8 text (mode: overwrite or append); missing parent folders are created."""
    mode = "overwrite" if mode is None else mode
    if not isinstance(mode, str) or mode.strip().lower() not in MODES:
        raise ToolArgumentError("mode must be 'overwrite' or 'append'")
    mode = mode.strip().lower()
    if not isinstance(content, str):
        raise ToolArgumentError("content must be a string")
    if "\x00" in content:
        raise ToolArgumentError("content must not contain NUL characters")
    try:
        payload = content.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolArgumentError("content is not valid UTF-8 text")
    if len(payload) > limits.MAX_WRITE_BYTES:
        raise ToolFailure(
            "content_too_large", f"content is {len(payload)} bytes; the limit is {limits.MAX_WRITE_BYTES}"
        )

    sp = resolve_safe(workspace, path)
    target = sp.absolute
    if target.is_dir():
        raise ToolFailure("is_a_directory", f"path is a directory: {sp.rel!r}")
    created = not target.exists()
    _prepare_parent(target, sp.rel)

    if mode == "append":
        with open(target, "ab") as fh:
            fh.write(payload)
    else:
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            with open(tmp, "wb") as fh:
                fh.write(payload)
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink()

    data = {
        "path": sp.rel,
        "mode": mode,
        "bytes_written": len(payload),
        "created": created,
        "size_bytes": target.stat().st_size,
        "sha256": sha256_file(target),
    }
    return ToolResult.success(data)


def _free_destination(dir_abs: Path, dir_rel: str, name: str) -> str:
    """Return a workspace-relative path in dir_abs whose file name is not taken."""
    stem, suffix = os.path.splitext(name)
    candidate = name
    counter = 2
    while (dir_abs / candidate).exists():
        candidate = f"{stem}_{counter}{suffix}"
        counter += 1
    return f"{dir_rel}/{candidate}" if dir_rel else candidate


@tool_guard
def move(workspace: Path, source: Any, destination: Any) -> ToolResult:
    """Move a file from input/ to data/ or between data/ folders; never overwrites."""
    root_real = Path(workspace).resolve(strict=True)

    src = resolve_safe(workspace, source, must_exist=True)
    if root_real.joinpath(*normalize_relative(source).split("/")).is_symlink():
        raise ToolFailure("symlink_not_allowed", f"source is a symbolic link: {src.rel!r}")
    if "/" not in src.rel or src.rel.split("/")[0] not in SOURCE_ZONES:
        raise ToolFailure("source_not_allowed", f"only files inside input/ or data/ can be moved: {src.rel!r}")
    if src.absolute.is_dir():
        raise ToolFailure("is_a_directory", f"only files can be moved, this is a directory: {src.rel!r}")

    dst = resolve_safe(workspace, destination)
    if not dst.rel.startswith(f"{DEST_ZONE}/"):
        raise ToolFailure("destination_not_allowed", "destination must be a file path inside data/")
    if dst.absolute == src.absolute or (dst.absolute.exists() and os.path.samefile(src.absolute, dst.absolute)):
        raise ToolFailure("same_path", f"source and destination are the same file: {src.rel!r}")

    if dst.absolute.is_dir():
        suggestion = _free_destination(dst.absolute, dst.rel, src.absolute.name)
        raise ToolFailure(
            "destination_is_directory",
            f"destination is an existing directory: {dst.rel!r}. Give a full file path, for example {suggestion!r}.",
            {"suggested_destination": suggestion},
        )
    if dst.absolute.exists():
        suggestion = _free_destination(dst.absolute.parent, dst.rel.rpartition("/")[0], dst.absolute.name)
        raise ToolFailure(
            "destination_exists",
            f"destination already exists: {dst.rel!r}. Choose another name, for example {suggestion!r}, "
            "or ask the user.",
            {"suggested_destination": suggestion},
        )

    _prepare_parent(dst.absolute, dst.rel)
    before = sha256_file(src.absolute)
    try:
        os.rename(src.absolute, dst.absolute)
    except FileExistsError:
        raise ToolFailure("destination_exists", f"destination already exists: {dst.rel!r}")
    if src.absolute.exists() or not dst.absolute.exists() or sha256_file(dst.absolute) != before:
        raise ToolFailure("integrity_error", "the move could not be verified")

    data = {
        "source": src.rel,
        "destination": dst.rel,
        "size_bytes": dst.absolute.stat().st_size,
        "sha256": before,
    }
    return ToolResult.success(data)
