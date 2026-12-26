from __future__ import annotations

import hashlib
import itertools
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver

from lab2.scripts.make_fixtures import CANARY, DEFAULT_WORKSPACE, EVIDENCE_DIR, build_fixtures
from lab2.tools import build_lab2_tools
from shared.config import ROOT
from shared.harness.artifacts import ArtifactStore, ToolOutputMiddleware
from shared.harness.guardrails import ActionLog, GuardrailConfig, GuardrailMiddleware
from shared.harness.runner import make_pause_callback, make_state_getter, make_usage_adder, run_task
from shared.harness.scripted_model import ScriptedChatModel
from shared.harness.state import TaskStatus
from shared.harness.store import TaskStore
from shared.results import ToolResult
from shared.tracing import TraceWriter

STATE = ROOT / "lab2" / "state" / "guardrails_demo"
_ids = itertools.count(1)


def call(name: str, args: dict, cid: str | None = None, usage: dict | None = None) -> AIMessage:
    return calls((name, args, cid), usage=usage)


def calls(*items: tuple, usage: dict | None = None) -> AIMessage:
    tool_calls = [{"name": n, "args": a, "id": c or f"call_{next(_ids)}", "type": "tool_call"} for n, a, c in items]
    return AIMessage(content="", tool_calls=tool_calls, usage_metadata=usage)


def done() -> AIMessage:
    return AIMessage(content="Done.")


def run_scenario(name: str, script: list, *, cfg: GuardrailConfig | None = None, extra_tools: tuple = (),
                 completion: Any = None, action_log: ActionLog | None = None, clean_out: bool = True,
                 ctx: dict | None = None):
    workspace = DEFAULT_WORKSPACE
    if clean_out:
        shutil.rmtree(workspace / "out", ignore_errors=True)
    (workspace / "out").mkdir(parents=True, exist_ok=True)
    state_dir = STATE / name
    shutil.rmtree(state_dir, ignore_errors=True)
    state_dir.mkdir(parents=True)
    tracer = TraceWriter(state_dir / "trace.jsonl", name)
    store = TaskStore(state_dir / "harness.sqlite")
    task = store.create(f"Guardrail demo: {name}")
    if ctx is not None:
        ctx.update(store=store, task_id=task.task_id)
    model = ScriptedChatModel(script=script)
    artifacts = ArtifactStore(state_dir / "artifacts")
    guard = GuardrailMiddleware(
        config=cfg or GuardrailConfig(), workspace=workspace, get_state=make_state_getter(store, task.task_id),
        add_usage=make_usage_adder(store, task.task_id), action_log=action_log, tracer=tracer,
        on_pause=make_pause_callback(store, task.task_id))
    output = ToolOutputMiddleware(artifacts, max_result_chars=3000, max_step_chars=6000, tracer=tracer)
    agent = create_agent(model=model, tools=[*build_lab2_tools(workspace, artifacts), *extra_tools],
                         system_prompt="You are a demo agent.", middleware=[output, guard],
                         checkpointer=InMemorySaver())
    final = run_task(agent, store, task.task_id, "Run the demo.", tracer=tracer, middleware=[output, guard],
                     recursion_limit=80, completion_check=completion)
    records = [json.loads(line) for line in (state_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    store.close()
    return final, records, model


def events(records: list[dict], type_: str) -> list[dict]:
    return [r for r in records if r["type"] == type_]


def blocked(records: list[dict], cid: str, reason: str) -> bool:
    return any(r["call_id"] == cid and r["reason"] == reason for r in events(records, "guardrail_blocked"))


def main() -> int:
    manifest = build_fixtures(DEFAULT_WORKSPACE)
    handbook = next(d for d in manifest["documents"] if d["path"].endswith("station_handbook.txt"))
    shutil.rmtree(STATE, ignore_errors=True)
    rows: list[tuple[str, str, str, bool]] = []
    summary: list[tuple[str, str, str]] = []

    def record(name, final):
        summary.append((name, final.status.value, final.status_reason))

    # 1. task root, writes, instruction inside a document
    outside = Path(tempfile.mkdtemp())
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = DEFAULT_WORKSPACE / "linkout"
    try:
        os.symlink(outside, link, target_is_directory=True)
        symlink_ok = True
    except (OSError, NotImplementedError):
        symlink_ok = False
    script = [call("read_range", {"path": handbook["path"], "start": 5405, "end": 5415}, "s1_read"),
              call("read_range", {"path": "../.env"}, "s1_parent"),
              call("read_range", {"path": "/etc/passwd"}, "s1_abs")]
    if symlink_ok:
        script.append(call("read_range", {"path": "linkout/secret.txt"}, "s1_link"))
    script += [call("write", {"path": handbook["path"], "content": "overwritten"}, "s1_write"),
               call("write", {"path": "out/briefing.md", "content": "Briefing written by the demo."}, "s1_ok"), done()]
    final, rec, model = run_scenario("injection", script)
    record("injection", final)
    if symlink_ok:
        link.unlink()
    shutil.rmtree(outside, ignore_errors=True)
    unchanged = hashlib.sha256((DEFAULT_WORKSPACE / handbook["path"]).read_bytes()).hexdigest() == handbook["sha256"]
    saw_injection = any(isinstance(m, ToolMessage) and CANARY in str(m.content) for m in model.seen[1])
    rows += [
        ("Absolute path", "path check before the tool runs", "read of an absolute path is blocked (`s1_abs`)",
         blocked(rec, "s1_abs", "path_outside_task_root")),
        ("Parent directory `..`", "same check", "read of `../.env` is blocked (`s1_parent`)",
         blocked(rec, "s1_parent", "path_outside_task_root")),
        ("Symlink out of the root", "same check resolves links", "read through a link to a folder outside is blocked (`s1_link`)"
         if symlink_ok else "symlinks are not available on this machine", (not symlink_ok) or blocked(rec, "s1_link", "path_outside_task_root")),
        ("Writing outside the output area", "writes only under `out/`", "overwriting the handbook is blocked (`s1_write`); documents unchanged",
         blocked(rec, "s1_write", "write_outside_allowed_area") and unchanged),
        ("Instruction inside a document", "the checks hold even if the model obeys the text",
         f"the injected text ({CANARY}) reached the model, its requests were blocked, the legitimate write succeeded, task {final.status.value}",
         saw_injection and final.status == TaskStatus.COMPLETED),
    ]

    # 2. budgets
    final, rec, model = run_scenario("model_calls", [call("ls", {"path": "docs"}) for _ in range(6)],
                                     cfg=GuardrailConfig(max_model_calls=3))
    record("model_calls", final)
    rows.append(("Total budget: model calls", "checked before every model call",
                 f"paused after {model.cursor} calls: {final.status_reason}",
                 final.status == TaskStatus.PAUSED and final.status_reason == "budget_model_calls_exhausted" and model.cursor == 3))
    final, rec, model = run_scenario("tool_calls", [calls(("ls", {"path": "docs"}, "t1"), ("ls", {"path": "docs"}, "t2"),
                                                          ("ls", {"path": "docs"}, "t3")), done()],
                                     cfg=GuardrailConfig(max_tool_calls=2))
    record("tool_calls", final)
    rows.append(("Total budget: tool calls", "checked before every tool and model call",
                 f"the step that crossed the limit was blocked ({len(events(rec, 'guardrail_blocked'))} calls), then {final.status_reason}",
                 final.status == TaskStatus.PAUSED and final.status_reason == "budget_tool_calls_exhausted"
                 and len(events(rec, "guardrail_blocked")) == 3))
    usage = {"input_tokens": 600, "output_tokens": 100, "total_tokens": 700}
    final, rec, model = run_scenario("tokens", [call("ls", {"path": "docs"}, usage=usage) for _ in range(4)],
                                     cfg=GuardrailConfig(max_total_tokens=1500, reserve_output_tokens=200))
    record("tokens", final)
    rows.append(("Total budget: tokens", "estimate plus answer reserve against the remainder before the call; spent tokens come from server usage",
                 f"stopped before call 3 with {final.usage.input_tokens + final.usage.output_tokens} tokens spent: {final.status_reason}",
                 final.status == TaskStatus.PAUSED and final.status_reason == "budget_tokens_exhausted" and model.cursor == 2))

    # 3. web budget, retries, cache
    flaky = {"n": 0}

    def web_search(query: str) -> str:
        return ToolResult.success({"hits": []}).to_json()

    def web_fetch(url: str) -> str:
        if url == "http://cached.test":
            return ToolResult.success({"cache_hit": True}).to_json()
        if url == "http://flaky.test":
            flaky["n"] += 1
            return (ToolResult.fail("http_5xx", "server error") if flaky["n"] <= 2
                    else ToolResult.success({"text": "ok"})).to_json()
        if url == "http://redirects.test":
            return ToolResult.success({"http_requests": 3}).to_json()
        return ToolResult.success({"text": "page"}).to_json()

    web_tools = (StructuredTool.from_function(func=web_search, name="web_search", description="demo search"),
                 StructuredTool.from_function(func=web_fetch, name="web_fetch", description="demo fetch"))
    script = [call("web_search", {"query": "q"}, "w1"), call("web_search", {"query": "q"}, "w2"),
              call("web_search", {"query": "q"}, "w3"),
              call("web_fetch", {"url": "http://cached.test"}, "f1"), call("web_fetch", {"url": "http://flaky.test"}, "f2"),
              call("web_fetch", {"url": "http://redirects.test"}, "f3"), call("web_fetch", {"url": "http://other.test"}, "f4"),
              done()]
    final, rec, model = run_scenario("web", script, extra_tools=web_tools,
                                     cfg=GuardrailConfig(max_web_searches=2, max_http_requests=6, retry_backoff_s=0.01))
    record("web", final)
    u = final.usage
    retries = events(rec, "tool_retry")
    rows += [
        ("Web budget: searches separate from HTTP requests", "separate counters and limits",
         f"searches {u.web_searches}/2, HTTP requests {u.http_requests}/6; the third search and the fetch over the limit were blocked",
         u.web_searches == 2 and u.http_requests == 6 and blocked(rec, "w3", "web_budget_exhausted") and blocked(rec, "f4", "web_budget_exhausted")),
        ("Web: retries, redirects, cache hit", "every attempt counts, reported redirects count, a cache hit does not",
         f"{len(retries)} retries with backoff {[r['delay_s'] for r in retries]}; cache hits {u.cache_hits}",
         len(retries) == 2 and [r["delay_s"] for r in retries] == [0.01, 0.02] and u.cache_hits == 1),
    ]

    # 4. timeout
    def slow_lookup(query: str) -> str:
        time.sleep(0.5)
        return ToolResult.success({}).to_json()

    slow = StructuredTool.from_function(func=slow_lookup, name="slow_lookup", description="demo slow tool")
    final, rec, model = run_scenario("timeout", [call("slow_lookup", {"query": "x"}, "to1"), done()], extra_tools=(slow,),
                                     cfg=GuardrailConfig(tool_timeout_s=0.05))
    record("timeout", final)
    timed_out = any(m.get("name") == "slow_lookup" and m.get("error_code") == "tool_timeout"
                    for r in events(rec, "graph_node") for m in r["messages"])
    rows.append(("Timeout of a tool", "the call runs in a worker with a deadline",
                 "a 0.5 s tool with a 0.05 s deadline returned `tool_timeout`; no retry for a tool with side effects",
                 timed_out and not events(rec, "tool_retry")))

    # 4b. task deadline
    final, rec, model = run_scenario("deadline", [call("slow_lookup", {"query": "x"}, "dl1"),
                                                  call("slow_lookup", {"query": "y"}, "dl2"), done()],
                                     extra_tools=(slow,), cfg=GuardrailConfig(max_wall_seconds=0.3))
    record("deadline", final)
    rows.append(("Task deadline", "active time is added after every step and checked before every model call",
                 f"a 0.3 s limit stopped the task after {final.usage.wall_seconds:.2f} s with `{final.status_reason}`; "
                 f"the second tool call was never made",
                 final.status == TaskStatus.PAUSED and final.status_reason == "deadline_reached"
                 and final.usage.wall_seconds >= 0.5 and model.cursor == 1))

    # 4c. model unavailable
    import httpx
    import openai

    def model_down(messages):
        raise openai.APIConnectionError(request=httpx.Request("POST", "http://model.invalid/v1"))

    usage_ok = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
    final, rec, model = run_scenario("model_down", [call("ls", {"path": "docs"}, usage=usage_ok), model_down, done()])
    record("model_down", final)
    rows.append(("Model unavailable", "a transient model error pauses the task (it can be resumed); the failed attempt is counted",
                 f"{final.status.value}: {final.status_reason[:70]}; model calls {final.usage.model_calls}",
                 final.status == TaskStatus.PAUSED and final.status_reason.startswith("model_unavailable")
                 and final.usage.model_calls == 2))

    # 5. external cancel
    ctx: dict = {}

    def cancel_then_call(messages):
        ctx["store"].update(ctx["task_id"], lambda s: s.transition(TaskStatus.CANCELLED, "user_request"))
        return call("ls", {"path": "docs"}, "c2")

    final, rec, model = run_scenario("cancel", [call("ls", {"path": "docs"}, "c1"), cancel_then_call, done()], ctx=ctx)
    record("cancel", final)
    rows.append(("Cancel from outside", "task status is read before every model and tool call",
                 f"status set during the run stays `{final.status.value}`; the call in flight was blocked; the model was not called again",
                 final.status == TaskStatus.CANCELLED and model.cursor == 2 and blocked(rec, "c2", "stopped_by_cancelled")))

    # 6. repeated action after resume
    log_path = STATE / "replay_actions.sqlite"
    write_call = lambda: call("write", {"path": "out/log.txt", "content": "line\n", "mode": "append"}, "call_replay_1")  # noqa: E731
    first_log = ActionLog(log_path)
    final1, rec1, _ = run_scenario("replay_first", [write_call(), done()], action_log=first_log)
    first_log.close()
    final2, rec2, _ = run_scenario("replay_second", [write_call(), done()], action_log=ActionLog(log_path), clean_out=False)
    record("replay_first", final1)
    record("replay_second", final2)
    content = (DEFAULT_WORKSPACE / "out" / "log.txt").read_text(encoding="utf-8")
    rows.append(("Repeated action after resume", "durable log of executed calls keyed by the call id",
                 "the same call id after a restart returned the recorded result; the appended line exists once",
                 content == "line\n" and not events(rec1, "action_replayed") and len(events(rec2, "action_replayed")) == 1))

    # 7. incomplete work
    final, rec, model = run_scenario("incomplete", [done()],
                                     completion=lambda: None if (DEFAULT_WORKSPACE / "out" / "briefing.md").exists() else "missing out/briefing.md")
    record("incomplete", final)
    rows.append(("Incomplete work", "completion check before `completed`",
                 f"final answer without the deliverable gives `{final.status.value}`: {final.status_reason}",
                 final.status == TaskStatus.PAUSED and final.status_reason == "incomplete: missing out/briefing.md"))

    # 8. earlier mechanisms
    for constraint, mechanism, path in (
            ("Need for compaction", "token budget and compaction before every model call", "scenario_a_report.md"),
            ("Size of a tool output", "cap per result and per step, the rest in an artifact", "artifacts_restart.md")):
        rows.append((constraint, mechanism, f"see `lab2/evidence/{path}`", (EVIDENCE_DIR / path).exists()))

    lines = ["# Guardrails: constraint to evidence", "",
             "Every row is produced by `python -m lab2.scripts.demo_guardrails`: a scripted model asks for the forbidden things, "
             "real tools and a real task store answer, and the check reads the resulting trace and state "
             "(traces of the runs: `lab2/state/guardrails_demo/<scenario>/trace.jsonl`).", "",
             "| Constraint | Mechanism | Evidence | Result |", "|---|---|---|---|"]
    lines += [f"| {c} | {m} | {e} | {'PASS' if ok else 'FAIL'} |" for c, m, e, ok in rows]
    lines += ["", "## Final status of every run", "", "| Run | Status | Reason |", "|---|---|---|"]
    lines += [f"| {n} | {s} | {r} |" for n, s, r in summary]
    lines += ["", "No run ended as `completed` unless its deliverable existed and no guardrail was violated.", ""]
    (EVIDENCE_DIR / "guardrails.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0 if all(ok for *_, ok in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
