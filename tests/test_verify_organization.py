import shutil
from pathlib import Path

from lab1.scripts import verify_organization
from lab1.scripts.make_fixtures import build
from shared.catalog import upsert_document
from shared.tools import move


def organize_all(root, manifest, skip=()):
    for entry in manifest["files"]:
        if entry["scope"] != "input" or entry["path"] in skip:
            continue
        topic = entry["topic"]
        category = "unsorted" if topic is None else (topic if isinstance(topic, str) else topic[0])
        src = f"input/{entry['path']}"
        dst = f"data/{category}/{Path(entry['path']).name}"
        assert move(root, src, dst).ok
        upsert_document(root, path=dst, category=category, moved_from=src)


def test_correct_organization_passes(tmp_path, capsys):
    root = tmp_path / "ws"
    manifest = build(root, tmp_path / "session")
    organize_all(root, manifest)
    assert verify_organization.main([str(root)], write_evidence=False) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "PASS" in out and "Resulting data structure" in out


def test_lost_file_and_missing_catalog_record_fail(tmp_path, capsys):
    root = tmp_path / "ws"
    manifest = build(root, tmp_path / "session")
    organize_all(root, manifest)
    next(p for p in (root / "data").rglob("borscht_recipe.txt")).unlink()
    assert verify_organization.main([str(root)], write_evidence=False) == 1
    out = capsys.readouterr().out
    assert "no file lost or changed | FAIL" in out and "borscht_recipe.txt" in out


def test_unprocessed_input_is_only_a_warning(tmp_path, capsys):
    root = tmp_path / "ws"
    manifest = build(root, tmp_path / "session")
    organize_all(root, manifest, skip=("packing_checklist.md",))
    code = verify_organization.main([str(root)], write_evidence=False)
    out = capsys.readouterr().out
    assert "input fully processed | WARN" in out and "catalog covers every file | FAIL" in out
    assert code == 1


def test_followup_flags(tmp_path, capsys):
    root, sess = tmp_path / "ws", tmp_path / "session"
    manifest = build(root, sess)
    organize_all(root, manifest)
    assert move(root, "data/cooking/sourdough_bread_guide.md", "data/baking/sourdough_bread_guide.md").ok
    upsert_document(root, path="data/baking/sourdough_bread_guide.md", category="baking",
                    moved_from="data/cooking/sourdough_bread_guide.md")
    for entry in manifest["files"]:
        if entry["scope"] == "input":
            continue
        name = Path(entry["path"]).name
        shutil.copy2(sess / entry["path"], root / "input" / name)
        topic = entry.get("topic")
        category = "unsorted" if topic is None else (topic if isinstance(topic, str) else topic[0])
        assert move(root, f"input/{name}", f"data/{category}/{name}").ok
        upsert_document(root, path=f"data/{category}/{name}", category=category, moved_from=f"input/{name}")

    base = [str(root), "--include-session"]
    assert verify_organization.main(base + ["--expect-folder", "sourdough_bread_guide.md=data/baking/"],
                                    write_evidence=False) == 0
    capsys.readouterr()
    assert verify_organization.main(base + ["--expect-folder", "sourdough_bread_guide.md=data/cooking/"],
                                    write_evidence=False) == 1
    assert "stored under data/cooking/ | FAIL" in capsys.readouterr().out
