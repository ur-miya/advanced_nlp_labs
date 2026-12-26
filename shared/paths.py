from __future__ import annotations

import re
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
    """Validate and normalize a user-supplied path. Returns '' for the workspace root."""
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


def _has_link(root_real: Path, rel: str) -> bool:
    cur = root_real
    for comp in rel.split("/"):
        cur = cur / comp
        is_junction = getattr(cur, "is_junction", lambda: False)
        if cur.is_symlink() or is_junction():
            return True
        if not cur.exists():
            break
    return False


def resolve_safe(
    root: Path | str,
    user_path: object,
    *,
    must_exist: bool = False,
    allow_root: bool = False,
) -> SafePath:
    """Resolve a user path inside `root` or raise PathSecurityError."""
    rel = normalize_relative(user_path)
    if rel == "" and not allow_root:
        raise PathSecurityError("invalid_path", "path must point inside the workspace, not to its root")

    root_real = Path(root).resolve(strict=True)
    candidate = root_real.joinpath(*rel.split("/")) if rel else root_real
    real = candidate.resolve(strict=False)

    if not real.is_relative_to(root_real):
        code = "symlink_escape" if rel and _has_link(root_real, rel) else "path_outside_workspace"
        raise PathSecurityError(code, f"path resolves outside the workspace: {rel!r}")
    if must_exist and not real.exists():
        raise PathSecurityError("not_found", f"path does not exist: {rel!r}")

    out_rel = "" if real == root_real else real.relative_to(root_real).as_posix()
    return SafePath(rel=out_rel, absolute=real)
