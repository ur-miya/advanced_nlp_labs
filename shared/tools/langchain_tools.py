from __future__ import annotations

from pathlib import Path
from typing import Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

from shared.results import ToolResult
from shared.tools import cat, grep, head, ls, move, tail, web_fetch, write

PATH_HELP = "Path relative to the workspace root, for example 'input/report.md'. '..' and absolute paths are rejected."


class CatArgs(BaseModel):
    path: str = Field(description=PATH_HELP)


class LinesArgs(BaseModel):
    path: str = Field(description=PATH_HELP)
    n: int = Field(default=10, description="Number of lines, a positive integer. Shorter files are returned whole.")


class GrepArgs(BaseModel):
    pattern: str = Field(description="Literal substring to find (a regular expression only if regex=true).")
    path: str = Field(default=".", description="File or folder to search; '.' is the workspace root.")
    recursive: bool = Field(default=False, description="Search subfolders when path is a folder.")
    max_matches: int = Field(default=50, description="Maximum number of matches to return (1-1000).")
    regex: bool = Field(default=False, description="Treat pattern as a regular expression.")
    ignore_case: bool = Field(default=False, description="Case-insensitive search.")


class LsArgs(BaseModel):
    path: str = Field(default=".", description="Directory to list; '.' is the workspace root.")


class WriteArgs(BaseModel):
    path: str = Field(description=PATH_HELP)
    content: str = Field(description="UTF-8 text to write.")
    mode: Literal["overwrite", "append"] = Field(default="overwrite", description="'overwrite' or 'append'.")


class MoveArgs(BaseModel):
    source: str = Field(description="Existing file inside input/ or data/.")
    destination: str = Field(description="Full file path inside data/, for example 'data/cooking/borscht.txt'.")


class WebFetchArgs(BaseModel):
    url: str = Field(description="Full http:// or https:// URL of a known page.")


def _validation_error(exc: ValidationError) -> str:
    errors = exc.errors()
    first = errors[0] if errors else {}
    where = ".".join(str(p) for p in first.get("loc", ())) or "arguments"
    return ToolResult.fail("invalid_argument", f"{where}: {first.get('msg', 'invalid value')}").to_json()


def build_tools(workspace: Path | str) -> list[StructuredTool]:
    ws = Path(workspace)

    def _cat(path: str) -> str:
        return cat(ws, path).to_json()

    def _head(path: str, n: int = 10) -> str:
        return head(ws, path, n).to_json()

    def _tail(path: str, n: int = 10) -> str:
        return tail(ws, path, n).to_json()

    def _grep(pattern: str, path: str = ".", recursive: bool = False, max_matches: int = 50,
              regex: bool = False, ignore_case: bool = False) -> str:
        return grep(ws, pattern, path, recursive, max_matches, regex, ignore_case).to_json()

    def _ls(path: str = ".") -> str:
        return ls(ws, path).to_json()

    def _write(path: str, content: str, mode: str = "overwrite") -> str:
        return write(ws, path, content, mode).to_json()

    def _move(source: str, destination: str) -> str:
        return move(ws, source, destination).to_json()

    def _web_fetch(url: str) -> str:
        return web_fetch(url).to_json()

    specs = [
        ("cat", _cat, CatArgs,
         "Read a whole UTF-8 text file (like Unix cat). Returns path, text, 1-based start_line/end_line and "
         "total_lines. Output is capped at 20,000 characters; truncated=true means more text exists, "
         "use head, tail or grep to read specific parts."),
        ("head", _head, LinesArgs,
         "Return the first n lines of a text file (default 10). Returns text with 1-based start_line/end_line "
         "and total_lines. Files shorter than n are returned whole; n must be a positive integer."),
        ("tail", _tail, LinesArgs,
         "Return the last n lines of a text file in their original order (default 10). Returns start_line/end_line "
         "and total_lines. An empty file returns empty text."),
        ("grep", _grep, GrepArgs,
         "Find a literal substring in a file or a folder. Returns matches with path, 1-based line number and line "
         "text, plus total_matches, returned and remaining; when remaining > 0 the list is cut by max_matches or "
         "the output limit. Set recursive=true to search subfolders; regex=true is optional."),
        ("ls", _ls, LsArgs,
         "List one directory level: name, type (dir/file/symlink) and file size, directories first, "
         "sorted by name. Always reflects the current state of the disk."),
        ("write", _write, WriteArgs,
         "Write UTF-8 text to a file inside the workspace (mode 'overwrite' or 'append'). Missing parent folders "
         "are created. Use it for the catalog, folder descriptions and other new files; do NOT use it to copy "
         "documents - use move for that. Content is limited to 1,000,000 bytes."),
        ("move", _move, MoveArgs,
         "Move a file from input/ to data/ or between data/ folders; the destination parent is created. Never "
         "overwrites: on a conflict it returns destination_exists with data.suggested_destination - retry with "
         "that name or ask the user. Only files can be moved, not folders. Returns the old and new paths and sha256."),
        ("web_fetch", _web_fetch, WebFetchArgs,
         "Fetch a known http(s) page and return its text (HTML is converted to plain text) with final_url, status "
         "and a truncation flag. Not a search engine. Private and local addresses are blocked. Failures such as "
         "timeout, http_error (with status), unsupported_content_type or blocked_address are returned as errors."),
    ]
    return [
        StructuredTool.from_function(
            func=func, name=name, description=description, args_schema=schema,
            handle_validation_error=_validation_error,
        )
        for name, func, schema, description in specs
    ]
