import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", ".git", "models", "workspace", "session_files", "__pycache__", ".pytest_cache"}
SKIP_FILES = {".env"}
SKIP_PREFIXES = ("lab2/state/",)
TEXT_SUFFIXES = {".py", ".md", ".txt", ".yml", ".yaml", ".toml", ".json", ".mdc", ".example", ".lock"}
CYRILLIC = re.compile("[\u0400-\u04ff]")


def test_repository_is_english_only():
    offenders = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if not path.is_file() or SKIP_DIRS & set(rel.parts) or path.name in SKIP_FILES or rel.as_posix().startswith(SKIP_PREFIXES):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if CYRILLIC.search(line):
                offenders.append(f"{rel.as_posix()}:{n}")
    assert not offenders, "Cyrillic found in: " + ", ".join(offenders)
