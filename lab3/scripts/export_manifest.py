"""Export the frozen catalog manifest (document_id, path, title, content_hash) from the L0 index."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

OUT = Path("lab3/evidence/catalog_manifest.json")


def main() -> int:
    url = os.environ.get("ES_URL", "http://localhost:9200").rstrip("/")
    body = json.dumps({"size": 1000, "_source": ["document_id", "path", "title", "content_hash"]}).encode()
    req = urllib.request.Request(f"{url}/lab3_l0/_search", data=body, headers={"Content-Type": "application/json"})
    hits = json.load(urllib.request.urlopen(req))["hits"]["hits"]
    docs = sorted((h["_source"] for h in hits), key=lambda d: d["path"])
    OUT.write_text(json.dumps({"documents": len(docs), "items": docs}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(docs)} documents -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
