from __future__ import annotations

import asyncio
import concurrent.futures
import threading
from contextlib import AsyncExitStack
from typing import Any

from langchain_core.tools import StructuredTool

from shared.results import ToolResult


def _to_text(result: Any) -> str:
    if isinstance(result, tuple):
        result = result[0]
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "".join(b if isinstance(b, str) else str(b.get("text", "")) for b in result if isinstance(b, (str, dict)))
    return str(result)


def _inline_refs(schema: dict) -> dict:
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                target = walk(defs.get(ref.split("/")[-1], {}))
                return {**target, **{k: walk(v) for k, v in node.items() if k != "$ref"}}
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


class McpBridge:
    def __init__(self, connections: dict[str, dict[str, Any]], *, start_timeout: float = 60.0,
                 call_timeout: float = 60.0) -> None:
        self._connections = connections
        self._start_timeout = start_timeout
        self._call_timeout = call_timeout
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="mcp-bridge", daemon=True)
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._stop: asyncio.Event | None = None
        self._async_tools: list[Any] = []
        self._future: concurrent.futures.Future | None = None
        self._closed = False

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    async def _serve(self) -> None:
        from langchain_mcp_adapters.client import MultiServerMCPClient
        from langchain_mcp_adapters.tools import load_mcp_tools

        self._stop = asyncio.Event()
        try:
            client = MultiServerMCPClient(self._connections)
            async with AsyncExitStack() as stack:
                for name in self._connections:
                    session = await stack.enter_async_context(client.session(name))
                    self._async_tools.extend(await load_mcp_tools(session))
                self._ready.set()
                await self._stop.wait()
        except BaseException as exc:  # noqa: BLE001
            self._error = exc
            raise
        finally:
            self._ready.set()

    def start(self) -> list[StructuredTool]:
        self._thread.start()
        self._future = asyncio.run_coroutine_threadsafe(self._serve(), self._loop)
        if not self._ready.wait(self._start_timeout):
            self.close()
            raise TimeoutError("MCP servers did not start in time")
        if self._error is not None:
            error = self._error
            self.close()
            raise RuntimeError(f"MCP startup failed: {type(error).__name__}: {error}")
        return [self._wrap(tool) for tool in self._async_tools]

    def _wrap(self, tool: Any) -> StructuredTool:
        loop, timeout = self._loop, self._call_timeout
        schema = tool.args_schema
        if isinstance(schema, dict):
            schema = _inline_refs(schema)

        def call(**kwargs: Any) -> str:
            future = asyncio.run_coroutine_threadsafe(tool.ainvoke(kwargs), loop)
            try:
                return _to_text(future.result(timeout=timeout))
            except (TimeoutError, concurrent.futures.TimeoutError):
                future.cancel()
                return ToolResult.fail("mcp_timeout", f"the MCP tool {tool.name!r} did not answer in {timeout:.0f} s").to_json()
            except Exception as exc:  # noqa: BLE001
                return ToolResult.fail("mcp_error", f"{type(exc).__name__}: {exc}").to_json()

        return StructuredTool.from_function(
            func=call, name=tool.name, description=tool.description or tool.name, args_schema=schema
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._future is not None:
            try:
                self._future.result(timeout=10)
            except BaseException:  # noqa: BLE001
                pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)
