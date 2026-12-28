# Remove a folder of ingested documents: catalog, L0/L1/L2 records, files. Refuses frozen manifest documents. Dry run by default.
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from elasticsearch import Elasticsearch

ROOT = Path("lab3/workspace")
INDICES = ["lab3_l0", "lab3_l1", "lab3_l2"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scope", help="folder under data/, for example observability")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--es", default=os.environ.get("ES_URL", "http://localhost:9200"))
    a = ap.parse_args()
    prefix = f"data/{a.scope.strip('/')}/"
    cat_path = ROOT / "catalog.json"
    raw = json.load(open(cat_path, encoding="utf-8"))
    box = raw["documents"]
    as_list = isinstance(box, list)
    docs = list(box) if as_list else list(box.values())
    manifest = json.load(open("lab3/evidence/corpus_manifest.json", encoding="utf-8"))
    frozen = set()
    for d in manifest["documents"]:
        frozen |= {d["path"], "data/" + d["path"], d["path"].removeprefix("data/")}
    target = [d for d in docs if d["current_path"].startswith(prefix)]
    protected = [d["current_path"] for d in target if d["current_path"] in frozen]
    if protected:
        print("refusing: frozen manifest documents in scope:", protected)
        return 2
    on_disk = {p.relative_to(ROOT).as_posix() for p in (ROOT / prefix).rglob("*") if p.is_file()}
    stray = sorted(on_disk - {d["current_path"] for d in target})
    print(f"catalog: {len(docs)} documents; in {prefix}: {len(target)}; files on disk not in catalog: {stray}")
    for d in target:
        print("  -", d["current_path"], d["document_id"])
    if not a.apply or not target:
        return 0
    es = Elasticsearch(a.es)
    for d in target:
        for idx in INDICES:
            r = es.delete_by_query(index=idx, refresh=True, query={"bool": {"should": [
                {"term": {"document_id": d["document_id"]}}, {"ids": {"values": [d["document_id"]]}}]}})
            print(f"  {d['current_path']} {idx}: deleted {r['deleted']}")
    shutil.rmtree(ROOT / prefix, ignore_errors=True)
    keep = [d for d in docs if d not in target]
    raw["documents"] = keep if as_list else {d["document_id"]: d for d in keep}
    tmp = str(cat_path) + ".tmp"
    json.dump(raw, open(tmp, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=2)
    os.replace(tmp, cat_path)
    print(f"catalog now has {len(keep)} documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
