import os
import sys
import httpx

BASE = os.getenv("SEARXNG_URL", "http://localhost:8888")
QUERIES = [
    "retrieval augmented generation overview",
    "LangGraph checkpointer persistence",
    "Elasticsearch dense_vector kNN search",
]
UA = {"User-Agent": "Mozilla/5.0"}

ok = bad = 0
for q in QUERIES:
    r = httpx.get(f"{BASE}/search", params={"q": q, "format": "json"}, timeout=30)
    d = r.json()
    results = d.get("results", [])
    print(f"\n== {q!r}: http={r.status_code} results={len(results)} unresponsive={d.get('unresponsive_engines')}")
    for x in results[:4]:
        u = x["url"]
        try:
            p = httpx.get(u, timeout=15, follow_redirects=True, headers=UA)
            print(f"  {p.status_code} {len(p.text):>8}  {u[:90]}")
            ok += p.status_code == 200
            bad += p.status_code != 200
        except Exception as e:
            print(f"  ERR {type(e).__name__}  {u[:90]}")
            bad += 1

print(f"\nTOTAL pages: ok={ok} bad={bad}")
sys.exit(0 if ok >= 7 else 1)
