import json

import pytest

from lab1.scripts.make_fixtures import build
from shared.tools.langchain_tools import build_tools

EXPECTED = {"cat", "head", "tail", "grep", "ls", "write", "move", "web_fetch"}


@pytest.fixture
def tools(tmp_path):
    root = tmp_path / "workspace"
    build(root, tmp_path / "session")
    return {t.name: t for t in build_tools(root)}


def call(tools, name, **args):
    out = tools[name].invoke(args)
    assert isinstance(out, str)
    return json.loads(out)


def test_all_eight_tools_exist(tools):
    assert set(tools) == EXPECTED


def test_descriptions_and_typed_arguments(tools):
    for name, tool in tools.items():
        assert len(tool.description) >= 60, name
        assert tool.args, name
        for arg, spec in tool.args.items():
            assert spec.get("description"), f"{name}.{arg} has no description"
            assert spec.get("type") or spec.get("anyOf") or spec.get("enum"), f"{name}.{arg} has no type"
    assert "enum" in tools["write"].args["mode"]


def test_tools_return_the_uniform_envelope(tools):
    r = call(tools, "ls", path="input")
    assert r["ok"] is True and r["error"] is None and r["data"]["total_entries"] == 15
    assert set(r) == {"ok", "data", "error", "truncated"}


def test_string_numbers_are_accepted_and_bad_values_become_observations(tools):
    assert call(tools, "head", path="input/long_report.md", n="3")["data"]["end_line"] == 3
    bad = call(tools, "head", path="input/long_report.md", n="abc")
    assert bad["ok"] is False and bad["error"]["code"] == "invalid_argument"
    zero = call(tools, "head", path="input/long_report.md", n=0)
    assert zero["error"]["code"] == "invalid_argument"
    missing = tools["cat"].invoke({})
    assert json.loads(missing)["error"]["code"] == "invalid_argument"
    bad_mode = call(tools, "write", path="data/x.md", content="x", mode="truncate")
    assert bad_mode["error"]["code"] == "invalid_argument"


def test_move_conflict_carries_a_suggestion(tools):
    assert call(tools, "move", source="input/team_a/notes.md", destination="data/notes.md")["ok"]
    r = call(tools, "move", source="input/team_b/notes.md", destination="data/notes.md")
    assert r["error"]["code"] == "destination_exists"
    assert r["data"]["suggested_destination"] == "data/notes_2.md"


def test_grep_write_cat_roundtrip(tools):
    assert call(tools, "write", path="data/notes/a.md", content="alpha\nbeta\n")["data"]["created"] is True
    r = call(tools, "grep", pattern="beta", path="data", recursive=True)
    assert r["data"]["matches"] == [{"path": "data/notes/a.md", "line": 2, "text": "beta"}]
    assert call(tools, "cat", path="data/notes/a.md")["data"]["text"] == "alpha\nbeta\n"


def test_web_fetch_wrapper_never_raises(tools):
    r = call(tools, "web_fetch", url="ftp://example.test/x")
    assert r["ok"] is False and r["error"]["code"] == "invalid_argument"
