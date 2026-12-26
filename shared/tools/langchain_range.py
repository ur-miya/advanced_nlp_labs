from __future__ import annotations

from pathlib import Path

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.tools.fs_range import read_range, search_fulltext
from shared.tools.langchain_tools import PATH_HELP, _validation_error


class ReadRangeArgs(BaseModel):
    path: str = Field(description=PATH_HELP)
    start: int = Field(default=1, description="First line to read, 1-based.")
    end: int | None = Field(default=None, description="Last line to read (inclusive); default is start+99.")


class SearchFulltextArgs(BaseModel):
    query: str = Field(description="Words to find; a page matches only if it contains all of them.")
    path: str = Field(default=".", description="File or folder to search; '.' is the workspace root.")
    max_matches: int = Field(default=10, description="Maximum number of hits to return (1-50).")


def build_range_tools(workspace: Path | str) -> list[StructuredTool]:
    ws = Path(workspace)

    def _read_range(path: str, start: int = 1, end: int | None = None) -> str:
        return read_range(ws, path, start, end).to_json()

    def _search(query: str, path: str = ".", max_matches: int = 10) -> str:
        return search_fulltext(ws, query, path, max_matches).to_json()

    specs = [
        ("read_range", _read_range, ReadRangeArgs,
         "Read lines start..end of a text file (1-based, inclusive) without loading the rest of the file. "
         "Returns text, start_line, end_line, page_start/page_end, document_id and content_hash. One call returns "
         "at most about 20,000 characters; when next_start is not null, call again with start=next_start."),
        ("search_fulltext", _search, SearchFulltextArgs,
         "Ranked word search over a file or folder. Each hit is a page (or a 60-line window) containing all query "
         "words, with path, page, start_line, end_line, the best line and a snippet. Read the hit with "
         "read_range(path, start_line, end_line)."),
    ]
    return [
        StructuredTool.from_function(
            func=func, name=name, description=description, args_schema=schema,
            handle_validation_error=_validation_error,
        )
        for name, func, schema, description in specs
    ]
