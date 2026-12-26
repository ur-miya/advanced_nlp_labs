"""Copy the test data and the final results of a demonstration run into lab1/results/ (tracked by git).

Usage: python -m lab1.scripts.snapshot_results [workspace_dir]
Creates:
  lab1/results/testdata/input/           the unsorted fixture files
  lab1/results/testdata/session_files/   the two files added during the session
  lab1/results/testdata/manifest.json    expected content: path, topic, kind, sha256
  lab1/results/final/data/               the organized collection after the run
  lab1/results/final/catalog.json        the document catalog after the run
  lab1/results/final/data_tree.txt       the list of files in data/
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from lab1.scripts.make_fixtures import build

LAB_DIR = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None, *, out_dir: Path | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    workspace = Path(argv[0]).resolve() if argv else LAB_DIR / "workspace"
    out = Path(out_dir) if out_dir else LAB_DIR / "results"
    if out.exists():
        shutil.rmtree(out)

    with tempfile.TemporaryDirectory() as tmp:
        manifest = build(Path(tmp) / "ws", Path(tmp) / "session")
        shutil.copytree(Path(tmp) / "ws" / "input", out / "testdata" / "input")
        shutil.copytree(Path(tmp) / "session", out / "testdata" / "session_files")
    (out / "testdata" / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")

    final = out / "final"
    shutil.copytree(workspace / "data", final / "data")
    shutil.copy2(workspace / "catalog.json", final / "catalog.json")
    tree = sorted(p.relative_to(workspace).as_posix() for p in (workspace / "data").rglob("*") if p.is_file())
    (final / "data_tree.txt").write_text("\n".join(tree) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {out}: {len(tree)} files in data/, catalog.json, test data and manifest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
