from lab3.agent_tools import merge_ranges
from lab3.registry import Registry


def test_merge_ranges_joins_overlapping_and_adjacent():
    assert merge_ranges([(5, 9), (1, 4), (20, 25), (8, 12)]) == [(1, 12), (20, 25)]
    assert merge_ranges([]) == []


def test_scope_scans_and_children(tmp_path):
    reg = Registry(tmp_path / "r.sqlite")
    reg.add_subtask("c1", "p1", "deep", "req", "", 1000, {"working_limit": 1})
    assert reg.get_subtask("c1")["parent_task_id"] == "p1" and reg.children("p1")[0]["task_id"] == "c1"
    docs = [{"document_id": "d1", "path": "a.md", "content_hash": "h", "fragments": 2}]
    reg.freeze("c1", "agents", "read_all", docs)
    reg.freeze("c1", "other", "scan", [])
    meta, got = reg.scope("c1")
    assert meta["folder"] == "agents" and meta["mode"] == "read_all" and len(got) == 1
    reg.record_scan("c1", "L2/grep/x/0/0", False, "cur1", False, 3)
    reg.record_scan("c1", "L2/grep/x/0/0", True, None, True, 4)
    s = reg.scans("c1")[0]
    assert (s["pages"], s["docs_scanned"], s["done"]) == (2, 7, 1)
