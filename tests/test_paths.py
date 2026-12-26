import pytest

from shared.paths import PathSecurityError, resolve_safe


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    (root / "input").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "input" / "a.md").write_text("hello", encoding="utf-8")
    (root / "data" / "b.txt").write_text("x", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    return root


def _symlink(link, target, is_dir):
    try:
        link.symlink_to(target, target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable (enable Windows Developer Mode)")


@pytest.mark.parametrize("raw,expected", [
    ("input/a.md", "input/a.md"),
    ("./input//a.md", "input/a.md"),
    ("input\\a.md", "input/a.md"),
    ("data/b.txt", "data/b.txt"),
])
def test_valid_paths(ws, raw, expected):
    sp = resolve_safe(ws, raw, must_exist=True)
    assert sp.rel == expected and sp.absolute.is_file()


REJECTED = [
    ("../outside/secret.txt", "parent_traversal"),
    ("input/../../outside/secret.txt", "parent_traversal"),
    ("input/../input/a.md", "parent_traversal"),
    ("..\\outside", "parent_traversal"),
    ("/etc/passwd", "absolute_path_not_allowed"),
    ("C:/Windows/win.ini", "absolute_path_not_allowed"),
    ("C:\\Windows\\win.ini", "absolute_path_not_allowed"),
    ("\\\\server\\share\\x", "absolute_path_not_allowed"),
    ("input/a.md:hidden", "invalid_path"),
    ("input/.. /x", "invalid_path"),
    ("input/...", "invalid_path"),
    ("input/file.", "invalid_path"),
    ("input/CON.txt", "invalid_path"),
    ("input/a\x00.md", "invalid_path"),
    ("", "invalid_path"),
    ("   ", "invalid_path"),
    ("a" * 2000, "invalid_path"),
    (None, "invalid_path"),
    (123, "invalid_path"),
]


@pytest.mark.parametrize("raw,code", REJECTED)
def test_rejected_paths(ws, raw, code):
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, raw)
    assert exc.value.code == code
    assert str(ws) not in exc.value.message
    assert len(exc.value.message) < 300


def test_root_handling(ws):
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, ".")
    assert exc.value.code == "invalid_path"
    sp = resolve_safe(ws, ".", allow_root=True)
    assert sp.rel == "" and sp.absolute == ws.resolve()


def test_must_exist(ws):
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, "input/missing.md", must_exist=True)
    assert exc.value.code == "not_found"
    assert resolve_safe(ws, "input/missing.md").rel == "input/missing.md"


def test_directory_symlink_escape(ws, tmp_path):
    _symlink(ws / "input" / "link_dir", tmp_path / "outside", True)
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, "input/link_dir/secret.txt", must_exist=True)
    assert exc.value.code == "symlink_escape"


def test_file_symlink_escape(ws, tmp_path):
    _symlink(ws / "input" / "link_file.txt", tmp_path / "outside" / "secret.txt", False)
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, "input/link_file.txt", must_exist=True)
    assert exc.value.code == "symlink_escape"
    assert str(ws) not in exc.value.message


def test_dangling_symlink_to_outside_blocks_writes(ws, tmp_path):
    _symlink(ws / "input" / "link_new.txt", tmp_path / "outside" / "new.txt", False)
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(ws, "input/link_new.txt")
    assert exc.value.code == "symlink_escape"


def test_symlink_inside_workspace_is_allowed(ws):
    _symlink(ws / "input" / "inner", ws / "data", True)
    sp = resolve_safe(ws, "input/inner/b.txt", must_exist=True)
    assert sp.rel == "data/b.txt"
