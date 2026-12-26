import os

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    raise SystemExit('This check needs the embedding extra: pip install -e ".[embeddings]"')

load_dotenv()
ES_URL = os.getenv("ES_URL", "http://localhost:9200")
MODEL_PATH = os.getenv("EMBEDDING_MODEL_PATH", "models/e5-small")
INDEX = "smoke_vec_test"

es = Elasticsearch(ES_URL)
print("ES version:", es.info()["version"]["number"], "| health:", es.cluster.health()["status"])

model = SentenceTransformer(MODEL_PATH)
docs = [
    "Elasticsearch stores documents and supports full-text search with BM25.",
    "Cats like to sleep in the sun and play with balls of yarn.",
    "LangGraph builds stateful agents as graphs of nodes and edges.",
    "Vector search finds texts with similar meaning by comparing embeddings.",
]
vecs = model.encode([f"passage: {d}" for d in docs], normalize_embeddings=True)

if es.indices.exists(index=INDEX):
    es.indices.delete(index=INDEX)
es.indices.create(
    index=INDEX,
    settings={"number_of_shards": 1, "number_of_replicas": 0},
    mappings={"properties": {
        "text": {"type": "text"},
        "vec": {"type": "dense_vector", "dims": 384, "index": True,
                "similarity": "cosine", "index_options": {"type": "hnsw"}},
    }},
)
for i, (d, v) in enumerate(zip(docs, vecs)):
    es.index(index=INDEX, id=str(i), document={"text": d, "vec": v.tolist()})
es.indices.refresh(index=INDEX)

q = "How do I find semantically similar texts?"
qv = model.encode([f"query: {q}"], normalize_embeddings=True)[0].tolist()

print("\n== kNN (semantic) for:", q)
r = es.search(index=INDEX, knn={"field": "vec", "query_vector": qv, "k": 3, "num_candidates": 10}, size=3)
for h in r["hits"]["hits"]:
    print(f"  {h['_score']:.3f}  {h['_source']['text'][:70]}")

print("\n== BM25 for: 'graphs agents'")
r = es.search(index=INDEX, query={"match": {"text": "graphs agents"}}, size=3)
for h in r["hits"]["hits"]:
    print(f"  {h['_score']:.3f}  {h['_source']['text'][:70]}")

es.indices.delete(index=INDEX)
print("\ncleanup done")
