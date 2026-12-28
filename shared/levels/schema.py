from __future__ import annotations

from typing import Any

from shared.levels.embedder import DIMS, MODEL_NAME

L0, L1, L2 = "lab3_l0", "lab3_l1", "lab3_l2"
KW = {"type": "keyword"}
TXT = {"type": "text", "analyzer": "english"}
VEC = {"type": "dense_vector", "dims": DIMS, "index": True, "similarity": "cosine"}
META = {"embedding_model": MODEL_NAME, "dims": DIMS, "prefixes": ["passage: ", "query: "], "normalized": True}

MAPPINGS: dict[str, dict[str, Any]] = {
    L0: {"properties": {"document_id": KW, "path": KW, "folder": KW,
                        "title": {"type": "text", "analyzer": "english", "fields": {"raw": KW}},
                        "content_hash": KW, "bytes": {"type": "integer"}, "lines": {"type": "integer"},
                        "sections": {"type": "integer"}, "fragments": {"type": "integer"}}},
    L1: {"properties": {"document_id": KW, "path": KW, "folder": KW,
                        "title": {"type": "text", "analyzer": "english", "fields": {"raw": KW}},
                        "description": TXT, "summary": TXT, "summary_source": KW,
                        "toc_text": TXT, "structure_text": {"type": "text", "index": False},
                        "toc": {"type": "object", "enabled": False},
                        "summary_vector": VEC, "structure_vector": VEC}},
    L2: {"properties": {"fragment_id": KW, "document_id": KW, "path": KW, "folder": KW,
                        "section_idx": {"type": "integer"},
                        "section_title": {"type": "text", "analyzer": "english", "fields": {"raw": KW}},
                        "part": {"type": "integer"}, "start_line": {"type": "integer"},
                        "end_line": {"type": "integer"}, "prev_id": KW, "next_id": KW,
                        "text": TXT, "vector": VEC}},
}


def create_indices(es, reset: bool = False) -> None:
    for name, mapping in MAPPINGS.items():
        if reset:
            es.indices.delete(index=name, ignore_unavailable=True)
        if not es.indices.exists(index=name):
            es.indices.create(index=name, mappings={**mapping, "_meta": META},
                              settings={"number_of_shards": 1, "number_of_replicas": 0})
