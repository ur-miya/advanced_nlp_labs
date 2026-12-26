from concurrent.futures import ThreadPoolExecutor

import pytest

from shared.paths import PathSecurityError, ensure_directory, resolve_safe


def test_ensure_directory_tolerates_concurrent_creation(tmp_path):
    target = tmp_path / "a" / "b" / "c"
    with ThreadPoolExecutor(32) as pool:
        list(pool.map(lambda _: ensure_directory(target), range(64)))
    assert target.is_dir()


def test_resolve_safe_is_stable_while_folders_are_being_created(tmp_path):
    root = tmp_path / "ws"
    (root / "data").mkdir(parents=True)

    def work(i):
        sp = resolve_safe(root, f"data/topic_{i % 5}/file_{i}.md")
        ensure_directory(sp.absolute.parent)
        return sp.rel

    with ThreadPoolExecutor(20) as pool:
        rels = list(pool.map(work, range(200)))
    assert rels == [f"data/topic_{i % 5}/file_{i}.md" for i in range(200)]


def test_new_nested_paths_resolve_without_existing_parents(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    sp = resolve_safe(root, "data/a/b/c.md")
    assert sp.rel == "data/a/b/c.md" and not sp.absolute.exists()
    with pytest.raises(PathSecurityError) as exc:
        resolve_safe(root, "data/a/b/c.md", must_exist=True)
    assert exc.value.code == "not_found"
