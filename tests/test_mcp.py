import json
import sys
import uuid

import pytest
from elasticsearch import Elasticsearch

from lab1.scripts.make_fixtures import build
from shared.catalog import upsert_document
from shared.config import ROOT, get_settings
from shared.mcp_bridge import McpBridge
from shared.tools import move

PATH = "data/cooking/borscht_recipe.txt"


def test_mcp_round_trip_through_a_real_server(tmp_path):
    settings = get_settings()
    es = Elasticsearch(settings.es_url, request_timeout=10)
    try:
        alive = es.ping()
    except Exception:  # noqa: BLE001
        alive = False
    if not alive:
        pytest.skip("Elasticsearch is not running: docker compose -f infra/docker-compose.yml up -d elasticsearch")

    root = tmp_path / "workspace"
    build(root, tmp_path / "session")
    assert move(root, "input/borscht_recipe.txt", PATH).ok
    upsert_document(root, path=PATH, category="cooking", moved_from="input/borscht_recipe.txt")

    index = f"test_mcp_{uuid.uuid4().hex[:10]}"
    bridge = McpBridge({"excerpts": {
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-m", "lab1.mcp_server"],
        "cwd": str(ROOT),
        "env": {"LAB1_WORKSPACE": str(root), "ES_INDEX": index, "ES_URL": settings.es_url},
    }})
    try:
        tools = {t.name: t for t in bridge.start()}
        assert set(tools) == {"upsert_excerpts", "search_excerpts", "update_document_path", "count_excerpts"}
        assert all(len(t.description) > 40 for t in tools.values())
        assert "$ref" not in json.dumps(tools["upsert_excerpts"].args_schema)

        def call(name, **args):
            return json.loads(tools[name].invoke(args))

        write_args = {"path": PATH, "excerpts": [{"start_line": 1, "end_line": 1, "summary": "title line"}]}
        first = call("upsert_excerpts", **write_args)
        assert first["ok"] and first["data"]["created"] == 1 and first["data"]["indexing_status"] == "indexed"
        again = call("upsert_excerpts", **write_args)
        assert again["ok"] and again["data"]["created"] == 0 and again["data"]["excerpts_for_document"] == 1

        found = call("search_excerpts", query="borscht")
        assert found["ok"] and found["data"]["hits"][0]["current_path"] == PATH
        assert call("count_excerpts", path=PATH)["data"]["count"] == 1
        assert call("count_excerpts")["data"]["count"] == 1
        assert call("update_document_path", path=PATH)["data"]["indexing_status"] == "indexed"

        bad = call("upsert_excerpts", path="data/none.md", excerpts=[{"start_line": 1, "end_line": 1}])
        assert not bad["ok"] and bad["error"]["code"] == "not_in_catalog"
    finally:
        bridge.close()
        es.options(ignore_status=[404]).indices.delete(index=index)
        es.close()
