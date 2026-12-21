"""Streamable HTTP MCP client forwarding the authenticated user's exact Bearer JWT."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import httpx
from google.genai import types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client


def _clean_json_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert MCP/Pydantic JSON Schema into Gemini-compatible OpenAPI subset."""
    if not isinstance(schema, dict):
        return {"type": "STRING"}

    # Unwrap anyOf: [T, {"type": "null"}] -> T (nullable)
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

    def __init__(self, session: ClientSession) -> None:
        self._session = session
        self._tools: list[Any] = []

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

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        """Execute an MCP tool and return (is_error, parsed_json_dict)."""
        result = await self._session.call_tool(name, arguments)
        if result.isError:
            text = result.content[0].text if result.content else ""
            # FastMCP may prepend "Error executing tool <name>: " before our JSON ToolError payload.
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
    async with httpx.AsyncClient(headers=headers, timeout=timeout_seconds) as http_client:
        async with streamable_http_client(
            mcp_server_url, http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                wrapper = MCPClientSessionWrapper(session)
                await wrapper.refresh_tools()
                yield wrapper
