import pytest

from lab1.scripts.make_fixtures import build
from shared.tools import cat, grep, limits


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    manifest = build(root, tmp_path / "session")
    (root / "data").mkdir()
    return root, manifest


def _lines_match_cat(root, result):
    for m in result.data["matches"]:
        assert cat(root, m["path"]).data["text"].splitlines()[m["line"] - 1] == m["text"]


def test_literal_search_in_file(ws, tmp_path):
    root, _ = ws
    r = grep(root, "beets", "input/borscht_recipe.txt")
    assert r.ok and not r.truncated
    assert [m["line"] for m in r.data["matches"]] == [3, 7]
    _lines_match_cat(root, r)
    assert tmp_path.name not in r.to_json()


def test_line_number_of_known_fact(ws):
    root, manifest = ws
    marker = next(f["line"] for f in manifest["facts"] if "line" in f)
    r = grep(root, "warmup lasted 4000", "input/long_report.md")
    assert r.data["total_matches"] == 1 and r.data["matches"][0]["line"] == marker


def test_recursive_vs_flat_and_stable_order(ws):
    root, _ = ws
    flat = grep(root, "learning", "input")
    deep = grep(root, "learning", "input", recursive=True)
    flat_paths = {m["path"] for m in flat.data["matches"]}
    deep_paths = {m["path"] for m in deep.data["matches"]}
    assert "input/gradient_descent_basics.txt" in flat_paths
    assert "input/team_a/notes.md" in deep_paths and "input/team_a/notes.md" not in flat_paths
    keys = [(m["path"].casefold(), m["line"]) for m in deep.data["matches"]]
    assert keys == sorted(keys)
    _lines_match_cat(root, deep)


def test_search_from_workspace_root(ws):
    root, _ = ws
    r = grep(root, "Kyoto", ".", recursive="true")
    assert r.ok and any(m["path"].endswith("trip_to_kyoto_plan.md") for m in r.data["matches"])
    assert grep(root, "Ky\u014dto", ".", recursive=True).data["total_matches"] == 1


def test_max_matches_and_remaining(ws):
    root, _ = ws
    r = grep(root, "worker=", "input/long_report.md", max_matches=5)
    assert (r.data["returned"], r.data["total_matches"], r.data["remaining"]) == (5, 240, 235)
    assert r.truncated
    default = grep(root, "worker=", "input/long_report.md")
    assert default.data["returned"] == limits.DEFAULT_MAX_MATCHES and default.truncated


def test_output_budget_limits_matches(ws, monkeypatch):
    root, _ = ws
    monkeypatch.setattr(limits, "MAX_OUTPUT_CHARS", 300)
    r = grep(root, "worker=", "input/long_report.md", max_matches=1000)
    assert r.truncated and r.data["returned"] < 240
    assert r.data["remaining"] == r.data["total_matches"] - r.data["returned"]
    assert sum(len(m["text"]) + len(m["path"]) + 20 for m in r.data["matches"]) <= 300


def test_no_matches_and_empty_file(ws):
    root, _ = ws
    r = grep(root, "nothing-like-this", "input", recursive=True)
    assert r.ok and r.data["matches"] == [] and not r.truncated
    e = grep(root, "x", "input/empty.txt")
    assert e.ok and e.data["files_scanned"] == 1 and e.data["total_matches"] == 0


def test_ignore_case(ws):
    root, _ = ws
    assert grep(root, "BORSCHT", "input/borscht_recipe.txt").data["total_matches"] == 0
    assert grep(root, "BORSCHT", "input/borscht_recipe.txt", ignore_case=True).data["total_matches"] >= 1


def test_literal_by_default_and_regex_on_request(ws):
    root, _ = ws
    pattern = r"loss=\d\.\d{4}"
    assert grep(root, pattern, "input/long_report.md").data["total_matches"] == 0
    assert grep(root, pattern, "input/long_report.md", regex=True).data["total_matches"] == 240
    assert grep(root, "(", "input/team_a/notes.md").data["total_matches"] >= 1
    assert grep(root, "(", "input/team_a/notes.md", regex=True).error.code == "invalid_pattern"


@pytest.mark.parametrize("kwargs,code", [
    ({"pattern": ""}, "invalid_argument"),
    ({"pattern": 123}, "invalid_argument"),
    ({"pattern": "x" * 501}, "invalid_argument"),
    ({"pattern": "x", "max_matches": 0}, "invalid_argument"),
    ({"pattern": "x", "max_matches": 1001}, "invalid_argument"),
    ({"pattern": "x", "recursive": "maybe"}, "invalid_argument"),
    ({"pattern": "x", "path": "missing"}, "not_found"),
    ({"pattern": "x", "path": "../outside"}, "parent_traversal"),
    ({"pattern": "x", "path": "/etc"}, "absolute_path_not_allowed"),
])
def test_errors(ws, kwargs, code):
    r = grep(ws[0], **kwargs)
    assert not r.ok and r.error.code == code


def test_non_utf8_files_are_skipped(ws):
    root, _ = ws
    (root / "input" / "bad.bin").write_bytes(b"\xff\xfe\x80 secret")
    r = grep(root, "secret", "input", recursive=True)
    assert r.ok and r.data["skipped_files"] >= 1
    assert all(m["path"] != "input/bad.bin" for m in r.data["matches"])


def test_symlinked_folders_are_not_followed(ws, tmp_path):
    root, _ = ws
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    try:
        (root / "input" / "link_dir").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    r = grep(root, "secret", "input", recursive=True)
    assert r.ok and all("link_dir" not in m["path"] for m in r.data["matches"])
    assert grep(root, "secret", "input/link_dir", recursive=True).error.code == "symlink_escape"
