"""Server-Sent Events (SSE) formatting utilities for streaming chat and live order tracking."""

from __future__ import annotations

import json
from typing import Any


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Serialize a typed SSE event frame (`event: <name>\\ndata: <json>\\n\\n`)."""
    encoded = json.dumps(data, default=str, separators=(",", ":"))
    return f"event: {event}\ndata: {encoded}\n\n"
