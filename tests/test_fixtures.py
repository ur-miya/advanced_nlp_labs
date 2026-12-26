from collections import Counter

from lab1.scripts.make_fixtures import MAX_BYTES, build


def test_fixture_requirements(tmp_path):
    ws, sess = tmp_path / "workspace", tmp_path / "session"
    manifest = build(ws, sess)
    files = [p for p in (ws / "input").rglob("*") if p.is_file()]

    assert len([p for p in files if p.stat().st_size > 0]) >= 10
    assert any(p.stat().st_size == 0 for p in files)
    for p in files:
        assert p.stat().st_size <= MAX_BYTES
        p.read_bytes().decode("utf-8")

    names = Counter(p.name for p in files)
    assert any(c > 1 for c in names.values())

    topics = Counter(e["topic"] for e in manifest["files"]
                     if e["scope"] == "input" and isinstance(e["topic"], str))
    assert len(topics) >= 3 and min(topics.values()) >= 3

    assert any(isinstance(e["topic"], list) for e in manifest["files"])
    hashes = Counter(e["sha256"] for e in manifest["files"] if e["scope"] == "input" and e["bytes"] > 0)
    assert any(c > 1 for c in hashes.values())

    session_files = [p for p in sess.rglob("*") if p.is_file()]
    assert len(session_files) == 2
    assert not any(str(ws / "input") in str(p) for p in session_files)


def test_fixtures_are_deterministic(tmp_path):
    m1 = build(tmp_path / "a" / "ws", tmp_path / "a" / "s")
    m2 = build(tmp_path / "b" / "ws", tmp_path / "b" / "s")
    assert m1 == m2


def test_non_ascii_utf8_is_exercised(tmp_path):
    build(tmp_path / "ws", tmp_path / "s")
    files = [p for p in (tmp_path / "ws" / "input").rglob("*") if p.is_file()]
    assert sum(any(b > 127 for b in p.read_bytes()) for p in files) >= 3
