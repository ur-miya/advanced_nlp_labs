from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from shared.levels import tools as T
from shared.tools.langchain_tools import _validation_error


class NoArgs(BaseModel):
    pass


class ListArgs(BaseModel):
    folder: str = Field(default="", description="Corpus folder such as 'agents' or 'operations/runbooks'; empty is the whole corpus.")
    recursive: bool = Field(default=True, description="Include subfolders.")
    cursor: str | None = Field(default=None, description="next_cursor from the previous page.")
    limit: int = Field(default=50, description="Page size, 1-100.")


class DocArgs(BaseModel):
    document_id: str = Field(description="document_id returned by L0/L1/L2 tools.")


class DocListArgs(DocArgs):
    cursor: str | None = Field(default=None, description="next_cursor from the previous page.")
    limit: int = Field(default=50, description="Page size, 1-100.")


class ReadArgs(DocArgs):
    start_line: int = Field(default=1, description="First line, 1-based.")
    end_line: int | None = Field(default=None, description="Last line, inclusive; at most 120 lines or 8000 characters per call.")


class FragArgs(BaseModel):
    fragment_id: str = Field(description="fragment_id of an L2 fragment.")
    neighbors: int = Field(default=0, description="How many neighbouring fragments to return on each side, 0-3.")


class SearchArgs(BaseModel):
    level: str = Field(description="L1 (document structure and summaries) or L2 (source fragments).")
    method: str = Field(description="fulltext (ranked words), grep (literal substring or regex, exact lines) or vector (semantic).")
    query: str
    folder: str = ""
    document_id: str = ""
    limit: int = Field(default=10, description="Maximum hits (20 for fulltext/vector, 50 for grep).")
    case_sensitive: bool = False
    regex: bool = Field(default=False, description="grep only: treat query as a regular expression.")


class ScanArgs(BaseModel):
    level: str = Field(description="L1 or L2.")
    method: str = Field(description="fulltext (all words must occur) or grep (literal substring or regex).")
    query: str
    folder: str = ""
    document_id: str = ""
    cursor: str | None = Field(default=None, description="next_cursor of the previous page; repeat until done is true.")
    page_size: int = Field(default=50, description="Matches per page, 1-100.")
    case_sensitive: bool = False
    regex: bool = False


def _mk(func, name, schema, description) -> StructuredTool:
    return StructuredTool.from_function(func=func, name=name, description=description, args_schema=schema,
                                        handle_validation_error=_validation_error)


def build_navigation_tools(c: T.Corpus) -> list[StructuredTool]:
    return [
        _mk(lambda: T.l0_overview(c).to_json(), "l0_overview", NoArgs,
            "L0: folders of the corpus with document and fragment counts."),
        _mk(lambda folder="", recursive=True, cursor=None, limit=50: T.l0_list(c, folder, recursive, cursor, limit).to_json(),
            "l0_list", ListArgs, "L0: list every document of a folder (paginated, sorted by path) with document_id, title, sections, fragments."),
        _mk(lambda document_id: T.l1_read(c, document_id).to_json(), "l1_read", DocArgs,
            "L1: title, description, summary and the table of contents (sections with fragment_id and line ranges) of one document."),
        _mk(lambda document_id, cursor=None, limit=50: T.l2_list(c, document_id, cursor, limit).to_json(),
            "l2_list", DocListArgs, "L2: list all fragments of a document (ids, sections, line ranges) without text."),
        _mk(lambda document_id, start_line=1, end_line=None: T.l2_read(c, document_id, start_line, end_line).to_json(),
            "l2_read", ReadArgs, "L2: read original source lines of a document; follow next_start to continue. Returns the fragments covering the range."),
        _mk(lambda fragment_id, neighbors=0: T.l2_fragment(c, fragment_id, neighbors).to_json(),
            "l2_fragment", FragArgs, "L2: read one fragment and optionally its neighbours; the result links back to L1."),
    ]


def build_search_tools(c: T.Corpus) -> list[StructuredTool]:
    return [_mk(lambda level, method, query, folder="", document_id="", limit=10, case_sensitive=False, regex=False:
                T.search(c, level, method, query, folder, document_id, limit, case_sensitive, regex).to_json(),
                "search", SearchArgs,
                "Search L1 or L2 with fulltext, grep or vector, optionally inside a folder or one document. Results are limited to the "
                "top matches (truncated=true means more exist). Each hit has ids, lines, text and how to open its L1/L2 location.")]


def build_scan_tools(c: T.Corpus) -> list[StructuredTool]:
    return [_mk(lambda level, method, query, folder="", document_id="", cursor=None, page_size=50, case_sensitive=False, regex=False:
                T.scan(c, level, method, query, folder, document_id, cursor, page_size, case_sensitive, regex).to_json(),
                "scan", ScanArgs,
                "Exhaustive traversal of a scope: returns EVERY match page by page (no top-k, no ranking, no vector). Keep calling "
                "with next_cursor until done is true. grep is literal/regex over the original lines; fulltext needs all words.")]
