# Functional check of the Lab 3 navigation, search and scan tools without an LLM.
from __future__ import annotations

import json
from pathlib import Path

from elasticsearch import Elasticsearch

from lab3.scripts.build_index import WORKSPACE, doc_id
from shared.config import get_settings
from shared.levels.embedder import Embedder
from shared.levels import tools as T

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


def main() -> int:
    es = Elasticsearch(get_settings().es_url)
    c = T.Corpus(es, Embedder(), WORKSPACE)
    facts = {f["id"]: f for f in json.loads((EVIDENCE / "control_facts.json").read_text(encoding="utf-8"))["facts"]}
    rows: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        rows.append((name, bool(ok), detail))

    N_DOCS = len(__import__("json").load(open("lab3/workspace/catalog.json", encoding="utf-8"))["documents"])
    ov = T.l0_overview(c)
    check("l0_overview lists every catalog document", ov.ok and ov.data["documents"] == N_DOCS, str(ov.data["documents"]) if ov.ok else ov.error.message)
    pages, cur, seen = 0, None, []
    while True:
        r = T.l0_list(c, "", True, cur, 20)
        pages += 1
        seen += [d["path"] for d in r.data["documents"]]
        cur = r.data["next_cursor"]
        if r.data["done"]:
            break
    check("l0_list pages through all documents without gaps", len(seen) == N_DOCS and len(set(seen)) == N_DOCS and seen == sorted(seen), f"{pages} pages")

    f1 = facts["F1"]["expected"][0]
    for level in ("L1", "L2"):
        for method in ("fulltext", "grep", "vector"):
            q = facts["F2"]["question"] if method == "vector" else ("ERR-4721" if level == "L2" else "Checkpointing")
            r = T.search(c, level, method, q, limit=5)
            check(f"search {level}/{method} returns hits with ids and open hints",
                  r.ok and r.data["hits"] and all(h["document_id"] and h["open"] for h in r.data["hits"]),
                  f"{len(r.data['hits']) if r.ok else r.error.message} hits")
    g = T.search(c, "L2", "grep", "ERR-4721")
    h = g.data["hits"][0] if g.ok and g.data["hits"] else {}
    check("grep L2 finds ERR-4721 at the exact line", h.get("path") == f1["path"] and h.get("line") == f1["line"], str(h.get("line")))
    g2 = T.search(c, "L2", "grep", "err-4721", case_sensitive=True)
    check("grep honours case_sensitive (no hit for lower case)", g2.ok and not g2.data["hits"])
    g3 = T.search(c, "L2", "grep", "ERR-47(21|12)", regex=True)
    check("grep regex finds both ERR codes", g3.ok and len(g3.data["hits"]) == 2, str(len(g3.data["hits"])) if g3.ok else "")

    l1 = T.l1_read(c, doc_id(f1["path"]))
    toc = l1.data["toc"] if l1.ok else []
    sec = next((t for t in toc if t["start_line"] <= f1["line"] <= t["end_line"]), None)
    check("L0->L1: toc section contains the fact line", sec is not None)
    rd = T.l2_read(c, doc_id(f1["path"]), sec["start_line"], sec["end_line"]) if sec else None
    check("L1->L2: l2_read returns the fact sentence", rd and rd.ok and f1["text"] in rd.data["text"])
    fr = T.l2_fragment(c, sec["fragment_id"], 1) if sec else None
    check("l2_fragment returns neighbours and the way back to L1", fr and fr.ok and fr.data["after"] and "l1_read" in fr.data["back"])

    f4 = facts["F4"]
    expected = sorted(e["path"] for e in f4["expected"])
    for method in ("grep", "fulltext"):
        cur, got, pages = None, [], 0
        while True:
            r = T.scan(c, "L2", method, "LEGACY-MARKER-7F3", folder="operations/runbooks", cursor=cur, page_size=3)
            pages += 1
            got += [h["path"] for h in r.data["hits"]]
            cur = r.data["next_cursor"]
            if r.data["done"]:
                break
        check(f"scan L2/{method} over operations/runbooks finds exactly the 7 documents over {pages} pages",
              sorted(set(got)) == expected and pages >= 3, f"{sorted(set(got)) == expected}, hits {len(got)}")
    v = T.scan(c, "L2", "vector", "x")
    check("scan refuses the vector method", (not v.ok) and v.error.code == "method_not_allowed")
    s = T.search(c, "L2", "grep", "LEGACY-MARKER-7F3", folder="operations/runbooks", limit=3)
    check("search is limited (3 of 7) and says so; scan is the way to the rest", s.ok and len(s.data["hits"]) == 3 and s.truncated)
    check("scan L1/grep reaches every document in a one-folder scope",
          T.scan(c, "L1", "grep", "Runbook", folder="operations/runbooks", page_size=100).data["documents_scanned_this_page"] == 12)
    bad = T.l2_read(c, "no-such-id")
    check("unknown id is an observation, not an exception", (not bad.ok) and bad.error.code == "not_found")

    lines = ["# Tools check", ""] + [f"- {'PASS' if ok else 'FAIL'}: {n}" + (f" ({d})" if d else "") for n, ok, d in rows]
    failed = sum(1 for _, ok, _ in rows if not ok)
    lines += ["", f"- failed: {failed} of {len(rows)}"]
    tmp = EVIDENCE / "tools_check.md.tmp"
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(EVIDENCE / "tools_check.md")
    print("\n".join(lines))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
