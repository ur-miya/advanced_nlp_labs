from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from shared.paths import PathSecurityError, normalize_relative, resolve_safe
from shared.tools.common import sha256_file

CATALOG_NAME = "catalog.json"
LOCK_TIMEOUT = 10.0
LOCK_STALE = 30.0
IndexingStatus = Literal["not_indexed", "pending_sync", "indexed", "failed"]
_CATEGORY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
EMPTY_NOTE = "Empty file: nothing to index."


class CatalogError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    document_id: str
    original_path: str
    current_path: str
    title: str = Field(min_length=1, max_length=200)
    category: str
    content_hash: str
    indexing_status: IndexingStatus = "not_indexed"
    note: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("document_id")
    @classmethod
    def _check_uuid(cls, value: str) -> str:
        try:
            ok = str(uuid.UUID(value)) == value
        except ValueError:
            ok = False
        if not ok:
            raise ValueError("document_id must be a lowercase canonical UUID")
        return value

    @field_validator("original_path", "current_path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        try:
            normalized = normalize_relative(value)
        except PathSecurityError as exc:
            raise ValueError(exc.message)
        if not normalized or normalized != value:
            raise ValueError("path must be a normalized relative path")
        return value

    @field_validator("category")
    @classmethod
    def _check_category(cls, value: str) -> str:
        if not _CATEGORY.match(value):
            raise ValueError("category must be a lowercase slug")
        return value

    @field_validator("content_hash")
    @classmethod
    def _check_hash(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("content_hash must be a lowercase sha256 hex digest")
        return value

    @model_validator(mode="after")
    def _check_zones(self) -> "DocumentRecord":
        if not self.current_path.startswith("data/"):
            raise ValueError("current_path must be inside data/")
        if not self.original_path.startswith(("input/", "data/")):
            raise ValueError("original_path must be inside input/ or data/")
        return self


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    documents: list[DocumentRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_unique(self) -> "Catalog":
        ids = [d.document_id for d in self.documents]
        paths = [d.current_path for d in self.documents]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate document_id")
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate current_path")
        return self


@dataclass(frozen=True)
class UpsertOutcome:
    action: str  # created | updated | unchanged
    record: dict
    same_content_as: list[str]


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    where = ".".join(str(p) for p in err.get("loc", ())) or "catalog"
    return f"{where}: {err.get('msg', 'invalid value')}"


def _catalog_path(workspace: Path | str) -> Path:
    return Path(workspace) / CATALOG_NAME


class _FileLock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> "_FileLock":
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except (FileExistsError, PermissionError):
                try:
                    age = time.time() - self.path.stat().st_mtime
                except OSError:
                    age = 0.0
                if age > LOCK_STALE:
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    raise CatalogError("catalog_locked", "catalog is locked by another process")
                time.sleep(0.02)

    def __exit__(self, *exc_info) -> None:
        for _ in range(50):
            try:
                self.path.unlink()
                return
            except FileNotFoundError:
                return
            except PermissionError:
                time.sleep(0.02)


def _lock(workspace: Path | str) -> _FileLock:
    return _FileLock(Path(workspace) / f"{CATALOG_NAME}.lock")


def load_catalog(workspace: Path | str) -> Catalog:
    path = _catalog_path(workspace)
    if not path.exists():
        return Catalog()
    try:
        return Catalog.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise CatalogError("catalog_corrupt", f"catalog.json is invalid: {_first_error(exc)}")
    except (ValueError, UnicodeDecodeError):
        raise CatalogError("catalog_corrupt", "catalog.json is not valid JSON")


def save_catalog(workspace: Path | str, catalog: Catalog) -> None:
    try:
        checked = Catalog.model_validate(catalog.model_dump())
    except ValidationError as exc:
        raise CatalogError("catalog_invalid", _first_error(exc))
    checked.documents.sort(key=lambda d: (d.current_path, d.document_id))
    text = json.dumps(checked.model_dump(exclude_none=True), ensure_ascii=False, indent=2) + "\n"
    path = _catalog_path(workspace)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(text.encode("utf-8"))
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        if tmp.exists():
            tmp.unlink()


def normalize_category(raw: object) -> str:
    if not isinstance(raw, str):
        raise CatalogError("invalid_argument", "category must be a string")
    slug = re.sub(r"\s+", "_", raw.strip().lower())
    if not _CATEGORY.match(slug):
        raise CatalogError(
            "invalid_argument", "category must be a short lowercase slug such as 'machine_learning' (a-z, 0-9, _ and -)"
        )
    return slug


def derive_title(path: Path) -> str:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                return (stripped.lstrip("#").strip() or path.stem)[:120]
    return path.stem


def find_documents(
    catalog: Catalog, *, path: str | None = None, document_id: str | None = None, content_hash: str | None = None
) -> list[DocumentRecord]:
    return [
        d
        for d in catalog.documents
        if (path is None or d.current_path == path)
        and (document_id is None or d.document_id == document_id)
        and (content_hash is None or d.content_hash == content_hash)
    ]


def upsert_document(
    workspace: Path | str,
    *,
    path: object,
    category: object,
    title: object = None,
    moved_from: object = None,
    note: object = None,
    id_factory: Callable[[], str] | None = None,
) -> UpsertOutcome:
    """Create or update the record of a file that already lives inside data/."""
    root = Path(workspace)
    sp = resolve_safe(root, path, must_exist=True)
    if not sp.rel.startswith("data/"):
        raise CatalogError("path_not_in_data", f"only files inside data/ can be cataloged: {sp.rel!r}")
    if sp.absolute.is_dir():
        raise CatalogError("is_a_directory", f"only files can be cataloged: {sp.rel!r}")
    slug = normalize_category(category)

    src_rel = None
    if moved_from is not None:
        try:
            src_rel = normalize_relative(moved_from)
        except PathSecurityError as exc:
            raise CatalogError(exc.code, exc.message)
        if not src_rel.startswith(("input/", "data/")):
            raise CatalogError("invalid_argument", "moved_from must be a path inside input/ or data/")

    clean_title = None
    if title is not None:
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
            raise CatalogError("invalid_argument", "title must be a string of 1-200 characters")
        clean_title = title.strip()

    clean_note = None
    if note is not None:
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 200:
            raise CatalogError("invalid_argument", "note must be a string of 1-200 characters")
        clean_note = note.strip()

    is_empty = sp.absolute.stat().st_size == 0
    digest = sha256_file(sp.absolute)
    with _lock(root):
        catalog = load_catalog(root)
        by_path = {d.current_path: d for d in catalog.documents}
        rec = by_path.get(sp.rel) or (by_path.get(src_rel) if src_rel else None)

        if rec is None:
            new_id = (id_factory or (lambda: str(uuid.uuid4())))()
            rec = DocumentRecord(
                document_id=new_id,
                original_path=src_rel or sp.rel,
                current_path=sp.rel,
                title=clean_title or derive_title(sp.absolute),
                category=slug,
                content_hash=digest,
                note=clean_note or (EMPTY_NOTE if is_empty else None),
            )
            catalog.documents.append(rec)
            action = "created"
        else:
            before = rec.model_dump()
            changed = rec.current_path != sp.rel or rec.content_hash != digest
            if changed and rec.indexing_status == "indexed":
                rec.indexing_status = "pending_sync"
            rec.current_path = sp.rel
            rec.category = slug
            rec.content_hash = digest
            if clean_title:
                rec.title = clean_title
            if clean_note:
                rec.note = clean_note
            elif is_empty and rec.note is None:
                rec.note = EMPTY_NOTE
            elif not is_empty and rec.note == EMPTY_NOTE:
                rec.note = None
            action = "updated" if rec.model_dump() != before else "unchanged"

        same = sorted(d.current_path for d in catalog.documents if d.content_hash == digest and d is not rec)
        if action != "unchanged":
            save_catalog(root, catalog)
    return UpsertOutcome(action=action, record=rec.model_dump(), same_content_as=same)


def set_indexing_status(workspace: Path | str, document_id: str, status: str) -> dict:
    if status not in ("not_indexed", "pending_sync", "indexed", "failed"):
        raise CatalogError("invalid_argument", "status must be not_indexed, pending_sync, indexed or failed")
    with _lock(workspace):
        catalog = load_catalog(workspace)
        matches = find_documents(catalog, document_id=document_id)
        if not matches:
            raise CatalogError("not_found", f"no document with id {document_id!r}")
        rec = matches[0]
        if rec.indexing_status != status:
            rec.indexing_status = status
            save_catalog(workspace, catalog)
        return rec.model_dump()


def validate_catalog(workspace: Path | str, ignore_prefixes: tuple[str, ...] = ()) -> list[dict]:
    """Compare the catalog with the disk; returns a list of issues (empty means consistent)."""
    root = Path(workspace).resolve()
    try:
        catalog = load_catalog(root)
    except CatalogError as exc:
        return [{"severity": "error", "code": exc.code, "path": CATALOG_NAME, "message": exc.message}]

    issues: list[dict] = []
    known: set[str] = set()
    for doc in catalog.documents:
        known.add(doc.current_path)
        file = root.joinpath(*doc.current_path.split("/"))
        if not file.is_file():
            issues.append({"severity": "error", "code": "missing_file", "path": doc.current_path,
                           "message": "catalog record points to a file that does not exist"})
        elif sha256_file(file) != doc.content_hash:
            issues.append({"severity": "error", "code": "hash_mismatch", "path": doc.current_path,
                           "message": "file content differs from the recorded content_hash"})
        parts = doc.current_path.split("/")
        if len(parts) >= 3 and parts[1] != doc.category:
            issues.append({"severity": "warning", "code": "category_folder_mismatch", "path": doc.current_path,
                           "message": f"category {doc.category!r} differs from folder {parts[1]!r}"})

    data_dir = root / "data"
    if data_dir.is_dir():
        for file in sorted(data_dir.rglob("*")):
            if file.is_symlink() or not file.is_file() or file.name.startswith("."):
                continue
            rel = file.relative_to(root).as_posix()
            if rel not in known and not rel.startswith(ignore_prefixes):
                issues.append({"severity": "error", "code": "orphan_file", "path": rel,
                               "message": "file in data/ has no catalog record"})
    return issues
