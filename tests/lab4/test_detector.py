from lab4 import detector as D


def _w(p, text="hello"):
    p.write_text(text, encoding="utf-8")
    return p


def test_filters_candidates(tmp_path):
    ok = _w(tmp_path / "a.md")
    assert D.is_candidate(ok)
    assert not D.is_candidate(_w(tmp_path / "a.md.tmp"))
    assert not D.is_candidate(_w(tmp_path / "x.log"))
    assert not D.is_candidate(_w(tmp_path / ".hidden.md"))
    assert not D.is_candidate(_w(tmp_path / "empty.md", ""))
    (tmp_path / "sub").mkdir()
    assert not D.is_candidate(tmp_path / "sub")


def test_stability_requires_unchanged_file(tmp_path):
    f = _w(tmp_path / "a.md")
    t = D.StabilityTracker(3.0)
    assert t.update([f], 0.0) == []
    assert t.update([f], 2.0) == []
    f.write_text("hello world", encoding="utf-8")
    assert t.update([f], 4.0) == []
    assert t.update([f], 8.0) == [f]


def test_claim_is_deterministic_and_keeps_sources(tmp_path):
    inp, stg = tmp_path / "input", tmp_path / "staging"
    inp.mkdir()
    a, b, dup = _w(inp / "a.md", "one"), _w(inp / "b.md", "two"), _w(inp / "c.md", "one")
    bid1, d1 = D.claim_batch([a, b, dup], stg)
    assert sorted(x.name for x in d1.iterdir()) == ["a.md", "b.md", "batch.json"]
    assert list(inp.iterdir()) == []
    _w(inp / "b.md", "two")
    _w(inp / "a.md", "one")
    bid2, d2 = D.claim_batch(sorted(inp.iterdir()), stg)
    assert bid1 == bid2 and d1 == d2


def test_scan_ignores_copies_of_pending_batch_and_recovers(tmp_path):
    inp, stg = tmp_path / "input", tmp_path / "staging"
    inp.mkdir()
    _w(inp / "a.md", "one")
    t = D.StabilityTracker(1.0)
    assert D.scan_once(t, inp, stg, 0.0) == []
    claimed = D.scan_once(t, inp, stg, 2.0)
    assert len(claimed) == 1 and list(inp.iterdir()) == []
    bid, bdir = claimed[0]
    _w(inp / "a.md", "one")  
    assert D.scan_once(t, inp, stg, 3.0) == []
    assert D.scan_once(t, inp, stg, 5.0) == []
    assert (inp / "a.md").exists()
    (bdir / "a.md").unlink()  
    assert D.scan_once(t, inp, stg, 6.0) == []
    assert (bdir / "a.md").exists() and not (inp / "a.md").exists()