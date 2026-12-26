from __future__ import annotations

import math

from lab2.prompts import SYSTEM_PROMPT
from lab2.scripts.make_fixtures import DEFAULT_WORKSPACE, EVIDENCE_DIR, TASK_FILE
from lab2.tools import build_lab2_tools
from shared.config import ROOT
from shared.harness.artifacts import ArtifactStore
from shared.harness.budget import DEFAULT_CALIBRATION, TokenCounter

RESERVE = 1024
MARGIN = 256
TOOLS_FACTOR = 1.5
REQUEST_OVERHEAD = 52


def main() -> int:
    counter = TokenCounter()
    tools = build_lab2_tools(DEFAULT_WORKSPACE, ArtifactStore(ROOT / "lab2" / "state" / "overhead_probe"))
    system_tokens = counter.text(SYSTEM_PROMPT)
    task_tokens = counter.text(TASK_FILE.read_text(encoding="utf-8"))
    per_tool = {t.name: counter.tools([t]) for t in tools}
    tools_tokens = sum(per_tool.values())
    lines = [
        "# Fixed prompt overhead of the harness agent", "",
        f"Counter: {'tiktoken' if counter.exact_tokenizer else 'characters / 4'}; server factors from "
        f"`token_calibration.md` (text x{DEFAULT_CALIBRATION}, tool schemas x{TOOLS_FACTOR}, "
        f"request overhead {REQUEST_OVERHEAD}).", "",
        f"System prompt: {system_tokens} tokens. Pinned task: {task_tokens} tokens. "
        f"Tools: {tools_tokens} tokens (" + ", ".join(f"{n} {t}" for n, t in per_tool.items()) + ").", "",
        f"Answer reserve {RESERVE}, safety margin {MARGIN}.", "",
        "| Working limit | Prompt limit | Summary cap | Fixed part | Fixed share | Room before compaction |",
        "|---|---|---|---|---|---|",
    ]
    chosen = None
    for working in (4096, 6144, 8192):
        limit = working - RESERVE - MARGIN
        cap = max(300, int(limit * 0.15))
        fixed = math.ceil((system_tokens + task_tokens + cap) * DEFAULT_CALIBRATION
                          + tools_tokens * TOOLS_FACTOR + REQUEST_OVERHEAD)
        room = int(limit * 0.8) - fixed
        share = fixed / limit
        lines.append(f"| {working} | {limit} | {cap} | {fixed} | {share:.0%} | {room} |")
        if chosen is None and share <= 0.45 and room >= 1800:
            chosen = working
    lines += ["", f"Smallest working limit with a fixed share of at most 45% and room for two page reads "
                  f"(1800 tokens): {chosen if chosen else 'none of the listed'}.", ""]
    (EVIDENCE_DIR / "agent_overhead.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
