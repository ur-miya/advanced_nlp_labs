---
name: index_excerpts
description: Select exact excerpts of documents, store them with metadata in Elasticsearch through MCP, search them, verify hits against the source file and keep index paths in sync after a move. Use it when the user asks to index files, put them into Elastic, search the index, or when an indexed document was moved.
---

# index_excerpts

## Tools
`upsert_excerpts`, `search_excerpts`, `update_document_path` and `count_excerpts` (an MCP server over Elasticsearch).

## Indexing procedure
1. Index only what the user asked for: selected files, a folder or the whole collection. Resolve names with `ls`; documents live under `data/`.
2. Read each file (`cat`) and note the line numbers (1-based, inclusive).
3. Choose self-contained excerpts: a section, a paragraph or a list, usually 3-40 lines. A tiny file may be a single excerpt. Never index a long file as one excerpt. For an empty file report that there is nothing to index. Every range must contain text: blank lines are rejected with `empty_excerpt`.
4. Call `upsert_excerpts` with `path` and `excerpts=[{start_line, end_line, summary}]`: only line ranges and a one-sentence summary. The server copies the exact text itself.
5. The document must be in the catalog. `not_in_catalog`: organize the file first (skill `organize_files`). `stale_catalog`: the file changed; call `catalog_upsert` for it and repeat.
6. Re-indexing an unchanged file with the same ranges is safe (same keys, no duplicates). To show that nothing changed, compare `count_excerpts` before and after.
7. Report which documents were indexed, how many excerpts each has and the resulting catalog status.

## Search procedure
1. Call `search_excerpts` with a short keyword query; optional `category` and `limit`.
2. Present text, path and lines from the hit. To show the source, open the file with `cat` or `head` at the returned path around `start_line` and `end_line`.
3. A hit is a lead, not proof: quote only what the excerpt or the file actually says. If nothing is found, say so.

## After moving an indexed document
1. `move`, then `catalog_upsert` with `moved_from` (the status becomes `pending_sync`).
2. Call `update_document_path` with the NEW path. Only when it returns `indexing_status` equal to `indexed` say that the index is up to date.
3. If it fails (for example `es_unavailable`), say that the index still has the old path. The catalog keeps `pending_sync`; repeat `update_document_path` when Elasticsearch is back.

## Failures
`es_unavailable` or `es_error`: report the error plainly, do not claim success and do not retry in a loop. File organization may continue. A document whose first indexing failed has the status `failed` in the catalog and can be retried later.
