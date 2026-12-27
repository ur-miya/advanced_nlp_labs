import json

import pytest

from shared.harness.evidence import EvidenceRejected, add_evidence, build_evidence_tool
from shared.harness.ledger import add_range
from shared.harness.research import enqueue, mark_done
from shared.harness.state import TaskState

HASH = "a" * 64


def _state():
    return add_range(TaskState(task_id="t", thread_id="t", goal="goal"), document_id="doc1", content_hash=HASH,
                     start=10, end=50)


def test_evidence_inside_a_read_range_is_saved_with_a_locator():
    state, info = add_evidence(_state(), "a fact", "doc1", 20, 30, quote="exact words")
    assert info["saved"] and len(state.evidence) == 1
    assert state.evidence[0].locator == 'lines 20-30 sha256:aaaaaaaaaaaa "exact words"'


@pytest.mark.parametrize("source,start,end,code", [
    ("doc1", 60, 70, "range_not_read"), ("doc1", 45, 55, "range_not_read"), ("other", 20, 30, "range_not_read"),
    ("doc1", 0, 5, "invalid_range"), ("doc1", 30, 20, "invalid_range"), ("", 20, 30, "empty_source"),
])
def test_evidence_outside_what_was_read_is_rejected(source, start, end, code):
    with pytest.raises(EvidenceRejected) as exc:
        add_evidence(_state(), "a fact", source, start, end)
    assert exc.value.code == code


def test_claim_rules_and_duplicates():
    with pytest.raises(EvidenceRejected) as exc:
        add_evidence(_state(), "  ", "doc1", 20, 30)
    assert exc.value.code == "empty_claim"
    with pytest.raises(EvidenceRejected) as exc:
        add_evidence(_state(), "x" * 501, "doc1", 20, 30)
    assert exc.value.code == "claim_too_long"
    state, _ = add_evidence(_state(), "a fact", "doc1", 20, 30)
    again, info = add_evidence(state, "a fact", "doc1", 20, 30)
    assert info["duplicate"] and not info["saved"] and len(again.evidence) == 1


def test_web_evidence_needs_a_page_that_was_read():
    state = _state()
    state, _ = enqueue(state, "http://a.test/x", "found by a search")
    with pytest.raises(EvidenceRejected) as exc:
        add_evidence(state, "a fact", "http://a.test/x")
    assert exc.value.code == "source_not_read"
    with pytest.raises(EvidenceRejected) as exc:
        add_evidence(state, "a fact", "http://unknown.test/")
    assert exc.value.code == "source_not_in_queue"
    state = mark_done(state, "http://a.test/x")
    state, info = add_evidence(state, "a fact", "http://a.test/x", quote="a line")
    assert info["saved"] and state.evidence[0].source == "http://a.test/x"


def test_the_tool_answers_with_the_standard_envelope():
    box = {"state": _state()}
    tool = build_evidence_tool(lambda: box["state"], lambda fn: box.__setitem__("state", fn(box["state"])))
    ok = json.loads(tool.invoke({"claim": "a fact", "source": "doc1", "start": 20, "end": 30}))
    assert ok["ok"] and ok["data"]["saved"] and len(box["state"].evidence) == 1
    repeat = json.loads(tool.invoke({"claim": "a fact", "source": "doc1", "start": 20, "end": 30}))
    assert repeat["ok"] and repeat["data"]["duplicate"] and len(box["state"].evidence) == 1
    bad = json.loads(tool.invoke({"claim": "a fact", "source": "doc1", "start": 60, "end": 70}))
    assert not bad["ok"] and bad["error"]["code"] == "range_not_read" and len(box["state"].evidence) == 1
