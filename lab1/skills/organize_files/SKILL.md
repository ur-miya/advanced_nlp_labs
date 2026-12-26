---
name: organize_files
description: Inspect the input folder, choose topic folders, move documents into data/ and keep the catalog consistent. Use it when the user asks to organize, sort, rename or move files, or to process files that were added to input/.
---

# organize_files

## When to use
The user asks you to look at `input/`, sort documents into topic folders, move or rename a file inside `data/`, or process newly added files.

## Procedure
1. List `input/` and its subfolders with `ls`, and list `data/` to see the existing folders. Process only files that are still in `input/`: files that were already moved are never processed or copied again. Write down every file you found and make sure each one is read and moved.
2. Read every document before classifying it (`cat`; for a long file `head` and `tail` are enough). Decide the topic from the content, not from the file name.
3. Choose categories: lowercase slugs such as `machine_learning`. Reuse an existing folder when it fits and create at most one new folder per new topic. For a larger collection aim for three or more meaningful folders.
4. Ambiguous document: either ask the user one short question, or choose the best category and justify the choice in one sentence. Record the justification as `note` in `catalog_upsert`.
5. Move files with `move`, one call per file (several moves may run in the same step). Keep file names, but make them unique: two files with the same name from different folders need a distinguishing prefix such as the parent folder name.
6. Name conflict (`destination_exists`): use `data.suggested_destination` or ask the user. Never overwrite.
7. After the moves succeeded, call `catalog_upsert` for each file with `path`, `category` and `moved_from`. Do it in the step after the moves, never in the same step.
8. Empty files: move them to `data/unsorted/`, register them (the catalog adds a note automatically) and tell the user that there is nothing to index.
9. Exact duplicates: `catalog_upsert` returns `same_content_as`. Tell the user, keep both files and do not delete anything.
10. If a moved document is already indexed (catalog status `indexed` or `pending_sync`), load the `index_excerpts` skill and update the index path.
11. Finish with `ls input` to confirm what is left. A file that you listed at the start and that is still there was missed: handle it now and do not describe it as new. Then report which files went where, ambiguous choices, duplicates, conflicts and errors.

## Moving a file between data folders
Use `move` with the new destination, then `catalog_upsert` with the new `path`, the new `category` (the folder name) and `moved_from` set to the old path.
