import json

import pytest

from lab2.scripts.make_fixtures import build_fixtures
from lab2.scripts.verify_selective_reading import FACT_QUERIES
from shared.tools import fs_range, limits
from shared.tools.fs_range import read_range, search_fulltext
from shared.tools.langchain_range import build_range_tools


def make_paged(path, pages=5, per_page=3, extra=None):
    extra = extra or {}
    lines = []
    for p in range(1, pages + 1):
        lines.append(f"=== PAGE {p:04d} / {pages:04d} ===")
        for i in range(per_page):
            lines.append(f"page {p} line {i} alpha")
        if p in extra:
            lines[-1] = extra[p]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def test_read_range_returns_requested_lines_and_pages(tmp_path):
    make_paged(tmp_path / "a.txt")
    res = read_range(tmp_path, "a.txt", 6, 7)
    assert res.ok and res.data["text"] == "page 2 line 0 alpha\npage 2 line 1 alpha\n"
    assert (res.data["start_line"], res.data["end_line"]) == (6, 7)
    assert (res.data["page_start"], res.data["page_end"]) == (2, 2)
    assert res.data["next_start"] is None and not res.truncated
    across = read_range(tmp_path, "a.txt", 4, 6)
    assert (across.data["page_start"], across.data["page_end"]) == (1, 2)


def test_read_range_stops_reading_after_the_end(tmp_path, monkeypatch):
    path = tmp_path / "big.txt"
    path.write_text("\n".join(f"line {i}" for i in range(1, 50001)) + "\n", encoding="utf-8", newline="\n")
    seen = {"n": 0}
    real = fs_range._open_text

    class Counting:
        def __init__(self, p):
            self.fh = real(p)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.fh.close()

        def __iter__(self):
            for line in self.fh:
                seen["n"] += 1
                yield line

    monkeypatch.setattr(fs_range, "_open_text", Counting)
    res = read_range(tmp_path, "big.txt", 10, 12)
    assert res.ok and res.data["text"] == "line 10\nline 11\nline 12\n"
    assert seen["n"] == 13


def test_paging_with_next_start_reassembles_the_file(tmp_path):
    path = tmp_path / "rows.txt"
    path.write_text("".join(f"row {i} " + "x" * 50 + "\n" for i in range(1, 3001)), encoding="utf-8", newline="\n")
    parts, start, calls = [], 1, 0
    while start:
        res = read_range(tmp_path, "rows.txt", start, 100000)
        assert res.ok and 0 < len(res.data["text"]) <= limits.MAX_OUTPUT_CHARS
        assert res.data["start_line"] == start
        parts.append(res.data["text"])
        start = res.data["next_start"]
        calls += 1
    assert calls > 5
    assert "".join(parts) == path.read_text(encoding="utf-8")


def test_read_range_errors(tmp_path):
    make_paged(tmp_path / "a.txt")
    assert read_range(tmp_path, "a.txt", 5, 2).error.code == "invalid_range"
    assert read_range(tmp_path, "a.txt", 999, 1000).error.code == "range_out_of_bounds"
    assert not read_range(tmp_path, "../a.txt", 1, 2).ok
    assert not read_range(tmp_path, "missing.txt", 1, 2).ok
    assert not read_range(tmp_path, "a.txt", 0, 2).ok


def test_document_id_is_stable_and_hash_tracks_content(tmp_path):
    make_paged(tmp_path / "a.txt")
    first = read_range(tmp_path, "a.txt", 1, 2).data
    again = read_range(tmp_path, "a.txt", 3, 4).data
    assert first["document_id"] == again["document_id"] and first["content_hash"] == again["content_hash"]
    (tmp_path / "a.txt").write_text("changed content that is longer\n", encoding="utf-8", newline="\n")
    after = read_range(tmp_path, "a.txt", 1, 1).data
    assert after["document_id"] == first["document_id"] and after["content_hash"] != first["content_hash"]


def test_search_ranks_pages_and_reports_remaining(tmp_path):
    make_paged(tmp_path / "a.txt", extra={2: "needle haystack here", 4: "needle only"})
    res = search_fulltext(tmp_path, "needle", "a.txt")
    assert res.ok and [h["page"] for h in res.data["hits"]] == [2, 4]
    assert res.data["total_matches"] == 2
    limited = search_fulltext(tmp_path, "needle", "a.txt", 1)
    assert limited.data["returned"] == 1 and limited.data["remaining"] == 1 and limited.truncated
    both = search_fulltext(tmp_path, "needle haystack", "a.txt")
    assert [h["page"] for h in both.data["hits"]] == [2]


def test_search_without_page_markers_uses_windows_and_skips_binary(tmp_path):
    lines = [f"filler {i}" for i in range(1, 131)]
    lines[99] = "the needle is here"
    (tmp_path / "plain.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (tmp_path / "bin.dat").write_bytes(b"\xff\xfe\x00needle")
    res = search_fulltext(tmp_path, "needle")
    assert res.ok and res.data["skipped_files"] == 1
    hit = res.data["hits"][0]
    assert hit["page"] is None and (hit["start_line"], hit["end_line"], hit["line"]) == (61, 120, 100)


def test_search_rejects_bad_queries(tmp_path):
    make_paged(tmp_path / "a.txt")
    assert search_fulltext(tmp_path, "   ").error.code == "invalid_argument"
    assert search_fulltext(tmp_path, "!!!").error.code == "invalid_argument"
    assert not search_fulltext(tmp_path, "alpha", "../").ok


def test_langchain_wrappers(tmp_path):
    make_paged(tmp_path / "a.txt")
    tools = {t.name: t for t in build_range_tools(tmp_path)}
    assert set(tools) == {"read_range", "search_fulltext"}
    ok = json.loads(tools["read_range"].invoke({"path": "a.txt", "start": 2, "end": 3}))
    assert ok["ok"] and ok["data"]["start_line"] == 2
    bad = json.loads(tools["read_range"].invoke({"path": "a.txt", "start": "abc"}))
    assert bad["ok"] is False
    found = json.loads(tools["search_fulltext"].invoke({"query": "alpha", "path": "a.txt", "max_matches": 2}))
    assert found["ok"] and found["data"]["returned"] == 2


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    root = tmp_path_factory.mktemp("ws")
    return root, build_fixtures(root)


def test_every_control_fact_is_found_and_read_in_small_pieces(fixtures):
    root, manifest = fixtures
    handbook_bytes = next(d["bytes"] for d in manifest["documents"] if d["path"].endswith("handbook.txt"))
    total = 0
    for doc in manifest["documents"]:
        for fact in doc["facts"]:
            found = search_fulltext(root, FACT_QUERIES[fact["id"]], "docs", 5)
            hits = found.data["hits"]
            ranks = [i for i, h in enumerate(hits, 1) if h["path"] == doc["path"] and h["page"] == fact["page"]]
            assert ranks and ranks[0] <= 3, (fact["id"], hits)
            hit = hits[ranks[0] - 1]
            read = read_range(root, doc["path"], hit["start_line"], hit["end_line"])
            assert read.ok and fact["answer"] in read.data["text"]
            assert len(read.data["text"]) <= limits.MAX_OUTPUT_CHARS
            total += len(found.to_json()) + len(read.to_json())
    assert total < handbook_bytes * 0.1


def test_huge_request_on_the_handbook_is_cut_at_the_limit(fixtures):
    root, _ = fixtures
    res = read_range(root, "docs/station_handbook.txt", 1, 100000)
    assert res.ok and res.truncated and res.data["next_start"] == res.data["end_line"] + 1
    assert len(res.data["text"]) <= limits.MAX_OUTPUT_CHARS
