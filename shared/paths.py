from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

MAX_PATH_CHARS = 1024
_DRIVE = re.compile(r"^[A-Za-z]:")
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class PathSecurityError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SafePath:
    rel: str  # POSIX path relative to the workspace root ("" for the root itself)
    absolute: Path  # resolved absolute path, for internal use only


def normalize_relative(user_path: object) -> str:
    if not isinstance(user_path, str):
        raise PathSecurityError("invalid_path", "path must be a string")
    if not user_path.strip():
        raise PathSecurityError("invalid_path", "path must not be empty")
    if len(user_path) > MAX_PATH_CHARS:
        raise PathSecurityError("invalid_path", f"path is longer than {MAX_PATH_CHARS} characters")
    if any(ord(ch) < 32 for ch in user_path):
        raise PathSecurityError("invalid_path", "path contains control characters")

    p = user_path.replace("\\", "/")
    if p.startswith("/") or _DRIVE.match(p):
        raise PathSecurityError("absolute_path_not_allowed", f"absolute paths are not allowed: {user_path!r}")
    if ":" in p:
        raise PathSecurityError("invalid_path", f"':' is not allowed in paths: {user_path!r}")

    parts: list[str] = []
    for comp in p.split("/"):
        if comp in ("", "."):
            continue
        if comp == "..":
            raise PathSecurityError("parent_traversal", f"'..' is not allowed in paths: {user_path!r}")
        if comp != comp.rstrip(" ."):
            raise PathSecurityError("invalid_path", f"path component ends with a dot or space: {user_path!r}")
        if comp.split(".")[0].upper() in _RESERVED:
            raise PathSecurityError("invalid_path", f"reserved device name in path: {user_path!r}")
        parts.append(comp)
    return "/".join(parts)


def _is_link(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", lambda: False)
    try:
        return path.is_symlink() or bool(is_junction())
    except OSError:
        return False


def _walk(root_real: Path, rel: str) -> Path:

    cur = root_real
    for comp in rel.split("/") if rel else []:
        nxt = cur / comp
        if _is_link(nxt):
            try:
                target = nxt.resolve(strict=True)
            except FileNotFoundError:
                raise PathSecurityError("symlink_escape", f"a link in the path points nowhere: {rel!r}") from None
            except (OSError, RuntimeError):
                raise PathSecurityError("invalid_path", f"path cannot be resolved: {rel!r}") from None
            if not target.is_relative_to(root_real):
                raise PathSecurityError("symlink_escape", f"path resolves outside the workspace: {rel!r}")
            nxt = target
        cur = nxt
    return cur


def resolve_safe(
    root: Path | str,
    user_path: object,
    *,
    must_exist: bool = False,
    allow_root: bool = False,
) -> SafePath:
    rel = normalize_relative(user_path)
    if rel == "" and not allow_root:
        raise PathSecurityError("invalid_path", "path must point inside the workspace, not to its root")

    root_real = Path(root).resolve(strict=True)
    real = _walk(root_real, rel)
    if real.exists():
        try:
            canonical = real.resolve(strict=True)
        except (OSError, RuntimeError):
            canonical = real
        if not canonical.is_relative_to(root_real):
            raise PathSecurityError("path_outside_workspace", f"path resolves outside the workspace: {rel!r}")
        real = canonical
    if must_exist and not real.exists():
        raise PathSecurityError("not_found", f"path does not exist: {rel!r}")

    out_rel = "" if real == root_real else real.relative_to(root_real).as_posix()
    return SafePath(rel=out_rel, absolute=real)


def ensure_directory(path: Path) -> None:
    for attempt in range(10):
        try:
            path.mkdir(parents=True, exist_ok=True)
            return
        except (PermissionError, FileExistsError):
            if path.is_dir():
                return
            time.sleep(0.01 * (attempt + 1))
    path.mkdir(parents=True, exist_ok=True)
