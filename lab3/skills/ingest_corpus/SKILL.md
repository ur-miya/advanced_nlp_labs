---
name: ingest_corpus
description: Register documents in the catalog, write a title, description and summary for each, and index them into the L0/L1/L2 corpus through MCP. Use when the task asks to ingest, organize or index a folder of documents.
---

# ingest_corpus

## Tools
`ls`, `read_range`, `move`, `catalog_upsert`, `index_document` and `level_counts` (MCP server over Elasticsearch), `l0_overview`, `l0_list`, `l1_read`.

## Procedure (one document at a time)
1. List the scope with `ls`. Documents already under `data/` are organized; files in `input/` must first be moved into `data/<folder>/` (skill `organize_files`).
2. `catalog_upsert(path, category)` for the file. The category is a lowercase slug: the folder path with `/` replaced by `_`. After a move pass `moved_from`.
3. Read the file with `read_range(path, 1, 120)` and continue from `next_start` while the file is longer. Never try to read it in one call.
4. Write in English: a title, a one-sentence description (10-300 characters) and a summary of 2-3 sentences (20-800 characters) about the real content. Do not copy long passages.
5. Call `index_document(path, title, description, summary)`. The server splits the file into L2 fragments and stores L0, L1 and L2 itself. Success returns `indexing_status` = `indexed` and the number of fragments.
6. Empty files: skip them and say so in the final answer.

## Failures
`stale_catalog`: call `catalog_upsert` again and repeat. `es_unavailable` or `es_error`: report it plainly, do not claim success and do not loop. Already indexed documents may be indexed again safely.

## Finish
Check `level_counts` and answer briefly: how many documents were indexed, the fragment count of each and anything skipped.
