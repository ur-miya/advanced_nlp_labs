import time
import httpx

HOSTS = [
    "https://weaviate.io/blog/introduction-to-rag",
    "https://hai.stanford.edu/ai-definitions/what-is-rag",
    "https://docs.langchain.com/oss/python/langgraph/persistence",
    "https://arxiv.org/abs/2005.11401",
    "https://github.com/langchain-ai/langgraph",
    "https://en.wikipedia.org/wiki/Retrieval-augmented_generation",
]
UA = {"User-Agent": "Mozilla/5.0"}
t = httpx.Timeout(connect=20, read=60, write=20, pool=20)

for u in HOSTS:
    s = time.time()
    try:
        r = httpx.get(u, timeout=t, follow_redirects=True, headers=UA)
        print(f"{r.status_code} {len(r.text):>8} {time.time()-s:5.1f}s {u[:70]}")
    except Exception as e:
        print(f"ERR {type(e).__name__:<14} {time.time()-s:5.1f}s {u[:70]}")
