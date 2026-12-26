import hashlib
import os

import pytest

import shared.tools.fs_write as fs_write
from lab1.scripts.make_fixtures import build
from shared.tools import cat, limits, move, write


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    manifest = build(root, tmp_path / "session")
    return root, manifest


def _manifest_sha(manifest, path):
    return next(e["sha256"] for e in manifest["files"] if e["scope"] == "input" and e["path"] == path)


def _symlink(link, target, is_dir):
    try:
        link.symlink_to(target, target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")


# ---------------------------------------------------------------- write

def test_write_creates_parents_and_reports(ws, tmp_path):
    root, _ = ws
    r = write(root, "data/ml/notes.md", "hello\n")
    assert r.ok and r.data["created"] is True
    assert (r.data["bytes_written"], r.data["size_bytes"]) == (6, 6)
    assert (root / "data" / "ml" / "notes.md").read_bytes() == b"hello\n"
    assert r.data["sha256"] == hashlib.sha256(b"hello\n").hexdigest()
    assert cat(root, "data/ml/notes.md").data["text"] == "hello\n"
    assert tmp_path.name not in r.to_json()


def test_overwrite_and_append(ws):
    root, _ = ws
    write(root, "data/a.md", "one\n")
    r = write(root, "data/a.md", "two\n")
    assert r.data["created"] is False and (root / "data" / "a.md").read_bytes() == b"two\n"
    r = write(root, "data/a.md", "three\n", mode="Append")
    assert r.ok and (root / "data" / "a.md").read_bytes() == b"two\nthree\n" and r.data["size_bytes"] == 10
    assert write(root, "data/new.md", "x", mode="append").data["created"] is True


def test_bytes_are_written_without_newline_translation(ws):
    root, _ = ws
    text = "caf\u00e9 \u2014 line\nsecond\r\nthird\n"
    write(root, "data/u.md", text)
    assert (root / "data" / "u.md").read_bytes() == text.encode("utf-8")


def test_no_temp_files_left_after_overwrite(ws):
    root, _ = ws
    write(root, "data/a.md", "one")
    write(root, "data/a.md", "two")
    assert [p.name for p in (root / "data").iterdir()] == ["a.md"]


def test_failed_replace_keeps_original(ws, monkeypatch):
    root, _ = ws
    write(root, "data/a.md", "old")

    def boom(*args, **kwargs):
        raise OSError("boom")

    monkeypatch.setattr(fs_write.os, "replace", boom)
    r = write(root, "data/a.md", "new")
    assert r.error.code == "io_error"
    assert (root / "data" / "a.md").read_bytes() == b"old"
    assert [p.name for p in (root / "data").iterdir()] == ["a.md"]


@pytest.mark.parametrize("content,mode", [
    (None, None), (5, None), ("a\x00b", None), ("\ud800", None), ("ok", "truncate"), ("ok", 123),
])
def test_write_invalid_arguments(ws, content, mode):
    r = write(ws[0], "data/x.md", content, mode)
    assert not r.ok and r.error.code == "invalid_argument"
    assert not (ws[0] / "data" / "x.md").exists()


def test_write_content_limit(ws, monkeypatch):
    monkeypatch.setattr(limits, "MAX_WRITE_BYTES", 10)
    assert write(ws[0], "data/x.md", "a" * 11).error.code == "content_too_large"
    assert write(ws[0], "data/x.md", "a" * 10).ok


@pytest.mark.parametrize("path,code", [
    ("../x.md", "parent_traversal"),
    ("/abs.md", "absolute_path_not_allowed"),
    ("", "invalid_path"),
    (".", "invalid_path"),
    ("data/CON", "invalid_path"),
    ("input", "is_a_directory"),
    ("input/borscht_recipe.txt/x.md", "not_a_directory"),
])
def test_write_path_errors(ws, path, code):
    root, manifest = ws
    r = write(root, path, "x")
    assert not r.ok and r.error.code == code
    assert (root / "input" / "borscht_recipe.txt").is_file()


def test_write_cannot_escape_through_symlinks(ws, tmp_path):
    root, _ = ws
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    _symlink(root / "input" / "link_file.txt", outside / "secret.txt", False)
    _symlink(root / "input" / "link_new.txt", outside / "new.txt", False)
    _symlink(root / "input" / "link_dir", outside, True)
    for path in ("input/link_file.txt", "input/link_new.txt", "input/link_dir/created.txt"):
        assert write(root, path, "pwned").error.code == "symlink_escape"
    assert (outside / "secret.txt").read_text(encoding="utf-8") == "secret"
    assert sorted(p.name for p in outside.iterdir()) == ["secret.txt"]


# ----------------------------------------------------------------- move

def test_move_input_to_data_preserves_content(ws):
    root, manifest = ws
    original = (root / "input" / "borscht_recipe.txt").read_bytes()
    r = move(root, "input/borscht_recipe.txt", "data/cooking/borscht_recipe.txt")
    assert r.ok
    assert r.data["source"] == "input/borscht_recipe.txt"
    assert r.data["destination"] == "data/cooking/borscht_recipe.txt"
    assert not (root / "input" / "borscht_recipe.txt").exists()
    assert (root / "data" / "cooking" / "borscht_recipe.txt").read_bytes() == original
    assert r.data["sha256"] == _manifest_sha(manifest, "borscht_recipe.txt")
    assert r.data["size_bytes"] == len(original)
    assert cat(root, "input/borscht_recipe.txt").error.code == "not_found"


def test_move_between_data_folders_and_empty_file(ws):
    root, manifest = ws
    assert move(root, "input/empty.txt", "data/misc/empty.txt").data["size_bytes"] == 0
    r = move(root, "data/misc/empty.txt", "data/other/renamed.txt")
    assert r.ok and r.data["sha256"] == _manifest_sha(manifest, "empty.txt")
    assert not (root / "data" / "misc" / "empty.txt").exists()


def test_conflict_never_overwrites_and_suggests_name(ws):
    root, _ = ws
    first = (root / "input" / "team_a" / "notes.md").read_bytes()
    assert move(root, "input/team_a/notes.md", "data/notes.md").ok

    r = move(root, "input/team_b/notes.md", "data/notes.md")
    assert not r.ok and r.error.code == "destination_exists"
    assert r.data == {"suggested_destination": "data/notes_2.md"}
    assert "data/notes_2.md" in r.error.message
    assert (root / "input" / "team_b" / "notes.md").exists()
    assert (root / "data" / "notes.md").read_bytes() == first

    assert move(root, "input/team_b/notes.md", r.data["suggested_destination"]).ok
    write(root, "input/extra.md", "x")
    third = move(root, "input/extra.md", "data/notes.md")
    assert third.data["suggested_destination"] == "data/notes_3.md"


def test_destination_directory_gets_a_suggestion(ws):
    root, _ = ws
    (root / "data" / "ml").mkdir(parents=True)
    r = move(root, "input/gradient_descent_basics.txt", "data/ml")
    assert r.error.code == "destination_is_directory"
    assert r.data == {"suggested_destination": "data/ml/gradient_descent_basics.txt"}
    assert (root / "input" / "gradient_descent_basics.txt").exists()


@pytest.mark.parametrize("src,dst,code", [
    ("input/borscht_recipe.txt", "input/x.md", "destination_not_allowed"),
    ("input/borscht_recipe.txt", "data", "destination_not_allowed"),
    ("input/borscht_recipe.txt", "catalog.json", "destination_not_allowed"),
    ("input/team_a", "data/team_a", "is_a_directory"),
    ("input/missing.md", "data/x.md", "not_found"),
    ("../x", "data/x", "parent_traversal"),
    ("input/borscht_recipe.txt", "data/../x", "parent_traversal"),
    ("input/borscht_recipe.txt", "/data/x.md", "absolute_path_not_allowed"),
])
def test_move_rule_violations(ws, tmp_path, src, dst, code):
    root, _ = ws
    r = move(root, src, dst)
    assert not r.ok and r.error.code == code
    assert (root / "input" / "borscht_recipe.txt").is_file()
    assert tmp_path.name not in r.to_json()


def test_move_zone_rules_for_source(ws):
    root, _ = ws
    write(root, "catalog.json", "{}")
    assert move(root, "catalog.json", "data/c.json").error.code == "source_not_allowed"
    write(root, "data/a.md", "x")
    assert move(root, "data/a.md", "input/a.md").error.code == "destination_not_allowed"
    assert move(root, "data/a.md", "data/a.md").error.code == "same_path"
    assert (root / "data" / "a.md").is_file()


def test_move_symlink_rules(ws, tmp_path):
    root, _ = ws
    write(root, "data/b.txt", "x")
    _symlink(root / "input" / "inner", root / "data" / "b.txt", False)
    r = move(root, "input/inner", "data/moved.txt")
    assert r.error.code == "symlink_not_allowed"
    assert (root / "data" / "b.txt").is_file() and os.path.islink(root / "input" / "inner")

    outside = tmp_path / "outside"
    outside.mkdir()
    _symlink(root / "data" / "link", outside, True)
    r = move(root, "input/borscht_recipe.txt", "data/link/x.txt")
    assert r.error.code == "symlink_escape"
    assert (root / "input" / "borscht_recipe.txt").is_file() and list(outside.iterdir()) == []
