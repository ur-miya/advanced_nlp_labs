import json

import pytest

from lab1.cli import main
from lab1.scripts.make_fixtures import build
from tests.fakes import ScriptedChatModel, ai


@pytest.fixture
def dirs(tmp_path):
    root, sess = tmp_path / "ws", tmp_path / "sess"
    build(root, sess)
    return root, sess, tmp_path / "traces"


def cli_args(dirs, *extra):
    root, sess, traces = dirs
    return ["--workspace", str(root), "--session-dir", str(sess), "--trace-dir", str(traces), "--no-mcp", *extra]


def trace_events(dirs):
    files = list(dirs[2].glob("*.jsonl"))
    assert len(files) == 1
    return [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]


def test_script_mode_with_manual_add_and_exit(dirs, tmp_path, capsys):
    root, sess, _ = dirs
    script = tmp_path / "turns.txt"
    script.write_text("# comment\nlist the input folder\n!add *\nwhat is new?\nexit\nthis line is never read\n",
                      encoding="utf-8")
    llm = ScriptedChatModel(script=[ai("first answer"), ai("second answer")])
    assert main(cli_args(dirs, "--script", str(script)), llm=llm) == 0
    out = capsys.readouterr().out
    assert "agent> first answer" in out and "agent> second answer" in out and "never read" not in out
    assert len(llm.calls) == 2

    names = sorted(p.name for p in sess.iterdir() if p.is_file())
    assert names and all((root / "input" / name).is_file() for name in names)
    events = trace_events(dirs)
    assert next(e for e in events if e["type"] == "manual_add")["files"] == names
    assert sum(e["type"] == "user_message" for e in events) == 2
    assert events[0]["type"] == "session_start" and events[-1]["type"] == "session_end"
    assert len(next(e for e in events if e["type"] == "session_start")["tools"]) == 10


def test_interactive_mode_and_exit_command(dirs, monkeypatch, capsys):
    answers = iter(["hello", "/exit", "never asked"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    llm = ScriptedChatModel(script=[ai("hi there")])
    assert main(cli_args(dirs), llm=llm) == 0
    assert "agent> hi there" in capsys.readouterr().out and len(llm.calls) == 1


def test_service_commands_do_not_call_the_model(dirs, tmp_path, capsys):
    script = tmp_path / "turns.txt"
    script.write_text("/help\n/graph\n/trace\nquit\n", encoding="utf-8")
    llm = ScriptedChatModel(script=[ai("unused")])
    assert main(cli_args(dirs, "--script", str(script)), llm=llm) == 0
    out = capsys.readouterr().out
    assert "Commands:" in out and "model" in out and "tools" in out and ".jsonl" in out
    assert llm.calls == []


def test_llm_error_is_reported_and_session_continues(dirs, tmp_path, capsys):
    script = tmp_path / "turns.txt"
    script.write_text("hello\nhello again\nexit\n", encoding="utf-8")
    llm = ScriptedChatModel(script=[RuntimeError("boom"), ai("back")])
    assert main(cli_args(dirs, "--script", str(script)), llm=llm) == 0
    out = capsys.readouterr().out
    assert "agent> (error: RuntimeError: boom)" in out and "agent> back" in out


def test_missing_api_key_is_a_clear_error(dirs, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "")
    assert main(cli_args(dirs)) == 2
    assert "LLM_API_KEY" in capsys.readouterr().err


def test_several_script_files_share_one_session(dirs, tmp_path, capsys):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text("# first file\nhello\n", encoding="utf-8")
    second.write_text("and now the follow-up\n", encoding="utf-8")
    llm = ScriptedChatModel(script=[ai("one"), ai("two")])
    assert main(cli_args(dirs, "--script", str(first), str(second)), llm=llm) == 0
    assert [m.type for m in llm.calls[-1]] == ["system", "human", "ai", "human"]
    out = capsys.readouterr().out
    assert "agent> one" in out and "agent> two" in out and out.rstrip().endswith("Bye.")


def test_cli_exposes_mcp_tools_to_the_agent(dirs, tmp_path, monkeypatch, capsys):
    import uuid

    from elasticsearch import Elasticsearch

    from shared.config import get_settings
    from tests.fakes import ai_tools

    es = Elasticsearch(get_settings().es_url, request_timeout=5)
    try:
        alive = es.ping()
    except Exception:  # noqa: BLE001
        alive = False
    if not alive:
        pytest.skip("Elasticsearch is not running: docker compose -f infra/docker-compose.yml up -d elasticsearch")
    index = f"test_cli_{uuid.uuid4().hex[:10]}"
    monkeypatch.setenv("ES_INDEX", index)
    root, sess, traces = dirs
    script = tmp_path / "turns.txt"
    script.write_text("how many excerpts are stored?\n", encoding="utf-8")
    llm = ScriptedChatModel(script=[ai_tools(("count_excerpts", {})), ai("none yet")])
    argv = ["--workspace", str(root), "--session-dir", str(sess), "--trace-dir", str(traces), "--script", str(script)]
    try:
        assert main(argv, llm=llm) == 0
    finally:
        es.options(ignore_status=[404]).indices.delete(index=index)
        es.close()
    out = capsys.readouterr().out
    assert "[tool] count_excerpts()" in out and "<- count_excerpts: ok" in out and "agent> none yet" in out
    start = next(e for e in trace_events(dirs) if e["type"] == "session_start")
    assert len(start["tools"]) == 14 and "upsert_excerpts" in start["tools"]


def test_es_directives_call_the_control_helper(dirs, tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr("lab1.cli._es_control", lambda action, settings: calls.append(action))
    script = tmp_path / "turns.txt"
    script.write_text("!es stop\n!es start\n!es restart\n!es\n", encoding="utf-8")
    llm = ScriptedChatModel(script=[ai("unused")])
    assert main(cli_args(dirs, "--script", str(script)), llm=llm) == 0
    out = capsys.readouterr().out
    assert calls == ["stop", "start"] and out.count("usage: !es stop|start") == 2 and llm.calls == []
    assert [e["action"] for e in trace_events(dirs) if e["type"] == "es_control"] == ["stop", "start"]
