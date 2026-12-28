from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from lab3 import ingest_runner as R


def _scopes(workspace: Path) -> list[str]:
    return sorted(p.name for p in (workspace / "data").iterdir() if p.is_dir())


def cmd_ingest(a: argparse.Namespace) -> int:
    rt = R.open_runtime(a.tag, working_limit=a.working_limit, max_tokens=a.max_tokens, fresh=a.fresh)
    code = 0
    try:
        hashes = R.manifest_hashes()
        if a.new_folder:
            src = Path(a.new_folder).resolve()
            files = sorted(p for p in src.rglob("*") if p.is_file())
            if not files:
                print("error: the folder has no files", file=sys.stderr)
                return 2
            known = R.catalog_status(rt.workspace)
            seen: set[str] = set()
            fresh_files, pending = [], []
            for p in files:
                h = R.sha256_file(p)
                if h in seen:
                    print(f"skipped {p.name} (duplicate inside the folder)")
                    continue
                seen.add(h)
                if h in known:
                    doc_id, status, path = known[h]
                    if status == "indexed":
                        print(f"skipped {p.name} (already ingested as {doc_id})")
                    else:
                        print(f"pending {p.name}: registered as {doc_id} ({status}), not copied again")
                        pending.append(path)
                    continue
                fresh_files.append(p)
            files = fresh_files
            if pending and not a.resume:
                print("error: documents are registered but not indexed; continue the interrupted task with --resume TASK_ID",
                      file=sys.stderr)
                return 1
            if not files and not pending:
                print("nothing to ingest: every file is already in the catalog")
                return 0
            expected = len(files) + len(pending)
            for p in files:
                shutil.copy2(p, rt.workspace / "input" / p.name)
            existing = _scopes(rt.workspace)
            before = {p for p in R.scope_files(rt.workspace, "")}
            goal = R.input_goal(existing, len(files))

            def check() -> str | None:
                left = [p.name for p in (rt.workspace / "input").iterdir() if p.is_file()]
                new = [p for p in R.scope_files(rt.workspace, "") if p not in before] + pending
                if left:
                    return f"input/ still holds {left[:3]}"
                done = R.indexed_check(rt.workspace, new)()
                return done or (None if len(new) >= expected else f"only {len(new)} of {expected} documents arrived in data/")

            final = R.run_task_for(rt, goal, check, resume_id=a.resume)
            print(final.status.value, final.status_reason)
            new = [p for p in R.scope_files(rt.workspace, "") if p not in before] + pending
            code = R.post_check(rt, new, hashes, "new_folder") if final.status.value == "completed" else 1
        else:
            scopes = [a.folder] if a.folder else _scopes(rt.workspace)
            for scope in scopes:
                paths = R.scope_files(rt.workspace, scope)
                if not paths:
                    print(f"{scope}: nothing to ingest")
                    continue
                if not a.resume and R.indexed_check(rt.workspace, paths)() is None:
                    print(f"== {scope}: already indexed, skipped")
                    code = R.post_check(rt, paths, hashes, scope.replace("/", "_")) or code
                    continue
                print(f"== {scope}: {len(paths)} documents", flush=True)
                final = R.run_task_for(rt, R.folder_goal(scope, paths), R.indexed_check(rt.workspace, paths),
                                       resume_id=a.resume)
                print(final.status.value, final.status_reason, f"tokens={final.usage}")
                if final.status.value != "completed":
                    print(f"stopped; continue with: python -m lab3.cli ingest --folder {scope} --resume {final.task_id}")
                    return 1
                code = R.post_check(rt, paths, hashes, scope.replace("/", "_")) or code
                a.resume = None
    finally:
        rt.close()
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab3.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="ingest a corpus folder under data/ or a new folder through input/")
    g = ing.add_mutually_exclusive_group()
    g.add_argument("--folder", help="folder under data/, for example agents or operations/runbooks (default: all)")
    g.add_argument("--new-folder", help="a directory with new files: they are copied to input/ and organized by the agent")
    ing.add_argument("--tag", default="ingest")
    ing.add_argument("--fresh", action="store_true", help="wipe catalog, indices and task state first")
    ing.add_argument("--resume", help="task_id of a paused task to continue")
    ing.add_argument("--working-limit", type=int, default=32768)
    ing.add_argument("--max-tokens", type=int, default=2048)
    ing.set_defaults(func=cmd_ingest)
    chat = sub.add_parser("chat", help="conversational main agent with deep and exhaustive subagents")
    chat.add_argument("--tag", default="main")
    chat.add_argument("--script", nargs="+", help="replay user turns from text files (# starts a comment)")
    chat.add_argument("--new-session", action="store_true")
    chat.add_argument("--working-limit", type=int, default=32768)
    chat.add_argument("--max-tokens", type=int, default=2048)
    chat.add_argument("--turn-budget", type=int, default=400_000, help="token budget of one turn, subagents included")
    chat.set_defaults(func=lambda ns: __import__("lab3.chat", fromlist=["main"]).main(ns))
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
