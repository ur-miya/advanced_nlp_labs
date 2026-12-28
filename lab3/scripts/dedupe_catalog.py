# Remove catalog duplicates (same content_hash): catalog entry, files, and L0/L1/L2 records. Dry run by default.
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

from elasticsearch import Elasticsearch

ROOT = Path("lab3/workspace")
INDICES = ["lab3_l0", "lab3_l1", "lab3_l2"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--es", default=os.environ.get("ES_URL", "http://localhost:9200"))
    a = ap.parse_args()
    cat_path = ROOT / "catalog.json"
    raw = json.load(open(cat_path, encoding="utf-8"))
    box = raw["documents"]
    as_list = isinstance(box, list)
    cat = {d["document_id"]: d for d in box} if as_list else dict(box)
    assert all(k == v["document_id"] for k, v in cat.items()), "catalog entries are not keyed by document_id"
    manifest = json.load(open("lab3/evidence/corpus_manifest.json", encoding="utf-8"))
    frozen = set()
    for d in manifest["documents"]:
        frozen |= {d["path"], "data/" + d["path"], d["path"].removeprefix("data/")}
    groups = defaultdict(list)
    for doc in cat.values():
        groups[doc["content_hash"]].append(doc)
    drop = []
    for h, docs in groups.items():
        if len(docs) > 1:
            docs.sort(key=lambda d: (len(d["current_path"]), d["current_path"]))
            extra = [d for d in docs[1:] if d["current_path"] not in frozen]
            if not extra:
                print(f"hash {h[:12]}: frozen in the manifest, kept: {[d['current_path'] for d in docs]}")
                continue
            print(f"hash {h[:12]}: keep {docs[0]['current_path']}  drop {[d['current_path'] for d in extra]}")
            drop += extra
    print(f"catalog: {len(cat)} documents, {len(drop)} duplicates to remove")
    if not a.apply or not drop:
        return 0
    es = Elasticsearch(a.es)
    for d in drop:
        for idx in INDICES:
            q = {"bool": {"should": [{"term": {"document_id": d["document_id"]}}, {"ids": {"values": [d["document_id"]]}}]}}
            r = es.delete_by_query(index=idx, query=q, refresh=True)
            print(f"  {d['current_path']} {idx}: deleted {r['deleted']}")
        f = ROOT / d["current_path"]
        if f.exists():
            f.unlink()
        cat.pop(d["document_id"])
    raw["documents"] = list(cat.values()) if as_list else cat
    tmp = str(cat_path) + ".tmp"
    json.dump(raw, open(tmp, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=2)
    os.replace(tmp, cat_path)
    print(f"catalog now has {len(cat)} documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
