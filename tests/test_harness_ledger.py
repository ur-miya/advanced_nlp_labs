from shared.harness.ledger import add_range, covers, evidence_from_hit, record_read, stale_ranges
from shared.harness.state import TaskState
import pytest

D, H = "doc_1", "hash_a"


def test_overlapping_and_adjacent_ranges_merge():
    s = TaskState.new("g")
    s = add_range(s, document_id=D, content_hash=H, start=1, end=10)
    s = add_range(s, document_id=D, content_hash=H, start=11, end=20)
    s = add_range(s, document_id=D, content_hash=H, start=5, end=8)
    s = add_range(s, document_id=D, content_hash=H, start=30, end=40)
    assert [(r.start, r.end) for r in s.processed_ranges] == [(1, 20), (30, 40)]
    assert covers(s, document_id=D, content_hash=H, start=3, end=19)
    assert not covers(s, document_id=D, content_hash=H, start=15, end=35)


def test_ranges_of_other_hash_or_document_stay_separate():
    s = TaskState.new("g")
    s = add_range(s, document_id=D, content_hash=H, start=1, end=10)
    s = add_range(s, document_id=D, content_hash="hash_b", start=1, end=10)
    s = add_range(s, document_id="doc_2", content_hash=H, start=1, end=10)
    assert len(s.processed_ranges) == 3
    assert not covers(s, document_id=D, content_hash="hash_c", start=1, end=2)


def test_stale_ranges_follow_hash_changes():
    s = add_range(TaskState.new("g"), document_id=D, content_hash=H, start=1, end=5)
    assert stale_ranges(s, {D: H}) == []
    assert [r.content_hash for r in stale_ranges(s, {D: "hash_new"})] == [H]
    assert stale_ranges(s, {"other": "x"}) == []


def test_invalid_range_is_rejected():
    with pytest.raises(ValueError):
        add_range(TaskState.new("g"), document_id=D, content_hash=H, start=5, end=2)


def test_record_read_and_evidence_from_hit():
    s = TaskState.new("g")
    data = {"document_id": D, "content_hash": H, "start_line": 7, "end_line": 9}
    assert record_read(s, data).processed_ranges[0].end == 9
    assert record_read(s, {**data, "end_line": 0}) == s
    item = evidence_from_hit({"path": "docs/a.txt", "document_id": D, "content_hash": "abcdef1234567890",
                              "page": 3, "start_line": 60, "end_line": 86}, "revision is X")
    assert item.source == D and item.locator == "docs/a.txt page 3 lines 60-86 sha256:abcdef123456"
