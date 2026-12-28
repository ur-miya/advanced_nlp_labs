from shared.levels.chunker import MAX_LINES, WINDOW, chunk_text, fragment_id

DOC = "# Title\n\nintro\n\n## 1. A\nline a1\nline a2\n\n## 2. B\nline b1\n"


def test_sections_and_ranges():
    frags = chunk_text(DOC)
    assert [(f.section_title, f.start_line, f.end_line) for f in frags] == [
        ("Preamble", 1, 3), ("1. A", 5, 7), ("2. B", 9, 10)]
    lines = DOC.splitlines()
    for f in frags:
        assert f.text == "\n".join(lines[f.start_line - 1:f.end_line])


def test_plain_text_windows_cover_every_nonblank_line():
    text = "\n".join(f"row {i}" for i in range(1, 2 * WINDOW + 6))
    frags = chunk_text(text)
    assert len(frags) == 3
    covered = {n for f in frags for n in range(f.start_line, f.end_line + 1)}
    assert covered == set(range(1, len(text.splitlines()) + 1))


def test_long_section_is_split_without_losing_lines():
    text = "## Big\n" + "\n".join(f"word{i}" for i in range(MAX_LINES * 2 + 5))
    frags = chunk_text(text)
    assert len(frags) >= 3 and [f.part for f in frags] == list(range(len(frags)))
    covered = {n for f in frags for n in range(f.start_line, f.end_line + 1)}
    assert covered == set(range(1, len(text.splitlines()) + 1))


def test_empty_and_blank_text_give_no_fragments():
    assert chunk_text("") == [] and chunk_text("\n\n  \n") == []


def test_ids_are_deterministic_and_unique():
    a = fragment_id("d1", 1, 3)
    assert a == fragment_id("d1", 1, 3) and a != fragment_id("d1", 1, 4) and a != fragment_id("d2", 1, 3)
