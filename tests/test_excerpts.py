import uuid
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch

from lab1.mcp_server import _run
from lab1.scripts.make_fixtures import build
from shared.catalog import load_catalog, upsert_document
from shared.config import get_settings
from shared.excerpts import ExcerptStore, make_excerpt_id
from shared.tools import move, write

BORSCHT = "data/cooking/borscht_recipe.txt"
REPORT = "data/machine_learning/long_report.md"


@pytest.fixture
def env(tmp_path):
    es = Elasticsearch(get_settings().es_url, request_timeout=10)
    try:
        alive = es.ping()
    except Exception:  # noqa: BLE001
        alive = False
    if not alive:
        pytest.skip("Elasticsearch is not running: docker compose -f infra/docker-compose.yml up -d elasticsearch")
    root = tmp_path / "workspace"
    build(root, tmp_path / "session")
    index = f"test_excerpts_{uuid.uuid4().hex[:10]}"
    yield ExcerptStore(es, root, index), root
    es.options(ignore_status=[404]).indices.delete(index=index)
    es.close()


def organize(root, src, dst, category):
    assert move(root, src, dst).ok
    return upsert_document(root, path=dst, category=category, moved_from=src).record


def lines_of(root, rel):
    return (Path(root) / rel).read_text(encoding="utf-8").splitlines()


def dead_store(store, root):
    return ExcerptStore(Elasticsearch("http://127.0.0.1:9", request_timeout=2, max_retries=0), root, store.index)


def test_deterministic_excerpt_ids():
    a = make_excerpt_id("d1", "h1", 1, 5)
    assert a == make_excerpt_id("d1", "h1", 1, 5)
    assert len({a, make_excerpt_id("d1", "h1", 1, 6), make_excerpt_id("d1", "h2", 1, 5), make_excerpt_id("d2", "h1", 1, 5)}) == 4


def test_upsert_stores_exact_text_and_marks_indexed(env):
    store, root = env
    rec = organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    lines = lines_of(root, BORSCHT)
    out = store.upsert([{"start_line": 1, "end_line": len(lines)}], path=BORSCHT)
    assert (out["created"], out["updated"], out["excerpts_for_document"], out["indexing_status"]) == (1, 0, 1, "indexed")
    hit = store.search("borscht")["hits"][0]
    assert hit["text"] == "\n".join(lines)
    assert (hit["document_id"], hit["current_path"], hit["start_line"], hit["end_line"]) == (
        rec["document_id"], BORSCHT, 1, len(lines))
    assert hit["excerpt_id"] == make_excerpt_id(rec["document_id"], rec["content_hash"], 1, len(lines))
    assert load_catalog(root).documents[0].indexing_status == "indexed"


def test_repeating_the_same_excerpts_creates_no_duplicates(env):
    store, root = env
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    first = store.upsert([{"start_line": 1, "end_line": 2}], document_id=load_catalog(root).documents[0].document_id)
    again = store.upsert([{"start_line": 1, "end_line": 2}], path=BORSCHT)
    assert (first["created"], again["created"], again["updated"]) == (1, 0, 1)
    assert again["excerpts_for_document"] == store.count() == 1
    assert first["excerpts"][0]["excerpt_id"] == again["excerpts"][0]["excerpt_id"]


def test_several_excerpts_summary_and_text_clipping(env):
    store, root = env
    organize(root, "input/long_report.md", REPORT, "machine_learning")
    lines = lines_of(root, REPORT)
    out = store.upsert(
        [{"start_line": 1, "end_line": 5, "summary": "opening of the training log"},
         {"start_line": 100, "end_line": 110},
         {"start_line": 1, "end_line": 100}],
        path=REPORT,
    )
    assert out["created"] == 3 and out["excerpts_for_document"] == 3
    by_summary = store.search("opening training log", limit=3)["hits"]
    assert by_summary[0]["start_line"] == 1 and by_summary[0]["end_line"] == 5
    assert by_summary[0]["text"] == "\n".join(lines[:5]) and by_summary[0]["summary"].startswith("opening")
    big = next(h for h in store.search("distributed training report", limit=10)["hits"] if h["end_line"] == 100)
    assert big["text_truncated"] is True and len(big["text"]) <= 1500


@pytest.mark.parametrize("ranges,code", [
    ([{"start_line": 1, "end_line": 10_000}], "range_out_of_bounds"),
    ([{"start_line": 5, "end_line": 2}], "range_out_of_bounds"),
    ([{"start_line": 0, "end_line": 2}], "range_out_of_bounds"),
    ([{"start_line": "a", "end_line": 2}], "invalid_argument"),
    ([{"start_line": 1, "end_line": 245}], "invalid_argument"),
    ([], "invalid_argument"),
    ("lines 1-3", "invalid_argument"),
    ([5], "invalid_argument"),
])
def test_invalid_ranges_write_nothing(env, ranges, code):
    store, root = env
    organize(root, "input/long_report.md", REPORT, "machine_learning")
    result = _run(lambda: store.upsert(ranges, path=REPORT))
    assert not result.ok and result.error.code == code
    assert store.count() == 0
    assert load_catalog(root).documents[0].indexing_status == "not_indexed"


def test_document_lookup_errors(env):
    store, root = env
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    ok = [{"start_line": 1, "end_line": 1}]
    assert _run(lambda: store.upsert(ok, path="data/none.md")).error.code == "not_in_catalog"
    assert _run(lambda: store.upsert(ok, document_id=str(uuid.uuid4()))).error.code == "not_in_catalog"
    assert _run(lambda: store.upsert(ok)).error.code == "invalid_argument"
    assert _run(lambda: store.upsert(ok, path=BORSCHT, document_id="x")).error.code == "invalid_argument"


def test_empty_file_is_not_indexed(env):
    store, root = env
    organize(root, "input/empty.txt", "data/unsorted/empty.txt", "unsorted")
    result = _run(lambda: store.upsert([{"start_line": 1, "end_line": 1}], path="data/unsorted/empty.txt"))
    assert result.error.code == "nothing_to_index" and store.count() == 0


def test_search_ranking_filters_and_limits(env):
    store, root = env
    gradient = "data/machine_learning/gradient_descent_basics.txt"
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    organize(root, "input/gradient_descent_basics.txt", gradient, "machine_learning")
    for rel in (BORSCHT, gradient):
        store.upsert([{"start_line": 1, "end_line": len(lines_of(root, rel))}], path=rel)
    top = store.search("gradient descent")["hits"][0]
    assert top["current_path"] == gradient
    assert store.search("borscht", category="machine_learning")["total"] == 0
    assert store.search("borscht", category="cooking")["returned"] == 1
    assert store.search("gradient", document_id=top["document_id"])["returned"] == 1
    both = store.search("recipe gradient", limit=1)
    assert both["total"] == 2 and both["returned"] == 1
    assert store.search("zzzznotaword")["total"] == 0
    missing = ExcerptStore(store.es, root, f"missing_{uuid.uuid4().hex[:8]}")
    assert missing.search("anything")["total"] == 0 and missing.count() == 0


@pytest.mark.parametrize("kwargs", [
    {"query": ""}, {"query": "   "}, {"query": 5}, {"query": "x" * 501},
    {"query": "x", "limit": 0}, {"query": "x", "limit": 21}, {"query": "x", "limit": "5"}, {"query": "x", "limit": True},
])
def test_search_argument_validation(env, kwargs):
    store, _ = env
    assert _run(lambda: store.search(**kwargs)).error.code == "invalid_argument"


def test_changed_file_requires_recataloging(env):
    store, root = env
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    assert write(root, BORSCHT, "\nExtra line about beets\n", mode="append").ok
    ranges = [{"start_line": 1, "end_line": 1}]
    assert _run(lambda: store.upsert(ranges, path=BORSCHT)).error.code == "stale_catalog"
    assert store.count() == 0
    upsert_document(root, path=BORSCHT, category="cooking")
    assert _run(lambda: store.upsert(ranges, path=BORSCHT)).ok


def test_move_then_sync_updates_every_excerpt(env):
    store, root = env
    rec = organize(root, "input/long_report.md", REPORT, "machine_learning")
    store.upsert([{"start_line": 1, "end_line": 5}, {"start_line": 10, "end_line": 12}], path=REPORT)
    assert move(root, REPORT, "data/reports/long_report.md").ok
    moved = upsert_document(root, path="data/reports/long_report.md", category="reports", moved_from=REPORT)
    assert moved.record["indexing_status"] == "pending_sync" and moved.record["document_id"] == rec["document_id"]

    out = store.sync_document(path="data/reports/long_report.md")
    assert (out["updated"], out["stale_excerpts"], out["indexing_status"]) == (2, 0, "indexed")
    hits = store.search("distributed training", limit=10)["hits"]
    assert len(hits) == 2
    assert all(h["current_path"] == "data/reports/long_report.md" and h["category"] == "reports"
               and h["document_id"] == rec["document_id"] for h in hits)
    assert store.count(document_id=rec["document_id"]) == 2
    assert load_catalog(root).documents[0].indexing_status == "indexed"


def test_sync_keeps_pending_when_excerpts_are_stale(env):
    store, root = env
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    store.upsert([{"start_line": 1, "end_line": 1}], path=BORSCHT)
    assert write(root, BORSCHT, "\nExtra line about beets\n", mode="append").ok
    upsert_document(root, path=BORSCHT, category="cooking")
    assert load_catalog(root).documents[0].indexing_status == "pending_sync"
    out = store.sync_document(path=BORSCHT)
    assert out["stale_excerpts"] == 1 and out["indexing_status"] == "pending_sync"


def test_unreachable_elasticsearch_marks_failed_and_retry_succeeds(env):
    store, root = env
    organize(root, "input/borscht_recipe.txt", BORSCHT, "cooking")
    dead = dead_store(store, root)
    ranges = [{"start_line": 1, "end_line": 1}]
    result = _run(lambda: dead.upsert(ranges, path=BORSCHT))
    assert result.error.code == "es_unavailable" and "nothing was marked" in result.error.message
    assert load_catalog(root).documents[0].indexing_status == "failed"
    assert _run(lambda: dead.search("borscht")).error.code == "es_unavailable"
    assert _run(lambda: dead.sync_document(path=BORSCHT)).error.code == "es_unavailable"
    retry = store.upsert(ranges, path=BORSCHT)
    assert retry["indexing_status"] == "indexed" and store.count() == 1


def test_failed_sync_keeps_pending_sync_and_retry_fixes_the_path(env):
    store, root = env
    organize(root, "input/long_report.md", REPORT, "machine_learning")
    store.upsert([{"start_line": 1, "end_line": 5}], path=REPORT)
    assert move(root, REPORT, "data/reports/long_report.md").ok
    upsert_document(root, path="data/reports/long_report.md", category="reports", moved_from=REPORT)
    failed = _run(lambda: dead_store(store, root).sync_document(path="data/reports/long_report.md"))
    assert failed.error.code == "es_unavailable"
    assert load_catalog(root).documents[0].indexing_status == "pending_sync"
    assert store.search("training")["hits"][0]["current_path"] == REPORT
    fixed = store.sync_document(path="data/reports/long_report.md")
    assert fixed["indexing_status"] == "indexed"
    assert store.search("training")["hits"][0]["current_path"] == "data/reports/long_report.md"


def test_english_analysis_matches_stems_and_ignores_stopwords(env):
    store, root = env
    organize(root, "input/sourdough_bread_guide.md", "data/cooking/sourdough_bread_guide.md", "cooking")
    organize(root, "input/team_b/notes.md", "data/cooking/team_b_notes.md", "cooking")
    store.upsert([{"start_line": 5, "end_line": 10}], path="data/cooking/sourdough_bread_guide.md")
    store.upsert([{"start_line": 1, "end_line": len(lines_of(root, "data/cooking/team_b_notes.md"))}],
                 path="data/cooking/team_b_notes.md")
    hits = store.search("feeding a starters")["hits"]
    assert hits and hits[0]["current_path"] == "data/cooking/sourdough_bread_guide.md"
    assert store.search("the")["total"] == 0 and store.search("a of the")["total"] == 0
