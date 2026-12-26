from __future__ import annotations

import argparse
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterator

from lab1.agent import build_agent
from lab1.scripts.make_fixtures import regenerate
from lab1.session import TurnResult, describe_graph, run_turn
from shared.config import get_settings
from shared.tools.catalog_tool import build_all_tools
from shared.tracing import TraceWriter

LAB_DIR = Path(__file__).resolve().parent
EXIT_WORDS = {"exit", "quit", "/exit", "/quit"}
HELP = (
    "Commands: exit | quit  - leave; /graph - print the agent graph (Mermaid); /trace - print the trace path;\n"
    "          !add <files|*> - copy files from the session folder into input/ (simulates adding files by hand)."
)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m lab1.cli", description="File-organizer agent (Lab 1).")
    ap.add_argument("--workspace", default=str(LAB_DIR / "workspace"), help="workspace root (input/, data/)")
    ap.add_argument("--session-dir", default=str(LAB_DIR / "session_files"), help="files used by !add")
    ap.add_argument("--trace-dir", default=str(LAB_DIR / "traces"), help="where the JSONL trace is written")
    ap.add_argument("--script", help="replay user turns from a text file (lines starting with # are comments)")
    ap.add_argument("--fresh", action="store_true", help="recreate the fixtures (wipes input/, data/, catalog.json)")
    ap.add_argument("--recursion-limit", type=int, help="override AGENT_RECURSION_LIMIT")
    return ap.parse_args(argv)


def _turns(script: str | None) -> Iterator[tuple[str, bool]]:
    """Yield (line, echo). Echo is True for scripted lines, which are not typed by a person."""
    if script:
        for raw in Path(script).read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                yield line, True
        return
    while True:
        try:
            yield input("you> "), False
        except (EOFError, KeyboardInterrupt):
            print()
            return


def _short(value: object, limit: int = 70) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _print_event(kind: str, payload: dict) -> None:
    if kind == "tool_call":
        args = ", ".join(f"{k}={_short(v)}" for k, v in payload["args"].items())
        print(f"  [tool] {payload['name']}({args})")
    elif kind == "tool_result":
        name = payload.get("name") or "tool"
        if payload.get("ok") is False:
            print(f"         <- {name}: error {payload.get('error_code')}")
        else:
            print(f"         <- {name}: ok" + (" (truncated)" if payload.get("truncated") else ""))


def _print_result(result: TurnResult) -> None:
    if result.answer:
        print(f"agent> {result.answer}")
    if result.status == "empty_response":
        print("agent> (the model returned an empty answer; try again or raise LLM_MAX_TOKENS)")
    elif result.status == "recursion_limit":
        print(f"agent> (stopped: {result.error}; ask me to continue if needed)")
    elif result.status == "error":
        print(f"agent> (error: {result.error})")
    for code in result.warnings:
        print(f"  [warning] {code}")
    print(f"  [run {result.run_id}: {result.steps} graph steps, {result.tool_calls} tool calls, "
          f"{result.tokens.get('total_tokens', 0)} tokens, {result.duration_s}s]")


def _manual_add(text: str, session_dir: Path, workspace: Path, tracer: TraceWriter) -> None:
    names = text.split()[1:]
    if not names or names == ["*"]:
        names = sorted(p.name for p in session_dir.iterdir() if p.is_file()) if session_dir.is_dir() else []
    added = []
    for name in names:
        src = session_dir / Path(name).name
        if not src.is_file():
            print(f"  [user action] not found in session folder: {name}")
            continue
        shutil.copy2(src, workspace / "input" / src.name)
        added.append(src.name)
    tracer.event(None, "manual_add", files=added)
    print(f"  [user action] added to input/: {', '.join(added) or 'nothing'}")


def main(argv: list[str] | None = None, *, llm: object = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parse(argv)
    settings = get_settings()
    if llm is None and not settings.llm_api_key:
        print("LLM_API_KEY is not set; put it into .env (see .env.example).", file=sys.stderr)
        return 2

    workspace = Path(args.workspace).resolve()
    session_dir = Path(args.session_dir).resolve()
    if args.fresh:
        regenerate(workspace, session_dir)
    (workspace / "input").mkdir(parents=True, exist_ok=True)
    (workspace / "data").mkdir(parents=True, exist_ok=True)

    limit = args.recursion_limit or settings.agent_recursion_limit
    session_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    tracer = TraceWriter(Path(args.trace_dir) / f"{session_id}.jsonl", session_id, secrets=[settings.llm_api_key])
    tools = build_all_tools(workspace)
    agent = build_agent(settings, workspace, llm=llm, tools=tools)
    tracer.event(None, "session_start", workspace=workspace.name, model=settings.llm_model,
                 recursion_limit=limit, tools=[t.name for t in tools])
    print(f"File organizer ready (workspace: {workspace}). Type 'exit' to quit, /help for commands.")
    print(f"Trace: {tracer.path}")

    for line, echo in _turns(args.script):
        text = line.strip()
        if not text:
            continue
        if echo:
            print(f"you> {text}")
        if text.lower() in EXIT_WORDS:
            break
        if text == "/help":
            print(HELP)
        elif text == "/graph":
            print(describe_graph(agent)["mermaid"])
        elif text == "/trace":
            print(tracer.path)
        elif text.startswith("!add"):
            _manual_add(text, session_dir, workspace, tracer)
        else:
            _print_result(run_turn(agent, text, thread_id=session_id, tracer=tracer,
                                   recursion_limit=limit, on_event=_print_event))
    tracer.event(None, "session_end")
    print("Bye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
