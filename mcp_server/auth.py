"""Per-request JWT bearer authentication middleware for the Streamable HTTP MCP server.

Security design:
- Validates Authorization: Bearer <jwt> on EVERY HTTP request to the MCP endpoint.
- Accepts tokens minted by both /api/v1/auth/login and POST /api/eval/token.
- Verifies JWT signature, expiration, required claims, token_type, and live active user in DB.
- Binds ONLY the verified user UUID into a task-local ContextVar (never shared across requests).
- Tool calls ALWAYS open their own short-lived SQLAlchemy Session and reload the user from DB.
- LLM-supplied user_id arguments are never accepted anywhere.
"""

from __future__ import annotations

import json
import uuid
from contextvars import ContextVar

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app.core.security import decode_access_token
from backend.app.db.session import SessionLocal
from backend.app.models.user import User

_authenticated_user_id: ContextVar[uuid.UUID | None] = ContextVar(
    "mcp_authenticated_user_id", default=None
)


def get_authenticated_user_id() -> uuid.UUID:
    uid = _authenticated_user_id.get()
    if uid is None:
        raise PermissionError("Unauthenticated MCP request context.")
    return uid


def load_authenticated_user(db: Session) -> User:
    """Reload the verified user and profile from PostgreSQL inside the caller's session."""
    uid = get_authenticated_user_id()
    user = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.id == uid)
    )
    if user is None or not user.is_active or user.profile is None:
        raise PermissionError("Authenticated user account is inactive or missing.")
    return user


def _verify_bearer_user(auth_header: str | None) -> uuid.UUID | None:
    if not auth_header:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    token = parts[1].strip()
    try:
        payload = decode_access_token(token)
        uid = uuid.UUID(str(payload.get("sub")))
    except (jwt.PyJWTError, ValueError, TypeError):
        return None

    with SessionLocal() as db:
        is_active = db.scalar(select(User.is_active).where(User.id == uid))
        if not is_active:
            return None
    return uid


async def _send_json_error(
    send: Send, status_code: int, code: str, message: str
) -> None:
    body = json.dumps({"error": {"code": code, "message": message}}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if status_code == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class JWTBearerAuthMiddleware:
    """Pure ASGI middleware protecting the MCP endpoint with strict per-request JWT auth."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        protected_path: str = "/mcp",
        public_paths: frozenset[str] = frozenset({"/health"}),
    ) -> None:
        self.app = app
        self.protected_path = protected_path.rstrip("/") or "/mcp"
        self.public_paths = public_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "").rstrip("/") or "/"
        if path in self.public_paths:
            await self.app(scope, receive, send)
            return

        if path == self.protected_path or path.startswith(self.protected_path + "/"):
            auth_header: str | None = None
            for k, v in scope.get("headers", []):
                if k.lower() == b"authorization":
                    auth_header = v.decode("latin-1")
                    break

            if not auth_header:
                await _send_json_error(
                    send,
                    401,
                    "AUTHENTICATION_REQUIRED",
                    "Missing Authorization Bearer token.",
                )
                return

            uid = _verify_bearer_user(auth_header)
            if uid is None:
                await _send_json_error(
                    send,
                    401,
                    "INVALID_OR_EXPIRED_TOKEN",
                    "Invalid, expired, or forged authentication token.",
                )
                return

            token = _authenticated_user_id.set(uid)
            try:
                await self.app(scope, receive, send)
            finally:
                _authenticated_user_id.reset(token)
            return

        await _send_json_error(send, 404, "NOT_FOUND", "Endpoint not found.")
