from __future__ import annotations

import json
import re

from lab4.topics_agent import _text_of, open_topics_runtime
from shared.levels.tools import l2_read


def l0_by_path(rt, path: str) -> dict | None:
    hits = rt.es.search(index="lab3_l0", query={"term": {"path": path}}, size=1)["hits"]["hits"]
    return hits[0]["_source"] if hits else None


def read(rt, document_id: str, start: int, end: int) -> str:
    res = json.loads(l2_read(rt.corpus, document_id, start, end).to_json())
    return _text_of(res.get("data")) or json.dumps(res.get("data"), ensure_ascii=False)[:600]


def main() -> int:
    rt = open_topics_runtime("trace_open_report")
    try:
        listing = rt.es.search(index="lab3_l0", query={"prefix": {"path": "_reports/"}}, sort=[{"path": "asc"}],
                               size=50, _source=["document_id", "path", "title"])["hits"]["hits"]
        print("L0 folder _reports:")
        for h in listing:
            print(f"  {h['_source']['path']}  ({h['_source']['document_id']})")
        latest = l0_by_path(rt, "_reports/latest.md")
        if not latest:
            print("no latest.md in L0")
            return 1
        pointer = read(rt, latest["document_id"], 1, 20)
        print("\n--- _reports/latest.md ---\n" + pointer)
        link = re.search(r"\]\((topics_[^)]+\.md)\)", pointer)
        report = l0_by_path(rt, f"_reports/{link.group(1)}") if link else None
        if not report:
            print("the pointer does not lead to an indexed report")
            return 1
        print(f"\n--- {report['path']} (first 25 lines) ---\n" + read(rt, report["document_id"], 1, 25))
        return 0
    finally:
        rt.close()


if __name__ == "__main__":
    raise SystemExit(main())