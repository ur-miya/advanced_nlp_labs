# Split a source text into L2 fragments with exact 1-based inclusive line ranges.
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

HEADING = re.compile(r"^#{2,3}\s+(.*\S)\s*$")
MAX_LINES = 40
MAX_CHARS = 1800
WINDOW = 20


@dataclass(frozen=True)
class Fragment:
    section_idx: int
    section_title: str
    part: int
    start_line: int
    end_line: int
    text: str


def fragment_id(document_id: str, start_line: int, end_line: int) -> str:
    return hashlib.sha1(f"{document_id}:{start_line}:{end_line}".encode()).hexdigest()


def _sections(lines: list[str]) -> list[tuple[str, int, int]]:
    heads = [(i + 1, m.group(1)) for i, line in enumerate(lines) if (m := HEADING.match(line))]
    out: list[tuple[str, int, int]] = []
    if not heads:
        n = len(lines)
        for s in range(1, n + 1, WINDOW):
            e = min(s + WINDOW - 1, n)
            out.append((f"Lines {s}-{e}", s, e))
        return out
    if heads[0][0] > 1:
        out.append(("Preamble", 1, heads[0][0] - 1))
    for k, (s, title) in enumerate(heads):
        e = heads[k + 1][0] - 1 if k + 1 < len(heads) else len(lines)
        out.append((title, s, e))
    return out


def chunk_text(text: str) -> list[Fragment]:
    lines = text.splitlines()
    frags: list[Fragment] = []

    def make(idx: int, title: str, part: int, s: int, e: int) -> Fragment | None:
        while s <= e and not lines[s - 1].strip():
            s += 1
        while e >= s and not lines[e - 1].strip():
            e -= 1
        if s > e:
            return None
        return Fragment(idx, title, part, s, e, "\n".join(lines[s - 1:e]))

    for idx, (title, s, e) in enumerate(_sections(lines)):
        part, start, chars = 0, s, 0
        for n in range(s, e + 1):
            size = len(lines[n - 1]) + 1
            if n > start and (n - start >= MAX_LINES or chars + size > MAX_CHARS):
                f = make(idx, title, part, start, n - 1)
                if f:
                    frags.append(f)
                    part += 1
                start, chars = n, 0
            chars += size
        f = make(idx, title, part, start, e)
        if f:
            frags.append(f)
    return frags
