# Compact summary of a JSONL trace.
# Usage: python -m lab1.scripts.trace_summary [trace.jsonl]   (default: the newest file in lab1/traces)

from __future__ import annotations

import json
import sys
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parents[1]


def _clip(value: object, limit: int) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        path = Path(argv[0])
    else:
        files = sorted((LAB_DIR / "traces").glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        if not files:
            print("no traces found")
            return 1
        path = files[-1]
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"trace: {path.name}")

    runs: dict[str, list[dict]] = {}
    for event in events:
        if event.get("run_id"):
            runs.setdefault(event["run_id"], []).append(event)

    for run_id, evs in runs.items():
        user = next((e["text"] for e in evs if e["type"] == "user_message"), "")
        print(f"\n== run {run_id}: {_clip(user, 110)}")
        results = {e["tool_call_id"]: e for e in evs if e["type"] == "tool_result"}
        round_no = 0
        for event in evs:
            if event["type"] != "graph_node" or event["node"] != "model":
                continue
            msg = event["messages"][0] if event["messages"] else {}
            calls = msg.get("tool_calls", [])
            round_no += 1
            if not calls:
                print(f"  model #{round_no}: final answer ({len(msg.get('text', ''))} chars)")
                continue
            print(f"  model #{round_no}: {len(calls)} tool call(s)")
            for call in calls:
                args = ", ".join(f"{k}={_clip(v, 40)}" for k, v in call["args"].items())
                res = results.get(call["id"])
                outcome = "no result" if res is None else ("ok" if res.get("ok") else f"ERROR {res.get('error_code')}")
                print(f"    {call['name']}({args}) -> {outcome}")
        for event in evs:
            if event["type"] in ("warning", "error", "history_repaired"):
                detail = event.get("message") or event.get("code") or event.get("tool_call_ids")
                print(f"  ! {event['type']}: {_clip(detail, 120)}")
        end = next((e for e in evs if e["type"] == "turn_end"), None)
        if end:
            print(f"  => {end['status']}: {end['tool_calls']} tool calls, "
                  f"{end['tokens']['total_tokens']} tokens, {end['duration_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
