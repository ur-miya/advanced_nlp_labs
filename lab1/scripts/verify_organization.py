# Check the result of an organization scenario against the fixture manifest.
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from collections import Counter
from pathlib import Path

from lab1.scripts.make_fixtures import build
from shared.catalog import CatalogError, load_catalog, validate_catalog
from shared.tools.common import sha256_file

LAB_DIR = Path(__file__).resolve().parents[1]
EMPTY_HASH = hashlib.sha256(b"").hexdigest()
SERVICE_FOLDERS = {"unsorted", "_reports"}


def _parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m lab1.scripts.verify_organization")
    ap.add_argument("workspace", nargs="?", default=str(LAB_DIR / "workspace"))
    ap.add_argument("--include-session", action="store_true", help="also expect the files added during the session")
    ap.add_argument("--expect-folder", action="append", default=[], metavar="FILE=FOLDER",
                    help="the file must be stored exactly once under FOLDER, for example x.md=data/baking/")
    ap.add_argument("--evidence", default="organization_check.md", help="report name inside lab1/evidence/")
    return ap.parse_args(argv)


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink() and not p.name.startswith("."))


def main(argv: list[str] | None = None, *, write_evidence: bool = True) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    workspace = Path(args.workspace).resolve()

    with tempfile.TemporaryDirectory() as tmp:
        manifest = build(Path(tmp) / "ws", Path(tmp) / "session")
    entries = [e for e in manifest["files"] if e["scope"] == "input" or args.include_session]

    def input_path(e: dict) -> str:
        return f"input/{e['path']}" if e["scope"] == "input" else f"input/{Path(e['path']).name}"

    exp_hashes = Counter(e["sha256"] for e in entries)
    exp_paths = sorted(input_path(e) for e in entries)
    names_by_hash: dict[str, list[str]] = {}
    for e in entries:
        names_by_hash.setdefault(e["sha256"], []).append(Path(e["path"]).name)

    actual: dict[str, str] = {}
    for base in ("input", "data"):
        root = workspace / base
        if root.is_dir():
            for p in _files(root):
                actual[p.relative_to(workspace).as_posix()] = sha256_file(p)
    act_hashes = Counter(actual.values())

    checks: list[tuple[str, str, str]] = []

    def check(name: str, ok: bool, detail: str = "", warn: bool = False) -> None:
        checks.append((name, "PASS" if ok else ("WARN" if warn else "FAIL"), detail))

    missing = exp_hashes - act_hashes
    lost = sorted(n for h in missing for n in names_by_hash[h])
    check("no file lost or changed", not missing,
          f"missing: {', '.join(lost)}" if lost else f"{sum(exp_hashes.values())} files accounted for")

    over = sorted(n for h in exp_hashes if act_hashes[h] > exp_hashes[h] for n in names_by_hash[h])
    check("no unintended copies", not over, f"extra copies of: {', '.join(over)}" if over else "every file stored once")

    remaining = sorted(rel for rel in actual if rel.startswith("input/"))
    check("input fully processed", not remaining, ", ".join(remaining) or "input/ has no files", warn=True)

    folder_docs: Counter = Counter()
    for rel, digest in actual.items():
        parts = rel.split("/")
        if parts[0] == "data" and len(parts) >= 3 and parts[1] not in SERVICE_FOLDERS and digest != EMPTY_HASH:
            folder_docs[parts[1]] += 1
    check("at least 3 topic folders", len(folder_docs) >= 3,
          ", ".join(f"{k}: {v}" for k, v in sorted(folder_docs.items())) or "none")

    for spec in args.expect_folder:
        name, _, folder = spec.partition("=")
        hashes = {e["sha256"] for e in entries if Path(e["path"]).name == name}
        places = sorted(rel for rel, h in actual.items() if h in hashes)
        ok = len(hashes) == 1 and len(places) == 1 and places[0].startswith(folder)
        check(f"{name} stored under {folder}", ok, ", ".join(places) or "not found")

    docs = []
    try:
        docs = load_catalog(workspace).documents
    except CatalogError as exc:
        check("catalog loads", False, f"{exc.code}: {exc.message}")

    if docs or (workspace / "catalog.json").exists():
        issues = validate_catalog(workspace)
        real = [i for i in issues
                if i["severity"] == "error"
                and not (i["code"] == "orphan_file" and actual.get(i["path"]) not in exp_hashes)]
        warnings = [i for i in issues if i["severity"] == "warning"]
        check("catalog consistent with disk", not real,
              "; ".join(f"{i['code']} {i['path']}" for i in real) or f"{len(docs)} records, {len(warnings)} warnings")

        cat_hashes = Counter(d.content_hash for d in docs)
        uncovered = sorted(n for h in (exp_hashes - cat_hashes) for n in names_by_hash[h])
        check("catalog covers every file", not uncovered, ", ".join(uncovered) or "all hashes present")

        origins = sorted(d.original_path for d in docs)
        check("original paths preserved", origins == exp_paths,
              "match" if origins == exp_paths else
              f"missing: {sorted(set(exp_paths) - set(origins))}; unexpected: {sorted(set(origins) - set(exp_paths))}")

        empties = [d for d in docs if d.content_hash == EMPTY_HASH]
        check("empty file cataloged with a note", bool(empties) and all(d.note for d in empties),
              empties[0].note if empties and empties[0].note else "no record or no note")

    extras = sorted(rel for rel, h in actual.items() if h not in exp_hashes)
    lines = ["# Organization check", "", f"Workspace: `{workspace.name}`. Generated by "
             "`python -m lab1.scripts.verify_organization`.", "",
             "| Check | Result | Details |", "|---|---|---|"]
    lines += [f"| {name} | {status} | {detail} |" for name, status, detail in checks]
    lines += ["", "## Resulting data structure", ""]
    by_folder: dict[str, list] = {}
    for d in sorted(docs, key=lambda d: d.current_path):
        by_folder.setdefault(d.current_path.rsplit("/", 1)[0], []).append(d)
    for folder, items in by_folder.items():
        lines.append(f"- `{folder}/`")
        lines += [f"  - `{d.current_path.rsplit('/', 1)[1]}` - {d.title} [{d.indexing_status}]" for d in items]
    if extras:
        lines += ["", "Extra files written by the agent: " + ", ".join(f"`{e}`" for e in extras)]
    report = "\n".join(lines) + "\n"
    print(report)
    if write_evidence:
        out = LAB_DIR / "evidence" / args.evidence
        out.write_text(report, encoding="utf-8", newline="\n")
        print(f"written: {out.relative_to(LAB_DIR.parent).as_posix()}")
    return 1 if any(status == "FAIL" for _, status, _ in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
