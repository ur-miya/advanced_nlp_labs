import json
import threading

import pytest
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from lab2.cli import main
from shared.harness.checkpointing import open_checkpointer
from shared.harness.state import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATUSES,
    EvidenceItem,
    InvalidTransition,
    ProcessedRange,
    TaskState,
    TaskStatus,
    UrlItem,
)
from shared.harness.store import TaskNotFound, TaskStore


def test_state_json_roundtrip_keeps_every_field():
    state = TaskState.new("Summarize the document", plan=["read", "answer"]).model_copy(
        update={
            "url_queue": [UrlItem(url="http://example.test/a", reason="top result")],
            "processed_ranges": [ProcessedRange(document_id="d1", content_hash="h", start=1, end=40)],
            "evidence": [EvidenceItem(claim="fact", source="d1", locator="lines 3-4")],
            "summary": "short summary",
        }
    )
    restored = TaskState.model_validate_json(state.model_dump_json())
    assert restored == state
    assert json.loads(state.model_dump_json())["status"] == "queued"


def test_empty_goal_is_rejected():
    with pytest.raises(ValueError):
        TaskState.new("")


@pytest.mark.parametrize("src", list(TaskStatus))
@pytest.mark.parametrize("dst", list(TaskStatus))
def test_transition_matrix(src, dst):
    state = TaskState.new("g").model_copy(update={"status": src})
    if dst in ALLOWED_TRANSITIONS[src]:
        moved = state.transition(dst, "why")
        assert moved.status == dst and moved.status_reason == "why"
    else:
        with pytest.raises(InvalidTransition):
            state.transition(dst)


def test_terminal_statuses_have_no_exit():
    for status in TERMINAL_STATUSES:
        assert ALLOWED_TRANSITIONS[status] == frozenset()


def test_store_persists_across_reopen(tmp_path):
    db = tmp_path / "h.sqlite"
    with TaskStore(db) as store:
        created = store.create("goal")
    with TaskStore(db) as store:
        loaded = store.get(created.task_id)
        assert loaded == created
        assert [s.task_id for s in store.list()] == [created.task_id]


def test_store_update_bumps_version_and_rolls_back_on_error(tmp_path):
    with TaskStore(tmp_path / "h.sqlite") as store:
        created = store.create("goal")
        paused = store.update(created.task_id, lambda s: s.transition(TaskStatus.PAUSED, "r"))
        assert paused.version == 1 and store.get(created.task_id).status == TaskStatus.PAUSED
        with pytest.raises(InvalidTransition):
            store.update(created.task_id, lambda s: s.transition(TaskStatus.COMPLETED))
        after = store.get(created.task_id)
        assert after.version == 1 and after.status == TaskStatus.PAUSED


def test_store_missing_task(tmp_path):
    with TaskStore(tmp_path / "h.sqlite") as store:
        with pytest.raises(TaskNotFound):
            store.get("nope")
        with pytest.raises(TaskNotFound):
            store.update("nope", lambda s: s)


def test_concurrent_updates_from_two_connections_do_not_lose_writes(tmp_path):
    db = tmp_path / "h.sqlite"
    with TaskStore(db) as seed:
        task_id = seed.create("goal").task_id

    def bump(s: TaskState) -> TaskState:
        return s.model_copy(update={"usage": s.usage.model_copy(update={"steps": s.usage.steps + 1})})

    def worker():
        with TaskStore(db) as store:
            for _ in range(25):
                store.update(task_id, bump)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with TaskStore(db) as store:
        final = store.get(task_id)
    assert final.usage.steps == 50 and final.version == 50


class _Counter(TypedDict):
    n: int


def _build_graph(saver):
    builder = StateGraph(_Counter)
    builder.add_node("inc", lambda s: {"n": s["n"] + 1})
    builder.add_edge(START, "inc")
    builder.add_edge("inc", END)
    return builder.compile(checkpointer=saver)


def test_checkpoint_survives_reopening_the_database(tmp_path):
    db = tmp_path / "cp.sqlite"
    config = {"configurable": {"thread_id": "t1"}}
    saver = open_checkpointer(db)
    assert _build_graph(saver).invoke({"n": 1}, config)["n"] == 2
    saver.conn.close()
    reopened = open_checkpointer(db)
    try:
        assert _build_graph(reopened).get_state(config).values["n"] == 2
    finally:
        reopened.conn.close()


def _cli(tmp_path, capsys, *args):
    code = main(["--state-dir", str(tmp_path), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_lifecycle(tmp_path, capsys):
    code, out, _ = _cli(tmp_path, capsys, "new", "--goal", "demo")
    assert code == 0
    tid = json.loads(out)["task_id"]
    for command, expected in (("pause", "paused"), ("resume", "queued"), ("cancel", "cancelled")):
        code, out, _ = _cli(tmp_path, capsys, command, tid)
        assert code == 0 and json.loads(out)["status"] == expected
    code, out, _ = _cli(tmp_path, capsys, "status", tid, "--full")
    assert code == 0 and json.loads(out)["status"] == "cancelled"
    code, out, _ = _cli(tmp_path, capsys, "list")
    assert code == 0 and len(json.loads(out)) == 1


def test_cli_errors_have_distinct_exit_codes(tmp_path, capsys):
    _, out, _ = _cli(tmp_path, capsys, "new", "--goal", "demo")
    tid = json.loads(out)["task_id"]
    code, _, err = _cli(tmp_path, capsys, "resume", tid)
    assert code == 1 and "cannot change status" in err
    code, _, err = _cli(tmp_path, capsys, "status", "missing")
    assert code == 2 and "not found" in err
