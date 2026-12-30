from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from lab3.ingest_runner import WORKSPACE
from shared.config import ROOT

ALLOWED_SUFFIXES = {".md", ".txt"}
INPUT_DIR = Path(os.getenv("LAB4_INPUT_DIR", str(WORKSPACE / "input")))
STAGING_DIR = Path(os.getenv("LAB4_STAGING_DIR", str(ROOT / "lab4" / "state" / "staging")))
SCAN_INTERVAL = float(os.getenv("LAB4_SCAN_INTERVAL", "2"))
STABLE_SECONDS = float(os.getenv("LAB4_STABLE_SECONDS", "3"))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_candidate(p: Path) -> bool:
    try:
        return (p.is_file() and not p.name.startswith((".", "~")) and p.suffix.lower() in ALLOWED_SUFFIXES
                and p.stat().st_size > 0)
    except OSError:
        return False


def _can_read(p: Path) -> bool:
    try:
        with open(p, "rb") as fh:
            fh.read(1)
        return True
    except OSError:
        return False


class StabilityTracker:
    """A file is stable when size and mtime stay unchanged for stable_seconds and it can be opened."""

    def __init__(self, stable_seconds: float) -> None:
        self.stable_seconds = stable_seconds
        self.seen: dict[Path, tuple[tuple[int, int], float]] = {}

    def update(self, files: list[Path], now: float) -> list[Path]:
        current, stable = {}, []
        for p in files:
            try:
                st = p.stat()
            except OSError:
                continue
            sig = (st.st_size, st.st_mtime_ns)
            prev = self.seen.get(p)
            since = prev[1] if prev and prev[0] == sig else now
            current[p] = (sig, since)
            if now - since >= self.stable_seconds and _can_read(p):
                stable.append(p)
        self.seen = current
        return sorted(stable)


def pending_batches(staging_root: Path) -> list[Path]:
    if not staging_root.exists():
        return []
    return sorted(d for d in staging_root.iterdir()
                  if d.is_dir() and not d.name.startswith("_") and (d / "batch.json").exists())


def read_manifest(batch_dir: Path) -> dict:
    return json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))


def _pending_hashes(staging_root: Path) -> dict[str, tuple[Path, str]]:
    out: dict[str, tuple[Path, str]] = {}
    for d in pending_batches(staging_root):
        for f in read_manifest(d)["files"]:
            out[f["sha256"]] = (d, f["name"])
    return out


def claim_batch(files: list[Path], staging_root: Path) -> tuple[str, Path]:
    by_hash: dict[str, Path] = {}
    for p in sorted(files):
        by_hash.setdefault(sha256_of(p), p)
    batch_id = "ing-" + hashlib.sha256("\n".join(sorted(by_hash)).encode()).hexdigest()[:16]
    batch_dir = staging_root / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"batch_id": batch_id,
                "files": [{"name": p.name, "sha256": h} for h, p in sorted(by_hash.items())]}
    tmp = batch_dir / "batch.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")
    tmp.replace(batch_dir / "batch.json")
    for p in sorted(files):
        if p not in by_hash.values():
            p.unlink()  # same content as another file of this batch: nothing is lost
            continue
        target = batch_dir / p.name
        if target.exists():
            p.unlink()
        else:
            shutil.move(str(p), str(target))
    return batch_id, batch_dir


def scan_once(tracker: StabilityTracker, input_dir: Path, staging_root: Path, now: float) -> list[tuple[str, Path]]:
    if not input_dir.exists():
        return []
    stable = tracker.update([p for p in input_dir.iterdir() if is_candidate(p)], now)
    pending = _pending_hashes(staging_root)
    fresh: list[Path] = []
    for p in stable:
        h = sha256_of(p)
        if h in pending:
            bdir, name = pending[h]
            if not (bdir / name).exists():  # recovery after a crash in the middle of a claim
                shutil.move(str(p), str(bdir / name))
            continue  # otherwise it is the copy made for the running batch
        fresh.append(p)
    return [claim_batch(fresh, staging_root)] if fresh else []


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m lab4.detector")
    ap.add_argument("--input-dir", type=Path, default=INPUT_DIR)
    ap.add_argument("--staging-dir", type=Path, default=STAGING_DIR)
    ap.add_argument("--once", action="store_true", help="scan until nothing is left waiting for stability, then exit")
    a = ap.parse_args()
    tracker = StabilityTracker(STABLE_SECONDS)
    print(f"watching {a.input_dir} -> {a.staging_dir} (interval {SCAN_INTERVAL}s, stable {STABLE_SECONDS}s)", flush=True)
    while True:
        for batch_id, bdir in scan_once(tracker, a.input_dir, a.staging_dir, time.monotonic()):
            print(f"claimed {batch_id}: {[f['name'] for f in read_manifest(bdir)['files']]}", flush=True)
        if a.once and not tracker.seen:
            return 0
        time.sleep(SCAN_INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())