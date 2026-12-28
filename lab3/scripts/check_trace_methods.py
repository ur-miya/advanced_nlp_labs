# Check from the saved traces that all six method x level search combinations ran successfully.
from __future__ import annotations

import json
from pathlib import Path

LAB3 = Path(__file__).resolve().parents[1]
STATE = LAB3 / "state"
EVIDENCE = LAB3 / "evidence"


def main() -> int:
    calls: dict[str, tuple[str, str, str]] = {}
    ok: dict[str, bool] = {}
    for path in sorted(STATE.glob("*/trace_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            for msg in ev.get("messages") or []:
                if msg.get("role") == "ai":
                    for tc in msg.get("tool_calls") or []:
                        if tc.get("name") == "search":
                            a = tc.get("args") or {}
                            calls[tc["id"]] = (str(a.get("level", "")).upper(), str(a.get("method", "")).lower(), path.name)
                elif msg.get("role") == "tool" and msg.get("name") == "search":
                    ok[msg.get("tool_call_id")] = bool(msg.get("ok"))
    found: dict[tuple[str, str], list[str]] = {}
    for cid, (lvl, meth, src) in calls.items():
        if ok.get(cid):
            found.setdefault((lvl, meth), []).append(src)
    want = [(l, m) for l in ("L1", "L2") for m in ("fulltext", "grep", "vector")]
    rows = [f"- {'PASS' if (l, m) in found else 'FAIL'}: {l}/{m} ({len(found.get((l, m), []))} successful calls)" for l, m in want]
    missing = [w for w in want if w not in found]
    rep = ["# Search combinations in traces", "", f"- search calls seen: {len(calls)}"] + rows + ["", f"- missing: {len(missing)} of 6"]
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    out = EVIDENCE / "search_combinations.md"
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text("\n".join(rep) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)
    print("\n".join(rep))
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
