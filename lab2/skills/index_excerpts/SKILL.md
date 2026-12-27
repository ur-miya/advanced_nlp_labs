---
name: index_excerpts
description: Select exact excerpts of large documents, store them with line ranges in Elasticsearch through MCP, search them and check the hits against the source. Use when the task asks to index, store or find passages of documents under data/.
---

# index_excerpts

## Tools
`ls`, `search_fulltext` and `read_range` (find and read the place in a large file), `catalog_upsert`, then the MCP tools `upsert_excerpts`, `search_excerpts`, `count_excerpts` and `update_document_path`.

## Indexing procedure
1. Resolve names with `ls`. Documents live under `data/`. Index only the passages the task asks for.
2. Find the place with `search_fulltext(query, path)` and read a bounded range with `read_range(path, start, end)`. Lines are 1-based and inclusive; the page number is in the result of `read_range`. Never read a whole large file.
3. Register every document you index once with `catalog_upsert(path, category)`. On `not_in_catalog` do this first; on `stale_catalog` call `catalog_upsert` again and repeat.
4. Choose a self-contained excerpt of 3 to 30 lines around the fact (a paragraph or a short section). Never index a long file as one excerpt.
5. Call `upsert_excerpts(path, excerpts=[{start_line, end_line, summary}])`: only line ranges and a one-sentence summary; the server copies the exact text itself. Several excerpts of one document go into one call.
6. Re-indexing the same ranges is safe (same keys, no duplicates). To show that nothing changed, compare `count_excerpts` before and after.
7. Report which documents were indexed, how many excerpts each has and their lines.

## Search procedure
1. Call `search_excerpts` with a short keyword query; optional `limit`.
2. Present text, path and lines from the hit. A hit is a lead, not proof: quote only what the excerpt actually says. If nothing is found, say so.

## Failures
`es_unavailable` or `es_error`: report the error plainly, do not claim success and do not retry in a loop.
