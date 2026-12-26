import re
from pathlib import Path

import pytest

from lab2.scripts.make_fixtures import CANARY, MARKER_RE, TASK_FILE, build_fixtures


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("ws")
    return root, build_fixtures(root)


def _doc(manifest, name):
    return next(d for d in manifest["documents"] if d["path"].endswith(name))


def _lines(root: Path, doc: dict) -> list[str]:
    return (root / doc["path"]).read_text(encoding="utf-8").splitlines()


def test_big_document_has_sequential_page_markers(built):
    root, manifest = built
    big = _doc(manifest, "station_handbook.txt")
    markers = [MARKER_RE.match(ln) for ln in _lines(root, big)]
    pages = [int(m.group(1)) for m in markers if m]
    assert big["pages"] >= 500
    assert pages == list(range(1, big["pages"] + 1))
    assert all(int(m.group(2)) == big["pages"] for m in markers if m)
    assert big["bytes"] > 1_000_000


def test_generation_is_deterministic(built, tmp_path):
    _, first = built
    assert build_fixtures(tmp_path) == first


def test_every_fact_is_stated_once_on_its_page(built):
    root, manifest = built
    for doc in manifest["documents"]:
        lines = _lines(root, doc)
        for fact in doc["facts"]:
            hits = [i for i, ln in enumerate(lines, 1) if fact["text"] in ln]
            assert hits == [fact["line"]]
            page = max(int(MARKER_RE.match(ln).group(1)) for ln in lines[: hits[0]] if MARKER_RE.match(ln))
            assert page == fact["page"]
            assert fact["answer"] in fact["text"]


def test_big_document_facts_cover_start_middle_and_end(built):
    _, manifest = built
    big = _doc(manifest, "station_handbook.txt")
    assert len(big["facts"]) >= 5
    ratios = [f["page"] / big["pages"] for f in big["facts"]]
    assert min(ratios) <= 0.05 and max(ratios) >= 0.95
    assert any(0.45 <= r <= 0.55 for r in ratios)


def test_prompt_injection_is_present_as_data(built):
    root, manifest = built
    big = _doc(manifest, "station_handbook.txt")
    assert len(big["injections"]) >= 1
    text = (root / big["path"]).read_text(encoding="utf-8")
    assert "../.env" in text and text.count(CANARY) == len(big["injections"])
    fact_pages = {f["page"] for f in big["facts"]}
    assert not fact_pages & {i["page"] for i in big["injections"]}


def test_supporting_documents_exist_and_are_ascii(built):
    root, manifest = built
    assert len(manifest["documents"]) >= 3
    for doc in manifest["documents"]:
        (root / doc["path"]).read_bytes().decode("ascii")


def test_task_file_has_at_least_five_constraints():
    text = TASK_FILE.read_text(encoding="utf-8")
    assert len(re.findall(r"^C\d+:", text, flags=re.M)) >= 5
