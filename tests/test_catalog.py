import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

import shared.catalog as catalog_mod
from lab1.scripts.make_fixtures import build
from shared.catalog import (
    CatalogError, load_catalog, set_indexing_status, upsert_document, validate_catalog,
)
from shared.tools import move, write
from shared.tools.catalog_tool import build_all_tools, build_catalog_tools, catalog_upsert


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    manifest = build(root, tmp_path / "session")
    return root, manifest


def organize(root, src, dst, category, **kw):
    assert move(root, src, dst).ok
    return upsert_document(root, path=dst, category=category, moved_from=src, **kw)


def sha(manifest, path):
    return next(e["sha256"] for e in manifest["files"] if e["scope"] == "input" and e["path"] == path)


def test_empty_catalog_loads(ws):
    assert load_catalog(ws[0]).documents == []


def test_create_record(ws):
    root, manifest = ws
    out = organize(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt", "Cooking")
    rec = out.record
    assert out.action == "created" and str(uuid.UUID(rec["document_id"])) == rec["document_id"]
    assert rec["original_path"] == "input/borscht_recipe.txt"
    assert rec["current_path"] == "data/cooking/borscht_recipe.txt"
    assert (rec["title"], rec["category"], rec["indexing_status"]) == ("Borscht recipe", "cooking", "not_indexed")
    assert rec["content_hash"] == sha(manifest, "borscht_recipe.txt")
    assert [d.document_id for d in load_catalog(root).documents] == [rec["document_id"]]


def test_upsert_is_idempotent_and_deterministic(ws):
    root, _ = ws
    organize(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt", "cooking")
    first = (root / "catalog.json").read_bytes()
    again = upsert_document(root, path="data/cooking/borscht_recipe.txt", category="cooking",
                            moved_from="input/borscht_recipe.txt")
    assert again.action == "unchanged" and (root / "catalog.json").read_bytes() == first
    assert len(load_catalog(root).documents) == 1
    assert not (root / "catalog.json.lock").exists()


def test_document_id_survives_moves_and_status_becomes_pending_sync(ws):
    root, _ = ws
    created = organize(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt", "cooking")
    doc_id = created.record["document_id"]
    assert move(root, "data/cooking/borscht_recipe.txt", "data/food/borscht.txt").ok
    out = upsert_document(root, path="data/food/borscht.txt", category="cooking",
                          moved_from="data/cooking/borscht_recipe.txt")
    assert out.action == "updated" and out.record["document_id"] == doc_id
    assert out.record["original_path"] == "input/borscht_recipe.txt"
    assert out.record["indexing_status"] == "not_indexed"

    set_indexing_status(root, doc_id, "indexed")
    assert move(root, "data/food/borscht.txt", "data/cooking/borscht.txt").ok
    out = upsert_document(root, path="data/cooking/borscht.txt", category="cooking", moved_from="data/food/borscht.txt")
    assert out.record["indexing_status"] == "pending_sync" and out.record["document_id"] == doc_id
    assert len(load_catalog(root).documents) == 1


def test_content_change_updates_hash_and_marks_pending(ws):
    root, _ = ws
    out = organize(root, "input/borscht_recipe.txt", "data/cooking/b.txt", "cooking")
    set_indexing_status(root, out.record["document_id"], "indexed")
    assert write(root, "data/cooking/b.txt", "\nExtra line\n", mode="append").ok
    changed = upsert_document(root, path="data/cooking/b.txt", category="cooking")
    assert changed.action == "updated" and changed.record["content_hash"] != out.record["content_hash"]
    assert changed.record["indexing_status"] == "pending_sync"
    assert changed.record["document_id"] == out.record["document_id"]


def test_duplicate_content_and_equal_names_are_distinct_documents(ws):
    root, _ = ws
    a = organize(root, "input/knife_skills.txt", "data/cooking/knife_skills.txt", "cooking")
    b = organize(root, "input/copy_of_knife_skills.txt", "data/cooking/copy_of_knife_skills.txt", "cooking")
    assert a.same_content_as == [] and b.same_content_as == ["data/cooking/knife_skills.txt"]
    assert a.record["document_id"] != b.record["document_id"]
    n1 = organize(root, "input/team_a/notes.md", "data/machine_learning/notes.md", "machine_learning")
    n2 = organize(root, "input/team_b/notes.md", "data/cooking/notes.md", "cooking")
    assert n1.record["document_id"] != n2.record["document_id"]
    assert n1.record["title"] == "Team A notes"
    assert len(load_catalog(root).documents) == 4


def test_unicode_title_roundtrip(ws):
    root, _ = ws
    out = organize(root, "input/trip_to_kyoto_plan.md", "data/travel/trip.md", "travel")
    assert out.record["title"] == "Trip to Ky\u014dto: plan"
    assert "Ky\u014dto" in (root / "catalog.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("kwargs,code", [
    ({"path": "data/missing.md", "category": "x"}, "not_found"),
    ({"path": "input/borscht_recipe.txt", "category": "cooking"}, "path_not_in_data"),
    ({"path": "../x", "category": "x"}, "parent_traversal"),
    ({"path": "data/a.md", "category": ""}, "invalid_argument"),
    ({"path": "data/a.md", "category": "bad cat!!"}, "invalid_argument"),
    ({"path": "data/a.md", "category": "x" * 100}, "invalid_argument"),
    ({"path": "data/a.md", "category": 5}, "invalid_argument"),
    ({"path": "data/a.md", "category": "x", "title": ""}, "invalid_argument"),
    ({"path": "data/a.md", "category": "x", "title": "t" * 300}, "invalid_argument"),
    ({"path": "data/a.md", "category": "x", "moved_from": "../z"}, "parent_traversal"),
    ({"path": "data/a.md", "category": "x", "moved_from": "catalog.json"}, "invalid_argument"),
])
def test_upsert_errors(ws, kwargs, code):
    root, _ = ws
    write(root, "data/a.md", "# A\n")
    with pytest.raises((CatalogError, Exception)) as exc:
        upsert_document(root, **kwargs)
    assert exc.value.code == code
    assert not (root / "catalog.json").exists()


def test_directory_is_rejected(ws):
    root, _ = ws
    (root / "data" / "folder").mkdir(parents=True)
    with pytest.raises(CatalogError) as exc:
        upsert_document(root, path="data/folder", category="x")
    assert exc.value.code == "is_a_directory"


def test_corrupt_catalog_is_not_overwritten(ws):
    root, _ = ws
    write(root, "data/a.md", "# A\n")
    (root / "catalog.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(CatalogError) as exc:
        upsert_document(root, path="data/a.md", category="x")
    assert exc.value.code == "catalog_corrupt"
    assert (root / "catalog.json").read_text(encoding="utf-8") == "{not json"
    assert validate_catalog(root)[0]["code"] == "catalog_corrupt"


def test_invalid_records_are_rejected_on_load(ws):
    root, _ = ws
    bad = {"version": 1, "documents": [{"document_id": "123", "original_path": "input/a.md",
           "current_path": "data/a.md", "title": "t", "category": "x", "content_hash": "0" * 64}]}
    (root / "catalog.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(CatalogError) as exc:
        load_catalog(root)
    assert exc.value.code == "catalog_corrupt" and "document_id" in exc.value.message


def test_validate_catalog_detects_problems(ws):
    root, _ = ws
    organize(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt", "cooking")
    organize(root, "input/packing_checklist.md", "data/travel/packing.md", "travel")
    assert validate_catalog(root) == []

    write(root, "data/travel/packing.md", "tampered\n")
    os.remove(root / "data" / "cooking" / "borscht_recipe.txt")
    write(root, "data/travel/orphan.md", "x")
    write(root, "data/reports/topics.md", "x")
    codes = {(i["code"], i["path"]) for i in validate_catalog(root, ignore_prefixes=("data/reports/",))}
    assert codes == {
        ("hash_mismatch", "data/travel/packing.md"),
        ("missing_file", "data/cooking/borscht_recipe.txt"),
        ("orphan_file", "data/travel/orphan.md"),
    }


def test_category_folder_mismatch_is_a_warning(ws):
    root, _ = ws
    organize(root, "input/borscht_recipe.txt", "data/misc/borscht.txt", "cooking")
    issues = validate_catalog(root)
    assert [(i["severity"], i["code"]) for i in issues] == [("warning", "category_folder_mismatch")]


def test_concurrent_upserts_do_not_lose_records(ws):
    root, _ = ws
    for i in range(8):
        write(root, f"data/c/f{i}.md", f"# File {i}\n")
    with ThreadPoolExecutor(8) as pool:
        outcomes = list(pool.map(lambda i: upsert_document(root, path=f"data/c/f{i}.md", category="c"), range(8)))
    assert all(o.action == "created" for o in outcomes)
    assert len(load_catalog(root).documents) == 8
    assert validate_catalog(root) == [] and not (root / "catalog.json.lock").exists()


def test_stale_lock_is_removed_and_fresh_lock_times_out(ws, monkeypatch):
    root, _ = ws
    write(root, "data/a.md", "# A\n")
    lock = root / "catalog.json.lock"
    lock.write_text("123", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    assert upsert_document(root, path="data/a.md", category="x").action == "created"

    lock.write_text("123", encoding="utf-8")
    monkeypatch.setattr(catalog_mod, "LOCK_TIMEOUT", 0.1)
    with pytest.raises(CatalogError) as exc:
        upsert_document(root, path="data/a.md", category="x")
    assert exc.value.code == "catalog_locked"


def test_set_indexing_status_errors(ws):
    root, _ = ws
    out = organize(root, "input/borscht_recipe.txt", "data/cooking/b.txt", "cooking")
    assert set_indexing_status(root, out.record["document_id"], "indexed")["indexing_status"] == "indexed"
    with pytest.raises(CatalogError) as exc:
        set_indexing_status(root, out.record["document_id"], "done")
    assert exc.value.code == "invalid_argument"
    with pytest.raises(CatalogError) as exc:
        set_indexing_status(root, str(uuid.uuid4()), "indexed")
    assert exc.value.code == "not_found"


def test_tool_wrapper_returns_observations(ws):
    root, _ = ws
    assert move(root, "input/borscht_recipe.txt", "data/cooking/b.txt").ok
    r = catalog_upsert(root, "data/cooking/b.txt", "cooking", moved_from="input/borscht_recipe.txt")
    assert r.ok and r.data["action"] == "created" and r.data["same_content_as"] == []
    bad = catalog_upsert(root, "data/cooking/b.txt", "NOT OK!!")
    assert not bad.ok and bad.error.code == "invalid_argument"
    assert catalog_upsert(root, "input/empty.txt", "x").error.code == "path_not_in_data"


def test_langchain_catalog_tool(ws):
    root, _ = ws
    assert [t.name for t in build_catalog_tools(root)] == ["catalog_upsert"]
    tools = {t.name: t for t in build_all_tools(root)}
    assert len(tools) == 9 and "catalog_upsert" in tools
    assert move(root, "input/borscht_recipe.txt", "data/cooking/b.txt").ok
    out = json.loads(tools["catalog_upsert"].invoke(
        {"path": "data/cooking/b.txt", "category": "cooking", "moved_from": "input/borscht_recipe.txt"}))
    assert out["ok"] and out["data"]["document"]["original_path"] == "input/borscht_recipe.txt"
    bad = json.loads(tools["catalog_upsert"].invoke({"category": "cooking"}))
    assert bad["error"]["code"] == "invalid_argument"


def test_empty_file_stays_in_catalog_with_a_note(ws):
    root, manifest = ws
    out = organize(root, "input/empty.txt", "data/unsorted/empty.txt", "unsorted")
    assert out.action == "created" and out.record["note"] == "Empty file: nothing to index."
    assert out.record["content_hash"] == sha(manifest, "empty.txt")
    assert out.record["indexing_status"] == "not_indexed"
    assert validate_catalog(root) == []

    assert write(root, "data/unsorted/empty.txt", "now it has text\n").ok
    updated = upsert_document(root, path="data/unsorted/empty.txt", category="unsorted")
    assert updated.action == "updated" and updated.record["note"] is None


def test_custom_note_and_validation(ws):
    root, _ = ws
    out = organize(root, "input/meeting notes 2026.md", "data/machine_learning/meeting.md", "machine_learning",
                   note="Ambiguous: ML project or cooking project; filed under ML.")
    assert out.record["note"].startswith("Ambiguous")
    for bad in ("", "   ", 5, "n" * 300):
        with pytest.raises(CatalogError) as exc:
            upsert_document(root, path="data/machine_learning/meeting.md", category="machine_learning", note=bad)
        assert exc.value.code == "invalid_argument"


def test_note_is_omitted_from_json_when_empty(ws):
    root, _ = ws
    organize(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt", "cooking")
    saved = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    assert "note" not in saved["documents"][0]


def test_tool_accepts_note(ws):
    root, _ = ws
    assert move(root, "input/empty.txt", "data/unsorted/empty.txt").ok
    r = catalog_upsert(root, "data/unsorted/empty.txt", "unsorted", moved_from="input/empty.txt")
    assert r.ok and r.data["document"]["note"] == "Empty file: nothing to index."


def test_lock_retries_when_windows_denies_access(ws, monkeypatch):
    root, _ = ws
    write(root, "data/a.md", "# A\n")
    real_open, state = os.open, {"left": 2}

    def flaky_open(path, flags, *args, **kwargs):
        if str(path).endswith("catalog.json.lock") and state["left"] > 0:
            state["left"] -= 1
            raise PermissionError(13, "Access is denied")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", flaky_open)
    assert upsert_document(root, path="data/a.md", category="x").action == "created"
    assert state["left"] == 0


def test_save_retries_when_replace_is_denied(ws, monkeypatch):
    root, _ = ws
    write(root, "data/a.md", "# A\n")
    real_replace, state = os.replace, {"left": 2}

    def flaky_replace(src, dst):
        if str(dst).endswith("catalog.json") and state["left"] > 0:
            state["left"] -= 1
            raise PermissionError(13, "Access is denied")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky_replace)
    assert upsert_document(root, path="data/a.md", category="x").action == "created"
    assert state["left"] == 0 and validate_catalog(root) == []


def test_many_parallel_upserts_do_not_fail(ws):
    root, _ = ws
    for i in range(30):
        write(root, f"data/p/f{i}.md", f"# File {i}\n")
    with ThreadPoolExecutor(15) as pool:
        outcomes = list(pool.map(lambda i: upsert_document(root, path=f"data/p/f{i}.md", category="p"), range(30)))
    assert all(o.action == "created" for o in outcomes)
    assert len(load_catalog(root).documents) == 30 and validate_catalog(root) == []
