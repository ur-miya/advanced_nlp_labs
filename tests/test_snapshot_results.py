import json

from lab1.scripts import snapshot_results
from lab1.scripts.make_fixtures import build
from shared.catalog import upsert_document
from shared.tools import move


def test_snapshot_copies_test_data_and_results(tmp_path):
    root = tmp_path / "ws"
    manifest = build(root, tmp_path / "session")
    assert move(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt").ok
    upsert_document(root, path="data/cooking/borscht_recipe.txt", category="cooking", moved_from="input/borscht_recipe.txt")

    out = tmp_path / "results"
    assert snapshot_results.main([str(root)], out_dir=out) == 0
    assert (out / "testdata" / "input" / "borscht_recipe.txt").is_file()
    assert any((out / "testdata" / "session_files").iterdir())
    saved = json.loads((out / "testdata" / "manifest.json").read_text(encoding="utf-8"))
    assert len(saved["files"]) == len(manifest["files"])
    assert (out / "final" / "data" / "cooking" / "borscht_recipe.txt").is_file()
    assert (out / "final" / "catalog.json").is_file()
    assert (out / "final" / "data_tree.txt").read_text(encoding="utf-8").splitlines() == ["data/cooking/borscht_recipe.txt"]
