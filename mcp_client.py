"""MCP HTTP client — web app talks to the MCP server, not Python imports."""

from __future__ import annotations

import json
import os
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from prefab_ui.app import PrefabApp

MCP_URL = os.getenv("MCP_URL", "http://127.0.0.1:8000/mcp")


def _unwrap_error(exc: BaseException) -> str:
    """Flatten ExceptionGroup / TaskGroup wrappers into a readable message."""
    if isinstance(exc, BaseExceptionGroup):
        parts = [_unwrap_error(sub) for sub in exc.exceptions]
        return "; ".join(p for p in parts if p)
    cause = exc.__cause__ or exc.__context__
    if cause and str(exc) in {"unhandled errors in a TaskGroup (1 sub-exception)", ""}:
        return _unwrap_error(cause)
    return str(exc).strip() or exc.__class__.__name__


def _tool_result_data(result: Any) -> Any:
    if result.isError:
        message = result.content[0].text if result.content else "MCP tool error"
        raise RuntimeError(message)

    if result.structuredContent is not None:
        data = result.structuredContent
        if isinstance(data, dict) and "result" in data:
            return data["result"]
        return data

    if result.content:
        text = result.content[0].text
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    return None


async def call_tool(name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call an MCP tool on the running server."""
    arguments = arguments or {}
    try:
        async with streamablehttp_client(MCP_URL) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments=arguments)
                return _tool_result_data(result)
    except Exception as exc:
        raise RuntimeError(f"MCP tool {name!r} failed: {_unwrap_error(exc)}") from exc


async def call_tool_prefab(name: str, arguments: dict[str, Any] | None = None) -> PrefabApp:
    """Call a Prefab UI tool and return a PrefabApp instance."""
    data = await call_tool(name, arguments)
    return PrefabApp.from_json(data)
