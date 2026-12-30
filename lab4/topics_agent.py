from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Callable
import json
from shared.levels.tools import l1_read, l2_read

from langchain_core.messages import AIMessage

from lab1.session import get_messages
from lab3.agent_tools import AgentCtx, deep_tools
from lab3.prompts import LEVELS_HELP
from lab3.registry import Registry
from lab3.runtime import guard, open_agent_runtime
from lab4.ingest_core import run_task_resumable
from lab4.topics_core import TopicStore, _json_with, parse_part_answer, make_card
from shared.config import ROOT
from shared.harness.runner import make_state_updater
from shared.tracing import message_text

TOPICS_TAG = "lab4_topics"
TOPICS_ROOT = ROOT / "lab4" / "state" / "topics"
PART_BUDGET = 250_000
MERGE_BUDGET = 100_000
MERGE_JOB = 1000
CFG = {"working_limit": 32768, "max_tokens": 6144, "recursion_limit": 400}
TOPIC_PROMPT = f"""\
You are a topic-analysis worker with your own context. The user message is one assignment: either to group the listed \
documents of one corpus part into topics, or to merge draft topics. {LEVELS_HELP}

Rules:
1. Follow the numbered procedure of the user message. It contains the L1 cards of the documents; open L2 only with \
l2_fragment for the sections that the procedure names.
2. Call record_finding right after you read a passage that supports a topic (document_id, fragment_id, exact line \
range inside the fragment, short quote). Issue the calls of one step together in one round.
3. Keep the number of model calls small; a budget check stops the run when the next call would not fit.
4. The final answer is ONLY the JSON object that the user message asks for: no code fence, no prose, no emoji. Use \
document_id values copied from the message or from tool results; never invent identifiers."""

TOPIC_CONTINUE = (
    "The completion check failed: {missing}. Continue the same task. Do not repeat tool calls you already made. "
    "Finish with the final answer: ONLY the JSON object requested in the first message."
)

def load_cards(rt: SimpleNamespace, ids: list[str]) -> dict[str, dict]:
    cards = {}
    for i in ids:
        res = json.loads(l1_read(rt.corpus, i).to_json())
        if res.get("ok"):
            cards[i] = make_card(res["data"])
    return cards

def latest_answer(agent: Any, thread_id: str) -> str:
    for m in reversed(get_messages(agent, thread_id)):
        if isinstance(m, AIMessage) and not m.tool_calls:
            return message_text(m).strip()
    return ""


def validate_part(ids: list[str]) -> Callable[[str], str | None]:
    def validate(text: str) -> str | None:
        got = parse_part_answer(text, ids)
        return None if got["topics"] else (got["problem"] or "no topics in the answer")
    return validate


def validate_merge(text: str) -> str | None:
    return None if _json_with(text, "topics") is not None else "the answer is not JSON with a topics list"


def open_topics_runtime(trace_name: str = "trace_topics") -> SimpleNamespace:
    rt = open_agent_runtime(TOPICS_TAG, trace_name=trace_name, working_limit=CFG["working_limit"],
                            max_tokens=CFG["max_tokens"])
    rt.registry = Registry(rt.state_dir / "subtasks.sqlite")
    return rt


def run_job(rt: SimpleNamespace, topics: TopicStore, run_key: str, job_no: int, request: str, budget: int,
            validate: Callable[[str], str | None], *, lock_timeout: float = 30.0,
            on_attempt: Callable[[str, bool], None] | None = None) -> dict:
    box: dict[str, Any] = {}
    bound = topics.part_task(run_key, job_no)
    fresh = bool(bound) and rt.store.get(bound).usage.model_calls == 0

    def make_agent(task_id: str):
        box["task_id"] = task_id
        if not rt.registry.get_subtask(task_id):
            rt.registry.add_subtask(task_id, f"lab4:{run_key}", "deep", request, "", budget, CFG)
        x = AgentCtx(rt.corpus, rt.store, rt.registry, task_id, make_state_updater(rt.store, task_id))
        built = rt.make_agent(task_id, deep_tools(x), TOPIC_PROMPT, guard(CFG["max_tokens"], budget))
        box["agent"] = built[0]
        return built

    def check() -> str | None:
        if "agent" not in box:
            return None
        return validate(latest_answer(box["agent"], rt.store.get(box["task_id"]).thread_id))

    def on_task(tid: str) -> None:
        topics.bind_part(run_key, job_no, tid)
        if on_attempt:
            on_attempt(tid, bound is not None)

    shim = SimpleNamespace(store=rt.store, state_dir=rt.state_dir, tracer=rt.tracer, make_agent=make_agent)
    run_task_resumable(shim, request, check, resume_id=bound, fresh=fresh, lock_timeout=lock_timeout,
                       on_task=on_task, recursion_limit=CFG["recursion_limit"], continue_prompt=TOPIC_CONTINUE)
    task_id = topics.part_task(run_key, job_no)
    st = rt.store.get(task_id)
    answer = latest_answer(box["agent"], st.thread_id)
    return {"task_id": task_id, "status": st.status.value, "status_reason": st.status_reason, "answer": answer,
            "problem": validate(answer), "evidence": [e.model_dump() for e in st.evidence][:60],
            "usage": st.usage.model_dump()}

def _text_of(data: object) -> str:
    if isinstance(data, dict):
        if isinstance(data.get("text"), str):
            return data["text"]
        lines = data.get("lines")
        if isinstance(lines, list):
            return "\n".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in lines)
    return ""


def add_excerpts(rt: SimpleNamespace, topics: list[dict], limit: int = 240) -> list[dict]:
    for t in topics:
        for e in t.get("evidence", []):
            try:
                res = json.loads(l2_read(rt.corpus, e["document_id"], e["start_line"], e["end_line"]).to_json())
            except (ValueError, KeyError, TypeError):
                continue
            text = _text_of(res.get("data")) if res.get("ok") else ""
            if text:
                e["excerpt"] = " ".join(text.split())[:limit]
    return topics
   