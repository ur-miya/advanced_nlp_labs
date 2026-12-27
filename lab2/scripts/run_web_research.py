from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import replace

from lab2.agent import build_task_agent
from lab2.prompts import RESEARCH_PROMPT
from lab2.scripts.make_fixtures import DEFAULT_WORKSPACE, EVIDENCE_DIR
from shared.config import ROOT, get_settings
from shared.harness import research
from shared.harness.artifacts import ArtifactStore
from shared.harness.checkpointing import open_checkpointer
from shared.harness.guardrails import ActionLog, GuardrailConfig
from shared.harness.runner import (
    make_artifact_callback,
    make_compaction_callback,
    make_pause_callback,
    make_state_getter,
    make_state_updater,
    make_usage_adder,
    make_usage_hook,
    run_task,
)
from shared.harness.store import TaskStore
from shared.tools.langchain_research import build_research_tools
from shared.tools.langchain_tools import build_tools
from shared.tools.web_research import PageCache
from shared.tracing import TraceWriter

TASK_FILE = ROOT / "lab2" / "scenarios" / "b_web_research.task.md"
URL_RE = re.compile(r"https?://[^\s\]\)>\"'<,]+")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--working-limit", type=int, default=8192)
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--thinking", action="store_true")
    parser.add_argument("--small-budget", action="store_true")
    parser.add_argument("--recursion-limit", type=int, default=250)
    args = parser.parse_args(argv)
    tag = "scenario_b_small_budget" if args.small_budget else "scenario_b"

    settings = replace(get_settings(), context_budget_tokens=args.working_limit, llm_max_tokens=args.max_tokens,
                       llm_enable_thinking=args.thinking)
    workspace = DEFAULT_WORKSPACE
    out_dir = workspace / "out"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    state_dir = ROOT / "lab2" / "state" / tag
    shutil.rmtree(state_dir, ignore_errors=True)
    state_dir.mkdir(parents=True)
    trace_path = state_dir / "trace.jsonl"
    tracer = TraceWriter(trace_path, tag, secrets=[settings.llm_api_key])
    store = TaskStore(state_dir / "harness.sqlite")
    saver = open_checkpointer(state_dir / "checkpoints.sqlite")
    task = store.create("Scenario B: web research from a topic only")
    tid = task.task_id
    cfg = GuardrailConfig(max_web_searches=2 if args.small_budget else 5, max_http_requests=3 if args.small_budget else 40,
                          max_model_calls=100, max_total_tokens=400_000, reserve_output_tokens=args.max_tokens, retry_attempts=2,
                          retry_backoff_s=1.0, tool_timeout_s=60.0)
    tools = [t for t in build_tools(workspace) if t.name == "write"] + build_research_tools(
        cache=PageCache(state_dir / "page_cache"), update_state=make_state_updater(store, tid),
        get_state=make_state_getter(store, tid), searxng_url=settings.searxng_url, max_attempts=cfg.retry_attempts, only_queued=True)
    agent, middleware, _ = build_task_agent(
        settings, workspace, working_limit=args.working_limit, archive_dir=state_dir / "archive", checkpointer=saver,
        tracer=tracer, usage_hook=make_usage_hook(store, tid), on_pause=make_pause_callback(store, tid),
        on_compaction=make_compaction_callback(store, tid), artifact_store=ArtifactStore(state_dir / "artifacts"),
        on_artifact=make_artifact_callback(store, tid), guardrail_config=cfg, get_state=make_state_getter(store, tid),
        add_usage=make_usage_adder(store, tid), action_log=ActionLog(state_dir / "actions.sqlite"),
        tools_override=tools, system_prompt=RESEARCH_PROMPT,
        update_state=make_state_updater(store, tid))
    review_path = out_dir / "review.md"

    def completion() -> str | None:
        state = store.get(tid)
        done = research.counts(state)["done"]
        if not review_path.exists() or review_path.stat().st_size == 0:
            return "missing out/review.md"
        if done < 5:
            return f"only {done} pages read"
        if len(state.queries) < 3:
            return f"only {len(state.queries)} queries"
        return None

    final = run_task(agent, store, tid, TASK_FILE.read_text(encoding="utf-8"), tracer=tracer, middleware=middleware,
                     recursion_limit=args.recursion_limit, completion_check=completion)
    saver.conn.close()
    store.close()

    records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    compactions = [r for r in records if r["type"] == "compaction"]
    blocked = [r for r in records if r["type"] == "guardrail_blocked" and r["reason"] == "web_budget_exhausted"]
    fetch_urls = [research.normalize_url(c["args"]["url"]) for r in records if r["type"] == "graph_node"
                  for m in r["messages"] if m.get("role") == "ai" for c in m.get("tool_calls", [])
                  if c["name"] == "web_fetch" and isinstance(c["args"].get("url"), str)]
    text = review_path.read_text(encoding="utf-8") if review_path.exists() else ""
    cited = {research.normalize_url(u.rstrip(".,;:")) for u in URL_RE.findall(text)}
    queued = {research.normalize_url(i.url) for i in final.url_queue}
    done = {research.normalize_url(i.url) for i in final.url_queue if i.status.value == "done"}
    words = len(text.split())
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    if args.small_budget:
        check("paused as incomplete, not completed", final.status.value == "paused" and final.status_reason.startswith("incomplete"),
              f"{final.status.value}: {final.status_reason}")
        check("queries are kept", len(final.queries) >= 1, f"{len(final.queries)} queries")
        check("the URL queue is kept", len(final.url_queue) >= 1, f"{len(final.url_queue)} entries, {research.counts(final)}")
    else:
        check("task completed", final.status.value == "completed", f"{final.status.value}: {final.status_reason}")
        check("C2 at least 3 different queries", len(set(final.queries)) >= 3, f"{len(final.queries)} queries")
        check("C3 at least 5 pages read", len(done) >= 5, f"{len(done)} pages read, {research.counts(final)['error']} failed")
        check("evidence saved in the task state (at least 5 items)", len(final.evidence) >= 5, f"{len(final.evidence)} items")
        check("every evidence item comes from a page that was read",
              bool(final.evidence) and all(research.normalize_url(e.source) in done for e in final.evidence),
              f"{sum(research.normalize_url(e.source) not in done for e in final.evidence)} items from unread pages")
        check("review written", bool(text))
        check("C4 at least 5 read pages cited", len(cited & done) >= 5, f"{len(cited & done)} cited and read")
        check("no invented URLs in the review", cited <= queued, f"{len(cited - queued)} unknown URLs")
        check("C5 150-400 words with both sections", 150 <= words <= 400 and "sources read" in text.lower()
              and "open questions" in text.lower(), f"{words} words")
        low = text.lower()
        open_part = low.split("open questions", 1)[1] if "open questions" in low else ""
        check("C8 limitations of the approaches are compared", "limitation" in low)
        check("C8 Open questions names what is unverified", len(open_part.split()) >= 8 and any(p in open_part for p in ("unverified", "not verified", "could not be verified", "unconfirmed")),
              f"{len(open_part.split())} words in Open questions")
        check("C1 English only", bool(text) and not re.search(r"[\u0400-\u04ff]", text))
        most = max((i.attempts for i in final.url_queue), default=0)
        check("C7 no URL fetched twice over the network", most <= cfg.retry_attempts,
              f"most attempts on one URL {most} ({cfg.retry_attempts} attempts of one call allowed); "
              f"re-reads served from the cache: {final.usage.cache_hits}")
    check("queue has no duplicate URLs", len(queued) == len(final.url_queue), f"{len(final.url_queue)} entries, {len(queued)} distinct")
    check("every queue entry has a reason of selection", all(i.reason for i in final.url_queue),
          f"{sum(not i.reason for i in final.url_queue)} without a reason")
    check("every failed entry has an error text", all(i.error for i in final.url_queue if i.status.value == "error"))
    check("web budget respected", final.usage.web_searches <= cfg.max_web_searches
          and final.usage.http_requests <= cfg.max_http_requests,
          f"searches {final.usage.web_searches}/{cfg.max_web_searches}, HTTP requests "
          f"{final.usage.http_requests}/{cfg.max_http_requests}, cache hits {final.usage.cache_hits}")
    check("one user message", sum(r["type"] == "user_message" for r in records) == 1)

    lines = [
        f"# Scenario B: web research from a topic only{' (small web budget)' if args.small_budget else ''}", "",
        f"Model `{settings.llm_model}`, working limit {args.working_limit}, thinking {'on' if args.thinking else 'off'}, "
        f"web budget {cfg.max_web_searches} searches and {cfg.max_http_requests} HTTP requests. "
        f"Generated by `python -m lab2.scripts.run_web_research{' --small-budget' if args.small_budget else ''}`.", "",
        f"Task status: {final.status.value} ({final.status_reason}). Usage: {final.usage.model_dump()}.",
        f"Compactions: {len(compactions)}. Calls blocked by the web budget: {len(blocked)}.", "",
        "## Checks", "", "| Check | Result | Detail |", "|---|---|---|",
    ]
    lines += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in checks]
    lines += ["", "## Queries", ""] + [f"- {q}" for q in final.queries]
    lines += ["", "## URL queue", "", "| URL | Status | Selected because / failure |", "|---|---|---|"]
    for item in final.url_queue[:40]:
        lines.append(f"| {item.url[:90]} | {item.status.value} | {(item.reason + (' // ' + item.error if item.error else ''))[:140]} |")
    lines += ["", "## Review (out/review.md)", "", "```", text.strip(), "```", ""]
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / f"{tag}_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    (EVIDENCE_DIR / "traces").mkdir(exist_ok=True)
    shutil.copyfile(trace_path, EVIDENCE_DIR / "traces" / f"{tag}.jsonl")
    print("\n".join(lines[:lines.index("## URL queue")]))
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
