import json

from shared.results import ToolResult


def test_success_envelope():
    r = ToolResult.success({"lines": 3})
    assert r.ok and r.error is None and r.truncated is False
    assert json.loads(r.to_json()) == {"ok": True, "data": {"lines": 3}, "error": None, "truncated": False}


def test_truncated_flag():
    assert ToolResult.success("x", truncated=True).truncated is True


def test_fail_envelope():
    r = ToolResult.fail("not_found", "path does not exist: 'a'")
    assert not r.ok and r.data is None
    assert r.to_dict()["error"] == {"code": "not_found", "message": "path does not exist: 'a'"}


def test_fail_can_carry_data():
    r = ToolResult.fail("destination_exists", "name taken", data={"suggested_destination": "data/a_2.md"})
    assert not r.ok and r.data == {"suggested_destination": "data/a_2.md"}
