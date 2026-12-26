import pytest

from lab1.scripts.make_fixtures import MARKER_TEXT, build
from shared.tools import cat, head, limits, ls, tail


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    manifest = build(root, tmp_path / "session")
    (root / "data").mkdir()
    return root, manifest


def _marker_line(manifest):
    return next(f["line"] for f in manifest["facts"] if "line" in f)


def _no_host_leak(result, tmp_path):
    assert tmp_path.name not in result.to_json()


def test_cat_reads_text_and_utf8(ws, tmp_path):
    root, _ = ws
    r = cat(root, "input/borscht_recipe.txt")
    assert r.ok and "2 beets" in r.data["text"] and not r.truncated
    assert r.data["start_line"] == 1 and r.data["end_line"] == r.data["total_lines"]
    assert "\u2014" in cat(root, "input/gradient_descent_basics.txt").data["text"]
    _no_host_leak(r, tmp_path)


def test_cat_empty_file(ws):
    r = cat(ws[0], "input/empty.txt")
    assert r.ok and r.data["text"] == ""
    assert (r.data["start_line"], r.data["end_line"], r.data["total_lines"]) == (0, 0, 0)


def test_cat_truncates_with_hint(ws, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OUTPUT_CHARS", 500)
    r = cat(ws[0], "input/long_report.md")
    assert r.ok and r.truncated and len(r.data["text"]) <= 500 and "hint" in r.data


def test_line_numbers_are_one_based(ws):
    root, manifest = ws
    r = cat(root, "input/long_report.md")
    assert r.data["text"].splitlines()[_marker_line(manifest) - 1] == MARKER_TEXT


def test_cat_errors(ws, tmp_path):
    root, _ = ws
    assert cat(root, "input/missing.md").error.code == "not_found"
    assert cat(root, "input").error.code == "is_a_directory"
    assert cat(root, "../secret").error.code == "parent_traversal"
    (root / "input" / "bad.bin").write_bytes(b"\xff\xfe\x80")
    assert cat(root, "input/bad.bin").error.code == "not_utf8"
    for r in (cat(root, "input/missing.md"), cat(root, "../secret")):
        _no_host_leak(r, tmp_path)


def test_bom_and_crlf_are_normalized(ws):
    root, _ = ws
    (root / "input" / "win.txt").write_bytes(b"\xef\xbb\xbfa\r\nb\r\n")
    r = cat(root, "input/win.txt")
    assert r.data["text"] == "a\nb\n" and r.data["total_lines"] == 2


def test_head_default_and_explicit(ws):
    root, _ = ws
    r = head(root, "input/long_report.md")
    assert r.ok and (r.data["start_line"], r.data["end_line"]) == (1, 10)
    assert r.data["text"].startswith("# Distributed training report")
    r3 = head(root, "input/long_report.md", n=3)
    assert r3.data["end_line"] == 3 and r3.data["total_lines"] > 200 and not r3.truncated


def test_head_on_short_and_empty_files(ws):
    root, _ = ws
    r = head(root, "input/packing_checklist.md", n=500)
    assert r.data["end_line"] == r.data["total_lines"]
    assert head(root, "input/empty.txt").data["end_line"] == 0


@pytest.mark.parametrize("n", [0, -1, 1_000_001, True, "abc", 2.5, []])
def test_head_tail_reject_bad_n(ws, n):
    root, _ = ws
    assert head(root, "input/long_report.md", n=n).error.code == "invalid_argument"
    assert tail(root, "input/long_report.md", n=n).error.code == "invalid_argument"


@pytest.mark.parametrize("n", ["2", 2.0, 2])
def test_head_tail_accept_numeric_variants(ws, n):
    root, _ = ws
    assert head(root, "input/long_report.md", n=n).data["end_line"] == 2
    assert tail(root, "input/long_report.md", n=n).ok


def test_tail_returns_last_lines(ws):
    root, _ = ws
    r = tail(root, "input/long_report.md", n=5)
    total = r.data["total_lines"]
    assert r.data["end_line"] == total and r.data["start_line"] == total - 4
    assert r.data["text"].splitlines()[-1].startswith("[0240]")
    whole = tail(root, "input/packing_checklist.md", n=500)
    assert whole.data["start_line"] == 1


def test_tail_truncation_keeps_the_end(ws, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OUTPUT_CHARS", 200)
    r = tail(ws[0], "input/long_report.md", n=50)
    assert r.truncated and len(r.data["text"]) <= 200
    assert r.data["end_line"] == r.data["total_lines"]
    assert r.data["text"].splitlines()[-1].startswith("[0240]")


def test_ls_root_and_directory(ws, tmp_path):
    root, _ = ws
    r = ls(root, ".")
    assert [e["name"] for e in r.data["entries"]] == ["data", "input"]
    r = ls(root, "input")
    names = [e["name"] for e in r.data["entries"]]
    assert r.data["total_entries"] == 15 and len(set(names)) == 15
    assert names[:2] == ["team_a", "team_b"]
    assert next(e for e in r.data["entries"] if e["name"] == "empty.txt")["size"] == 0
    assert ls(root).data["path"] == "."
    _no_host_leak(r, tmp_path)


def test_ls_errors_and_limits(ws, monkeypatch):
    root, _ = ws
    assert ls(root, "input/empty.txt").error.code == "not_a_directory"
    assert ls(root, "nope").error.code == "not_found"
    assert ls(root, "..").error.code == "parent_traversal"
    monkeypatch.setattr(limits, "MAX_LS_ENTRIES", 3)
    r = ls(root, "input")
    assert r.truncated and len(r.data["entries"]) == 3 and r.data["total_entries"] == 15


def test_ls_reports_symlink_without_target(ws, tmp_path):
    root, _ = ws
    try:
        (root / "input" / "link_dir").symlink_to(tmp_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    r = ls(root, "input")
    link = next(e for e in r.data["entries"] if e["name"] == "link_dir")
    assert link == {"name": "link_dir", "type": "symlink", "size": None}
    assert cat(root, "input/link_dir/anything.txt").error.code == "symlink_escape"


def test_head_tail_accept_large_n(ws):
    root, _ = ws
    for tool in (head, tail):
        r = tool(root, "input/packing_checklist.md", n=100_000)
        assert r.ok and r.data["start_line"] == 1 and r.data["end_line"] == r.data["total_lines"]
