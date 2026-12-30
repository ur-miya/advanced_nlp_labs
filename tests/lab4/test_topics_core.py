from lab4.topics_core import (REPORTS_DIR, TopicStore, freeze_corpus, render_report, report_rel_path, run_key_for,
                              split_parts, publish_report, closing, apply_merge, attach_evidence, build_merge_request, 
                              build_part_request, flatten_drafts, parse_part_answer, make_card)
from shared.catalog import upsert_document


def _docs(n):
    return [{"document_id": f"d{i:02d}", "path": f"f{i % 3}/doc{i:02d}.md", "title": f"T{i}", "folder": f"f{i % 3}",
             "content_hash": "h", "fragments": 2} for i in range(n)]


class FakeEs:
    def __init__(self, rows, page=3):
        self.rows, self.page, self.queries = rows, page, []

    def search(self, **kw):
        self.queries.append(kw)
        banned = [m["prefix"]["path"] for m in kw["query"]["bool"]["must_not"]]
        rows = sorted((r for r in self.rows if not any(r["path"].startswith(b) for b in banned)), key=lambda r: r["path"])
        if kw.get("search_after"):
            rows = [r for r in rows if r["path"] > kw["search_after"][0]]
        rows = rows[:min(kw["size"], self.page)]
        return {"hits": {"hits": [{"_source": r, "sort": [r["path"]]} for r in rows]}}


def test_freeze_excludes_reports_and_paginates():
    rows = _docs(7) + [{"document_id": "r1", "path": f"{REPORTS_DIR}/topics_x.md", "fragments": 1}]
    es = FakeEs(rows)
    docs = freeze_corpus(es)
    assert len(docs) == 7 and all(not d["path"].startswith(REPORTS_DIR) for d in docs)
    assert [d["path"] for d in docs] == sorted(d["path"] for d in docs)
    assert len(es.queries) >= 3


def test_split_parts_covers_every_document_once():
    parts = split_parts(_docs(13), 6)
    assert [len(p) for p in parts] == [6, 6, 1]
    assert sorted(i for p in parts for i in p) == [f"d{i:02d}" for i in range(13)]


def test_freeze_happens_once_per_run(tmp_path):
    store, calls = TopicStore(tmp_path), []

    def loader():
        calls.append(1)
        return _docs(3 + len(calls))

    first = store.freeze("k1", "wf", loader)
    second = store.freeze("k1", "wf", loader)
    assert len(calls) == 1 and first == second and len(second["documents"]) == 4


def test_bind_part_is_idempotent_and_part_result_persists(tmp_path):
    store = TopicStore(tmp_path)
    assert store.bind_part("k1", 0, "task-a") == "task-a"
    assert store.bind_part("k1", 0, "task-b") == "task-a"
    store.save_part("k1", 0, {"status": "done", "topics": []})
    assert store.load_part("k1", 0)["status"] == "done" and store.load_part("k1", 1) is None


def test_run_key_is_stable_and_filename_safe():
    k = run_key_for("topics-schedule-2026-12-29T18:46:55Z")
    assert k == run_key_for("topics-schedule-2026-12-29T18:46:55Z") and ":" not in k
    assert report_rel_path(k) == f"{REPORTS_DIR}/topics_{k}.md"
    assert run_key_for("a b") != run_key_for("a-b")


def test_render_marks_partial_and_is_deterministic(tmp_path):
    scope = TopicStore(tmp_path).freeze("k1", "wf", lambda: _docs(4))
    topic = {"title": "Agents", "description": "Agent loops.", "documents": [{"document_id": "d00"}],
             "evidence": [{"document_id": "d00", "fragment_id": "fr1", "start_line": 1, "end_line": 3, "quote": "a\nb"}]}
    text = render_report(scope, [topic], failed_parts=[1])
    assert "Status: PARTIAL" in text and "1 of 4 documents" in text and "## Not covered" in text
    assert "part 1: analysis failed" in text and "](../f0/doc00.md)" in text
    assert text == render_report(scope, [topic], failed_parts=[1])
    full = render_report(scope, [{**topic, "documents": [{"document_id": d["document_id"]} for d in scope["documents"]]}], [])
    assert "Status: complete" in full and "## Not covered" not in full

def _publish(tmp_path, store, key, topics, failed=()):
    scope = store.freeze(key, f"wf-{key}", lambda: _docs(4))
    calls = []

    def index_fn(path, title, description, summary):
        calls.append(path)
        assert 10 <= len(description) <= 300 and 20 <= len(summary) <= 800
        return {"indexing_status": "indexed"}

    out = publish_report(tmp_path / "ws", store, scope, topics, list(failed), upsert_fn=upsert_document, index_fn=index_fn)
    return out, calls


def test_publish_registers_report_latest_history_and_is_idempotent(tmp_path):
    store = TopicStore(tmp_path / "st")
    topic = {"title": "Agents", "description": "d", "documents": [{"document_id": "d00"}], "evidence": []}
    first, calls = _publish(tmp_path, store, "k1", [topic])
    second, _ = _publish(tmp_path, store, "k1", [topic])
    assert first["report"]["action"] == "created" and second["report"]["action"] == "unchanged"
    assert first["report"]["document_id"] == second["report"]["document_id"]
    assert sorted(calls) == sorted(["data/_reports/topics_k1.md", "data/_reports/latest.md", "data/_reports/history.md"])
    assert first["status"] == "partial" and first["covered"] == 1
    assert (tmp_path / "ws" / "data" / "_reports" / "topics_k1.md").is_file()
    assert len(store.history()) == 1


def test_latest_pointer_never_regresses_when_an_old_run_is_republished(tmp_path):
    store = TopicStore(tmp_path / "st")
    _publish(tmp_path, store, "old", [])
    _publish(tmp_path, store, "new", [])
    with closing(store._conn()) as c:
        c.execute("UPDATE runs SET frozen_at = CASE run_key WHEN 'old' THEN 100 ELSE 200 END")
        c.commit()
    _publish(tmp_path, store, "old", [])
    data = tmp_path / "ws" / "data" / "_reports"
    assert "`new`" in (data / "latest.md").read_text("utf-8")
    history = (data / "history.md").read_text("utf-8")
    assert history.index("new") < history.index("old")

def test_part_request_lists_exactly_the_part_documents(tmp_path):
    scope = TopicStore(tmp_path).freeze("k1", "wf", lambda: _docs(8), part_size=6)
    text = build_part_request(scope, 1)
    assert "part 2 of 2" in text and "d06" in text and "d07" in text and "d00" not in text


def test_parse_part_answer_accepts_prose_and_fences_and_drops_unknown_ids():
    ids = ["d00", "d01", "d02"]
    answer = ('Here you go:\n```json\n{"topics": [{"title": "A", "description": "x", "documents": ["d00", "zzz", "d01"]},'
              ' {"title": "B", "documents": ["d01"]}], "unreadable": []}\n```')
    got = parse_part_answer(answer, ids)
    assert [t["documents"] for t in got["topics"]] == [["d00", "d01"]]
    assert got["unassigned"] == ["d02"] and "1 documents" in got["problem"]
    bad = parse_part_answer("no json here", ids)
    assert bad["topics"] == [] and bad["unassigned"] == ids and bad["problem"]


def test_attach_evidence_keeps_only_matching_documents_with_valid_lines():
    topics = [{"title": "A", "description": "", "documents": ["d00"]}]
    ev = [{"document_id": "d00", "fragment_id": "f1", "start_line": 2, "end_line": 4, "quote": "q"},
          {"document_id": "d09", "fragment_id": "f2", "start_line": 1, "end_line": 2},
          {"document_id": "d00", "fragment_id": "", "start_line": 1, "end_line": 2}]
    assert [e["fragment_id"] for e in attach_evidence(topics, ev)[0]["evidence"]] == ["f1"]


def test_merge_groups_drafts_keeps_leftovers_and_ignores_invented_ids():
    parts = {0: [{"title": "Docker", "description": "d", "documents": ["d00"], "evidence": []},
                 {"title": "Soups", "description": "s", "documents": ["d01"], "evidence": []}],
             1: [{"title": "Containers", "description": "c", "documents": ["d02"], "evidence": []}]}
    flat = flatten_drafts(parts)
    assert [t["id"] for t in flat] == ["p00t0", "p00t1", "p01t0"]
    answer = '{"topics": [{"title": "Containers", "description": "x", "members": ["p00t0", "p01t0", "p99t9"]}]}'
    topics, problem = apply_merge(flat, answer)
    assert problem is None and [t["title"] for t in topics] == ["Containers", "Soups"]
    assert [d["document_id"] for d in topics[0]["documents"]] == ["d00", "d02"]
    assert "p00t0" in build_merge_request(flat)


def test_merge_falls_back_to_identical_titles_when_answer_is_broken():
    flat = flatten_drafts({0: [{"title": "Docker", "description": "", "documents": ["d00"], "evidence": []}],
                           1: [{"title": "docker", "description": "", "documents": ["d01"], "evidence": []},
                               {"title": "Soups", "description": "", "documents": ["d02"], "evidence": []}]})
    topics, problem = apply_merge(flat, "oops")
    assert problem and len(topics) == 2 and len(topics[0]["documents"]) == 2

def test_attach_evidence_reads_harness_evidence_items():
    topics = [{"title": "A", "description": "", "documents": ["d00"]}]
    ev = [{"claim": "Guardrails stop runs.", "source": "d00", "locator": "6bb3cc9f:6-6"}]
    assert attach_evidence(topics, ev)[0]["evidence"][0] == {
        "document_id": "d00", "fragment_id": "6bb3cc9f", "start_line": 6, "end_line": 6, "quote": "Guardrails stop runs."}


def test_part_request_embeds_l1_cards_with_fragment_ids(tmp_path):
    scope = TopicStore(tmp_path).freeze("k1", "wf", lambda: _docs(2), part_size=6)
    card = make_card({"document_id": "d00", "path": "f0/doc00.md", "title": "T0", "description": "desc",
                      "summary": "sum", "toc": [{"fragment_id": "frag-1", "title": "Overview", "start_line": 5,
                                                 "end_line": 12, "section_idx": 1}]})
    text = build_part_request(scope, 0, {"d00": card})
    assert "frag-1 | Overview | lines 5-12" in text and "Summary: sum" in text
    assert "d01" in text and "L1 card unavailable" in text
    