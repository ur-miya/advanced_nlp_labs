from __future__ import annotations

import argparse
import json
import re
import shutil
import time
from dataclasses import replace

from langchain_core.tools import StructuredTool

from lab1.agent import build_agent
from lab2.scripts.make_fixtures import EVIDENCE_DIR
from lab2.scripts.run_web_research import TASK_FILE
from shared.config import ROOT, get_settings
from shared.harness import research
from shared.tools.catalog_tool import build_all_tools
from shared.tools.web_research import PageCache, fetch_page
from shared.tools.web_research import web_search as run_search

URL_RE = re.compile(r"https?://[^\s)>\]\"']+")


def _tokens(message) -> tuple[int, int]:
    meta = getattr(message, "usage_metadata", None) or {}
    if meta:
        return int(meta.get("input_tokens", 0)), int(meta.get("output_tokens", 0))
    usage = (getattr(message, "response_metadata", None) or {}).get("token_usage") or {}
    return int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--recursion-limit", type=int, default=80)
    parser.add_argument("--tag", default="baseline_scenario_b")
    args = parser.parse_args(argv)

    settings = replace(get_settings(), llm_max_tokens=args.max_tokens, llm_enable_thinking=False)
    base = ROOT / "lab2" / "state" / args.tag
    shutil.rmtree(base, ignore_errors=True)
    workspace = base / "workspace"
    (workspace / "out").mkdir(parents=True)
    cache = PageCache(base / "page_cache")

    def web_search(query: str, max_results: int = 6) -> str:
        """Search the web; returns URLs, titles and snippets."""
        return run_search(query, max(1, min(max_results, 8)), searxng_url=settings.searxng_url, client=None).to_json()

    def web_fetch(url: str) -> str:
        """Fetch a web page and return its text."""
        return fetch_page(url, cache=cache, transport=None).to_json()

    tools = [*build_all_tools(workspace), StructuredTool.from_function(web_search), StructuredTool.from_function(web_fetch)]
    agent = build_agent(settings, workspace, tools=tools)
    config = {"recursion_limit": args.recursion_limit, "configurable": {"thread_id": args.tag}}
    started, error = time.monotonic(), None
    try:
        agent.invoke({"messages": [("user", TASK_FILE.read_text(encoding="utf-8"))]}, config)
    except Exception as exc:  # noqa: BLE001 - a failure of the baseline is a result
        error = f"{type(exc).__name__}: {str(exc)[:300]}"
    seconds = time.monotonic() - started

    messages = agent.get_state(config).values.get("messages", [])
    ai = [m for m in messages if m.type == "ai"]
    tool_messages = [m for m in messages if m.type == "tool"]
    per_call = [_tokens(m) for m in ai]
    read_ok = set()
    for m in tool_messages:
        if getattr(m, "name", "") == "web_fetch":
            try:
                body = json.loads(str(m.content))
            except ValueError:
                continue
            if body.get("ok") and isinstance(body.get("data"), dict) and body["data"].get("url"):
                read_ok.add(research.normalize_url(body["data"]["url"]))
    review = workspace / "out" / "review.md"
    text = review.read_text(encoding="utf-8") if review.exists() else ""
    cited = {research.normalize_url(u.rstrip(".,;:")) for u in URL_RE.findall(text)}
    words = len(text.split())
    searches = sum(1 for m in tool_messages if getattr(m, "name", "") == "web_search")
    fetches = sum(1 for m in tool_messages if getattr(m, "name", "") == "web_fetch")
    peak = max((i for i, _ in per_call), default=0)
    rows = [
        ("outcome", "finished" if error is None else f"stopped: {error}"),
        ("model calls", len(ai)),
        ("tool calls", len(tool_messages)),
        ("web searches / web_fetch calls", f"{searches} / {fetches}"),
        ("pages read successfully", len(read_ok)),
        ("peak input tokens of one model call", peak if peak else "not reported by the server"),
        ("input tokens, sum over calls", sum(i for i, _ in per_call)),
        ("output tokens, sum over calls", sum(o for _, o in per_call)),
        ("wall seconds", round(seconds, 1)),
        ("largest tool result, characters", max((len(str(m.content)) for m in tool_messages), default=0)),
        ("review written", bool(text)),
        ("review words (150-400 expected)", words),
        ("both sections present", "sources read" in text.lower() and "open questions" in text.lower()),
        ("limitations compared (C8)", "limitation" in text.lower()),
        ("unverified named in Open questions (C8)", "open questions" in text.lower() and len(text.lower().split("open questions")[-1].split()) >= 8
         and any(p in text.lower().split("open questions")[-1] for p in ("unverified", "not verified", "could not be verified", "unconfirmed"))),
        ("read pages cited in the review", len(cited & read_ok)),
        ("English only", bool(text) and not re.search(r"[\u0400-\u04ff]", text)),
    ]
    lines = ["# Baseline (Lab 1 agent, no harness): scenario B", "",
             "The Lab 1 agent with the file tools plus bare `web_search` and `web_fetch` (page text cut by `web_fetch` at about 20,000 characters, no queue, no budget, no output limiter, no compaction) gets the same task text; "
             f"recursion limit {args.recursion_limit}, max output {args.max_tokens} tokens, thinking off, empty page cache. One run. Generated by `python -m lab2.scripts.run_baseline_web`.", "",
             "| Metric | Value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows]
    report = "\n".join(lines) + "\n"
    (EVIDENCE_DIR / f"{args.tag}.md").write_text(report, encoding="utf-8", newline="\n")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
