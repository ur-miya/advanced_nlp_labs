import hashlib
import json
from types import SimpleNamespace

from lab4 import ingest_core as C
from shared.harness.state import TaskStatus


def _ws(tmp_path, docs=()):
    ws = tmp_path / "ws"
    (ws / "input").mkdir(parents=True)
    (ws / "data" / "topic").mkdir(parents=True)
    (ws / "catalog.json").write_text(json.dumps({"documents": list(docs)}), encoding="utf-8")
    return ws


def _entry(text, status, path="data/topic/a.md"):
    h = hashlib.sha256(text.encode()).hexdigest()
    return {"content_hash": f"sha256:{h}", "document_id": f"d-{h[:6]}", "indexing_status": status, "current_path": path}


def _fake_run(ws, calls):
    def run(rt, goal, check, **kw):
        calls.append(kw)
        box = json.loads((ws / "catalog.json").read_text(encoding="utf-8"))
        for f in sorted((ws / "input").iterdir()):
            f.rename(ws / "data" / "topic" / f.name)
            box["documents"].append(_entry(f.read_text(encoding="utf-8") if False else
                                           (ws / "data" / "topic" / f.name).read_text(encoding="utf-8"),
                                           "indexed", f"data/topic/{f.name}"))
        (ws / "catalog.json").write_text(json.dumps(box), encoding="utf-8")
        return SimpleNamespace(status=SimpleNamespace(value="completed"), status_reason="ok", task_id="t1")
    return run


def test_duplicate_in_batch_and_known_file(tmp_path, monkeypatch):
    ws = _ws(tmp_path, [_entry("known", "indexed", "data/topic/k.md")])
    src = tmp_path / "src"
    src.mkdir()
    for name, text in [("a.md", "new text"), ("b.md", "new text"), ("c.md", "known")]:
        (src / name).write_text(text, encoding="utf-8")
    calls = []
    monkeypatch.setattr(C, "run_task_resumable", _fake_run(ws, calls))
    monkeypatch.setattr(C, "verify_paths", lambda rt, paths: [])
    res = C.ingest_batch(SimpleNamespace(workspace=ws), sorted(src.iterdir()), log=lambda m: None)
    assert res.ok and res.skipped == ["b.md"]
    assert sorted(res.new_paths) == ["data/topic/a.md", "data/topic/k.md"]
    assert len(calls) == 1


def test_repeat_is_noop(tmp_path, monkeypatch):
    ws = _ws(tmp_path, [_entry("known", "indexed", "data/topic/k.md")])
    src = tmp_path / "src"
    src.mkdir()
    (src / "c.md").write_text("known", encoding="utf-8")
    calls = []
    monkeypatch.setattr(C, "run_task_resumable", _fake_run(ws, calls))
    res = C.ingest_batch(SimpleNamespace(workspace=ws), [src / "c.md"], log=lambda m: None)
    assert res.status == "nothing_to_ingest" and not calls and (ws / "input").exists()


def test_half_registered_needs_resume_then_resumes(tmp_path, monkeypatch):
    ws = _ws(tmp_path, [_entry("half", "not_indexed", "data/topic/h.md")])
    src = tmp_path / "src"
    src.mkdir()
    (src / "h.md").write_text("half", encoding="utf-8")
    calls = []
    monkeypatch.setattr(C, "run_task_resumable", _fake_run(ws, calls))
    monkeypatch.setattr(C, "verify_paths", lambda rt, paths: [])
    rt = SimpleNamespace(workspace=ws)
    assert C.ingest_batch(rt, [src / "h.md"], log=lambda m: None).status == "needs_resume"
    assert not calls
    res = C.ingest_batch(rt, [src / "h.md"], resume_id="t1", log=lambda m: None)
    assert res.status == "completed" and calls[0]["resume_id"] == "t1"
    assert list((ws / "input").iterdir()) == []

def _rt(tmp_path, next_nodes):
    paused = SimpleNamespace(task_id="t1", thread_id="th1", status=TaskStatus.PAUSED)
    queued = SimpleNamespace(task_id="t1", thread_id="th1", status=TaskStatus.QUEUED)
    store = SimpleNamespace(get=lambda i: paused, update=lambda i, fn: queued, create=lambda g: queued)
    agent = SimpleNamespace(get_state=lambda cfg: SimpleNamespace(next=next_nodes, values={"messages": ["m"]}))
    return SimpleNamespace(store=store, state_dir=tmp_path, tracer=None, make_agent=lambda tid: (agent, None, None))


def _capture(monkeypatch):
    seen = {}
    monkeypatch.setattr(C, "run_task", lambda agent, store, tid, text, **kw: seen.update(text=text) or "ok")
    return seen


def test_resume_after_final_answer_sends_continue_message(tmp_path, monkeypatch):
    seen = _capture(monkeypatch)
    C.run_task_resumable(_rt(tmp_path, ()), "goal", lambda: "2 documents are not indexed yet", resume_id="t1")
    assert "2 documents are not indexed yet" in seen["text"]


def test_resume_from_checkpoint_sends_no_message(tmp_path, monkeypatch):
    seen = _capture(monkeypatch)
    C.run_task_resumable(_rt(tmp_path, ("tools",)), "goal", lambda: "1 documents are not indexed yet", resume_id="t1")
    assert seen["text"] is None


def test_resume_when_check_passes_sends_no_message(tmp_path, monkeypatch):
    seen = _capture(monkeypatch)
    C.run_task_resumable(_rt(tmp_path, ()), "goal", lambda: None, resume_id="t1")
    assert seen["text"] is None


def test_new_task_uses_goal(tmp_path, monkeypatch):
    seen = _capture(monkeypatch)
    C.run_task_resumable(_rt(tmp_path, ()), "my goal", lambda: None)
    assert seen["text"] == "my goal"

def test_resume_with_empty_checkpoint_starts_from_the_goal(tmp_path, monkeypatch):
    seen = _capture(monkeypatch)
    rt = _rt(tmp_path, ())
    empty = SimpleNamespace(get_state=lambda cfg: SimpleNamespace(next=(), values={}))
    rt.make_agent = lambda tid: (empty, None, None)
    C.run_task_resumable(rt, "goal", lambda: "x", resume_id="t1")
    assert seen["text"] == "goal"