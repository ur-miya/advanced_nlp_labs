from lab2.scripts.run_excerpts import _count, _hits, _json


def test_hits_are_found_in_nested_results():
    resp = {"ok": True, "data": {"hits": [
        {"text": "a", "start_line": 1, "end_line": 3, "current_path": "data/x.txt"},
        {"text": "no line numbers"},
    ]}}
    assert len(_hits(resp)) == 1


def test_count_requires_an_integer():
    assert _count({"data": {"count": 7}}) == 7
    assert _count({"data": {"count": "7"}}) is None


def test_json_accepts_text_blocks_and_plain_text():
    assert _count(_json([{"type": "text", "text": '{"data": {"count": 2}}'}])) == 2
    assert "raw" in _json("not json")
