"""Evidence that a looping dialogue ends at the step limit: a model that never stops calling a tool.

Usage: python -m lab1.scripts.demo_loop_limit
Writes lab1/evidence/traces/06_loop_limit.jsonl and lab1/evidence/loop_limit.md.
"""
from __future__ import annotations

import itertools
import tempfile
from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from lab1.agent import build_agent
from lab1.scripts.make_fixtures import build
from lab1.session import get_messages, run_turn
from shared.config import get_settings
from shared.tracing import TraceWriter

LAB_DIR = Path(__file__).resolve().parents[1]
_COUNTER = itertools.count(1)


class LoopingModel(BaseChatModel):
    looping: bool = True

    @property
    def _llm_type(self) -> str:
        return "looping"

    def bind_tools(self, tools, **kwargs):  # type: ignore[override]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # type: ignore[override]
        if self.looping:
            call = {"name": "ls", "args": {"path": "."}, "id": f"call_{next(_COUNTER)}", "type": "tool_call"}
            message = AIMessage(content="", tool_calls=[call])
        else:
            message = AIMessage(content="Yes, I am here. The listing loop was stopped by the step limit.")
        return ChatResult(generations=[ChatGeneration(message=message)])


def main() -> None:
    trace_path = LAB_DIR / "evidence" / "traces" / "06_loop_limit.jsonl"
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "workspace"
        build(root, Path(tmp) / "session")
        model = LoopingModel()
        agent = build_agent(get_settings(), root, llm=model)
        tracer = TraceWriter(trace_path, "loop-limit")
        first = run_turn(agent, "Keep listing the workspace until I say stop.", thread_id="demo",
                         tracer=tracer, recursion_limit=10)
        model.looping = False
        second = run_turn(agent, "Are you still there?", thread_id="demo", tracer=tracer, recursion_limit=10)
        messages = get_messages(agent, "demo")
    calls = sum(len(m.tool_calls) for m in messages if isinstance(m, AIMessage))
    results = sum(isinstance(m, ToolMessage) for m in messages)
    lines = [
        "# Step limit evidence", "",
        "A scripted model that always calls `ls` runs with `recursion_limit=10`.", "",
        f"- Turn 1: status `{first.status}` after {first.steps} graph updates and {first.tool_calls} tool calls ({first.error}).",
        f"- Turn 2: status `{second.status}`, answer: {second.answer!r}.",
        f"- History after both turns: {calls} tool calls and {results} tool results "
        f"({'every call has a result' if calls == results else 'MISMATCH'}).",
        "- The trace is `lab1/evidence/traces/06_loop_limit.jsonl`.", "",
    ]
    out = LAB_DIR / "evidence" / "loop_limit.md"
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
