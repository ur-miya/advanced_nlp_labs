from __future__ import annotations

import ast
import json
import re

from shared.config import ROOT

EV = ROOT / "lab2" / "evidence"


def md_rows(path) -> dict[str, str]:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.strip().strip("|").split("|")]
        if len(parts) == 2 and parts[0] not in ("Metric", "---", "Control fact"):
            rows[parts[0]] = parts[1]
    return rows


def peak_of(trace_name: str) -> int:
    path = EV / "traces" / f"{trace_name}.jsonl"
    peak = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["type"] == "graph_node":
            for m in record["messages"]:
                if m.get("role") == "ai":
                    peak = max(peak, (m.get("usage") or {}).get("input_tokens", 0))
    return peak


def harness(report_name: str, trace_name: str) -> dict:
    text = (EV / report_name).read_text(encoding="utf-8")
    usage = ast.literal_eval(re.search(r"Usage: (\{.*?\})", text).group(1))
    compactions = re.search(r"Compactions: (\d+)", text) or re.search(r"\|\s*(\d+) compactions\s*\|", text)
    def detail(label):
        found = re.search(rf"\| {label}[^|]*\| \w+ \| (\d+)", text)
        return int(found.group(1)) if found else None
    return {
        "usage": usage, "peak": peak_of(trace_name), "compactions": int(compactions.group(1)) if compactions else None,
        "pass": text.count("| PASS |"), "fail": text.count("| FAIL |"),
        "status": re.search(r"Task status: (\w+)", text).group(1),
        "facts": len(re.findall(r"\| fact: [^|]*\| PASS", text)),
        "evidence": detail("evidence saved in the task state"),
        "citations": detail("C2 page cited"), "read": detail("C3 at least 5 pages read"), "cited_read": detail("C4 at least 5 read pages cited"),
    }


def table(header, rows):
    return ["| Metric | " + " | ".join(header) + " |", "|---|" + "---|" * len(header)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]


def main() -> int:
    a = harness("scenario_a_report.md", "scenario_a")
    b = harness("scenario_b_report.md", "scenario_b")
    runs = [md_rows(EV / f"baseline_scenario_a_run{i}.md") for i in (1, 2, 3)]
    web = md_rows(EV / "baseline_scenario_b.md")
    ua, ub = a["usage"], b["usage"]
    lines = ["### Scenario A: large document", ""]
    lines += table(["Harness", "Baseline run 1", "Baseline run 2", "Baseline run 3"], [
        ("Outcome", a["status"]) + tuple(r["outcome"] for r in runs),
        ("Model calls", ua["model_calls"]) + tuple(r["model calls"] for r in runs),
        ("Tool calls", ua["tool_calls"]) + tuple(r["tool calls"] for r in runs),
        ("Peak input tokens of one model call", a["peak"]) + tuple(r["peak input tokens of one model call"] for r in runs),
        ("Input tokens, sum", ua["input_tokens"]) + tuple(r["input tokens, sum over calls"] for r in runs),
        ("Output tokens, sum", ua["output_tokens"]) + tuple(r["output tokens, sum over calls"] for r in runs),
        ("Wall seconds", round(ua["wall_seconds"], 1)) + tuple(r["wall seconds"] for r in runs),
        ("Control facts found", f"{a['facts']} of 6") + tuple(r["control facts found"] for r in runs),
        ("Page citations", a["citations"]) + tuple(r["page citations in the answer"] for r in runs),
        ("Largest tool result, characters", "limited by the harness") + tuple(r["largest tool result, characters"] for r in runs),
        ("Compactions", a["compactions"], 0, 0, 0),
        ("Evidence items saved", a["evidence"], "no such tool", "no such tool", "no such tool"),
    ])
    lines += ["", "### Scenario B: web research", ""]
    lines += table(["Harness", "Baseline"], [
        ("Outcome", b["status"], web["outcome"]),
        ("Model calls", ub["model_calls"], web["model calls"]),
        ("Tool calls", ub["tool_calls"], web["tool calls"]),
        ("Web searches", ub["web_searches"], web["web searches / web_fetch calls"].split(" / ")[0]),
        ("Pages read", b["read"], web["pages read successfully"]),
        ("Read pages cited in the review", b["cited_read"], web["read pages cited in the review"]),
        ("Peak input tokens of one model call", b["peak"], web["peak input tokens of one model call"]),
        ("Input tokens, sum", ub["input_tokens"], web["input tokens, sum over calls"]),
        ("Output tokens, sum", ub["output_tokens"], web["output tokens, sum over calls"]),
        ("Wall seconds", round(ub["wall_seconds"], 1), web["wall seconds"]),
        ("Compactions", b["compactions"], 0),
        ("Evidence items saved", b["evidence"], "no such tool"),
        ("Checks passed", f"{b['pass']} of {b['pass'] + b['fail']}", "not applicable"),
    ])
    text = "\n".join(lines) + "\n"
    (EV / "baseline_comparison.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
