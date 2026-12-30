from __future__ import annotations

import argparse
import subprocess
import time

from shared.config import ROOT

TRACE = ROOT / "lab3" / "state" / "lab4_ingest" / "trace.jsonl"


def lines() -> int:
    return sum(1 for _ in open(TRACE, "rb")) if TRACE.exists() else 0


def worker_pids() -> list[int]:
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and "
          "$_.CommandLine -like '*lab4.worker*' } | Select-Object -ExpandProperty ProcessId")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return [int(x) for x in out.split() if x.isdigit()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--after-records", type=int, default=12)
    a = ap.parse_args()
    base = lines()
    print(f"waiting until the trace grows by {a.after_records} records (now {base})", flush=True)
    while lines() < base + a.after_records:
        time.sleep(0.5)
    pids = worker_pids()
    print(f"trace at {lines()} records; killing worker processes {pids}", flush=True)
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    return 0 if pids else 1


if __name__ == "__main__":
    raise SystemExit(main())