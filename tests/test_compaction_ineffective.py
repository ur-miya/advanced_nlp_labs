from types import SimpleNamespace

from langchain_core.messages import HumanMessage

from shared.harness.compaction import CompactionMiddleware
from shared.harness.state import ArtifactRef


def _middleware(tmp_path, after_tokens):
    paused = []
    tracker = SimpleNamespace(config=SimpleNamespace(prompt_limit=1000), counter=SimpleNamespace(text=lambda s: 5))
    middleware = CompactionMiddleware(tracker=tracker, summarizer=None, archive_dir=tmp_path, on_pause=paused.append)
    counter = {"n": 0}

    def check(messages, can_compact):
        if can_compact:
            return SimpleNamespace(action="compact", reason="above_compaction_threshold",
                                   breakdown=SimpleNamespace(prompt_tokens=950))
        return SimpleNamespace(action="allow", reason="", breakdown=SimpleNamespace(prompt_tokens=after_tokens.pop(0)))

    def compact(messages):
        counter["n"] += 1
        ref = ArtifactRef(artifact_id=f"c{counter['n']}", path=str(tmp_path / f"c{counter['n']}.jsonl"))
        info = {"number": counter["n"], "summary": "s", "artifact": ref, "removed": 2, "kept": 1, "compaction_calls": 1}
        return [HumanMessage(content="context")], info

    middleware._check, middleware._compact = check, compact
    return middleware, paused


def _call(middleware):
    return middleware.before_model({"messages": [HumanMessage(content="task")]}, None)


def test_three_ineffective_compactions_in_a_row_pause_the_task(tmp_path):
    middleware, paused = _middleware(tmp_path, [800, 800, 800])
    assert "jump_to" not in _call(middleware)
    assert "jump_to" not in _call(middleware)
    result = _call(middleware)
    assert result["jump_to"] == "end"
    assert paused == ["compaction_ineffective"]


def test_an_effective_compaction_resets_the_count(tmp_path):
    middleware, paused = _middleware(tmp_path, [800, 800, 300, 800, 800])
    for _ in range(5):
        assert "jump_to" not in _call(middleware)
    assert paused == []
