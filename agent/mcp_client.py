"""Streamable HTTP MCP client forwarding the authenticated user's exact Bearer JWT.

Optimizations & reliability (Phase 8):
- Global read-only `tools/list` schema cache (TTL 300s, keyed by mcp_server_url).
  Tool schemas are static public metadata; user carts, prices, tokens, and order
  status are NEVER cached.
- Strict TLS verification always enabled (`verify=True`).
- Bounded retries with exponential backoff + jitter for safe READ-ONLY MCP calls
  ONLY (`search_restaurants`, `get_menu`, `view_cart`, `track_order`).
  Mutating / order-placement / cancellation tools are NEVER auto-retried.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
from google.genai import types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

READ_ONLY_MCP_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "view_cart",
        "track_order",
    }
)

_RETRYABLE_EXC_TYPES = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
    httpx.RemoteProtocolError,
)

# Public, non-user-specific MCP tool schema cache: url -> (expires_monotonic, list[Tool])
_SCHEMA_CACHE_TTL_SECONDS = 300.0
_TOOL_SCHEMA_CACHE: dict[str, tuple[float, list[Any]]] = {}


def clear_tool_schema_cache() -> None:
    _TOOL_SCHEMA_CACHE.clear()


def _get_cached_tools(mcp_server_url: str) -> list[Any] | None:
    entry = _TOOL_SCHEMA_CACHE.get(mcp_server_url)
    if not entry:
        return None
    expires_at, tools = entry
    if time.monotonic() >= expires_at:
        _TOOL_SCHEMA_CACHE.pop(mcp_server_url, None)
        return None
    return tools


def _set_cached_tools(mcp_server_url: str, tools: list[Any]) -> None:
    _TOOL_SCHEMA_CACHE[mcp_server_url] = (
        time.monotonic() + _SCHEMA_CACHE_TTL_SECONDS,
        list(tools),
    )


def _is_retryable_network_error(exc: BaseException) -> bool:
    if isinstance(exc, _RETRYABLE_EXC_TYPES):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_is_retryable_network_error(sub) for sub in exc.exceptions)
    return False


def _clean_json_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert MCP/Pydantic JSON Schema into Gemini-compatible OpenAPI subset."""
    if not isinstance(schema, dict):
        return {"type": "STRING"}

    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        nullable = len(non_null) < len(schema["anyOf"])
        if non_null:
            cleaned = _clean_json_schema_for_gemini(non_null[0])
            if nullable:
                cleaned["nullable"] = True
            if "description" in schema and "description" not in cleaned:
                cleaned["description"] = schema["description"]
            return cleaned

    out: dict[str, Any] = {}
    allowed_types = {"object", "string", "integer", "number", "boolean", "array"}
    raw_type = schema.get("type")
    if isinstance(raw_type, str) and raw_type.lower() in allowed_types:
        out["type"] = raw_type.lower()
    if "description" in schema and isinstance(schema["description"], str):
        out["description"] = schema["description"]
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = schema["enum"]
    if "properties" in schema and isinstance(schema["properties"], dict):
        out["properties"] = {
            k: _clean_json_schema_for_gemini(v)
            for k, v in schema["properties"].items()
            if k != "user_id"
        }
    if "required" in schema and isinstance(schema["required"], list):
        req = [r for r in schema["required"] if r != "user_id"]
        if req:
            out["required"] = req
    if "items" in schema and isinstance(schema["items"], dict):
        out["items"] = _clean_json_schema_for_gemini(schema["items"])
    return out or {"type": "OBJECT"}


def mcp_tools_to_gemini_declarations(
    mcp_tools: list[Any], *, exclude_names: set[str] | None = None
) -> list[types.FunctionDeclaration]:
    """Convert dynamic MCP tools/list metadata into Gemini FunctionDeclaration objects."""
    excluded = exclude_names or set()
    declarations: list[types.FunctionDeclaration] = []
    for tool in mcp_tools:
        if tool.name in excluded:
            continue
        raw_schema = dict(getattr(tool, "inputSchema", None) or {"type": "object", "properties": {}})
        cleaned_schema = _clean_json_schema_for_gemini(raw_schema)
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=getattr(tool, "description", None) or "",
                parameters_json_schema=cleaned_schema,
            )
        )
    return declarations


class MCPClientSessionWrapper:
    """Thin per-turn wrapper around an authenticated Streamable HTTP MCP ClientSession."""

    def __init__(self, session: ClientSession, *, cached_tools: list[Any] | None = None) -> None:
        self._session = session
        self._tools: list[Any] = list(cached_tools) if cached_tools else []

    @property
    def tools(self) -> list[Any]:
        return self._tools

    @property
    def tool_names(self) -> set[str]:
        return {t.name for t in self._tools}

    async def refresh_tools(self) -> list[Any]:
        res = await self._session.list_tools()
        self._tools = list(res.tools)
        return self._tools

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        max_read_retries: int = 2,
    ) -> tuple[bool, dict[str, Any]]:
        """Execute an MCP tool and return (is_error, parsed_json_dict).

        Only safe READ-ONLY tools are retried on transient TLS/connection errors.
        Mutating tools (place_order, approve_high_value_order, cart writes, cancel_order)
        are NEVER automatically retried.
        """
        attempts = (1 + max_read_retries) if name in READ_ONLY_MCP_TOOLS else 1
        result = None
        for attempt in range(attempts):
            try:
                result = await self._session.call_tool(name, arguments)
                break
            except Exception as exc:
                if attempt < attempts - 1 and _is_retryable_network_error(exc):
                    backoff = (0.4 * (2**attempt)) + random.uniform(0.0, 0.25)
                    await asyncio.sleep(backoff)
                    continue
                raise

        assert result is not None
        if result.isError:
            text = result.content[0].text if result.content else ""
            candidates = [text]
            brace_idx = text.find("{")
            if brace_idx > 0:
                candidates.append(text[brace_idx:])
            for cand in candidates:
                try:
                    parsed = json.loads(cand)
                    if isinstance(parsed, dict):
                        return True, parsed
                except (ValueError, TypeError):
                    continue
            return True, {"code": "TOOL_ERROR", "message": text or "Tool execution failed."}

        if result.structuredContent:
            return False, dict(result.structuredContent)
        if result.content:
            raw_text = result.content[0].text
            try:
                parsed = json.loads(raw_text)
                return False, parsed if isinstance(parsed, dict) else {"result": parsed}
            except (ValueError, TypeError):
                return False, {"result": raw_text}
        return False, {}


@asynccontextmanager
async def open_user_mcp_session(
    mcp_server_url: str,
    bearer_token: str,
    *,
    timeout_seconds: float = 30.0,
):
    """Open an isolated per-request Streamable HTTP MCP session bound to caller's JWT."""
    headers = {"Authorization": f"Bearer {bearer_token}"}
    # Strict TLS verification enabled (verify=True); retries handle transient edge TLS handshakes.
    transport = httpx.AsyncHTTPTransport(retries=3, verify=True)
    limits = httpx.Limits(max_connections=4, max_keepalive_connections=1)
    async with httpx.AsyncClient(
        headers=headers,
        timeout=timeout_seconds,
        transport=transport,
        limits=limits,
        verify=True,
    ) as http_client:
        async with streamable_http_client(
            mcp_server_url, http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                cached = _get_cached_tools(mcp_server_url)
                wrapper = MCPClientSessionWrapper(session, cached_tools=cached)
                if not cached:
                    tools = await wrapper.refresh_tools()
                    _set_cached_tools(mcp_server_url, tools)
                yield wrapper
