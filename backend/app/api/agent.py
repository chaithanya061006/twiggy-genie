"""Authenticated chat, SSE streaming, conversation memory, and live order tracking APIs."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from agent.consent import to_public_pending_summary
from agent.memory import (
    delete_user_conversation,
    get_user_conversation_detail,
    list_user_conversations,
)
from agent.orchestrator import TwiggyGenieOrchestrator
from agent.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationSummary,
)
from agent.streaming import format_sse_event
from backend.app.api.deps import bearer_scheme, get_current_user
from backend.app.core.config import get_settings
from backend.app.core.constants import ORDER_STATUS_CANCELLED, ORDER_STATUS_DELIVERED
from backend.app.db.session import SessionLocal, get_db
from backend.app.models.user import User
from backend.app.services import commerce as commerce_svc

router = APIRouter(tags=["agent"])


def get_orchestrator() -> TwiggyGenieOrchestrator:
    return TwiggyGenieOrchestrator()


def _extract_raw_bearer(
    credentials: HTTPAuthorizationCredentials | None,
) -> str:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return credentials.credentials


@router.post("/agent/chat", response_model=ChatResponse)
async def agent_chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    orchestrator: TwiggyGenieOrchestrator = Depends(get_orchestrator),
) -> ChatResponse:
    token = _extract_raw_bearer(credentials)
    try:
        response, _events = await orchestrator.run_turn(
            db=db,
            user=current_user,
            bearer_token=token,
            user_message=payload.message,
            conversation_id=payload.conversation_id,
        )
        return response
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from None


@router.post("/agent/chat/stream")
async def agent_chat_stream(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    orchestrator: TwiggyGenieOrchestrator = Depends(get_orchestrator),
) -> StreamingResponse:
    token = _extract_raw_bearer(credentials)

    # Validate conversation ownership before starting SSE stream
    if payload.conversation_id is not None:
        try:
            get_user_conversation_detail(db, current_user.id, payload.conversation_id)
        except PermissionError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            ) from None

    async def _gen() -> AsyncIterator[str]:
        async for frame in orchestrator.stream_turn(
            db=db,
            user=current_user,
            bearer_token=token,
            user_message=payload.message,
            conversation_id=payload.conversation_id,
        ):
            if await request.is_disconnected():
                break
            yield frame

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/agent/conversations", response_model=list[ConversationSummary])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    convs = list_user_conversations(db, current_user.id)
    return [
        ConversationSummary(
            id=c.id,
            title=c.title,
            turn_count=c.turn_count,
            preferences=dict(c.preferences_json or {}),
            has_pending_confirmation=bool(c.pending_action_json),
            usage=dict(c.usage_json or {}),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


@router.get("/agent/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    try:
        c = get_user_conversation_detail(db, current_user.id, conversation_id)
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from None
    return ConversationDetailResponse(
        id=c.id,
        title=c.title,
        turn_count=c.turn_count,
        preferences=dict(c.preferences_json or {}),
        pending_confirmation=to_public_pending_summary(c.pending_action_json),
        usage=dict(c.usage_json or {}),
        messages=[
            ConversationMessageResponse(
                id=m.id,
                turn_number=m.turn_number,
                role=m.role,
                content=m.content,
                tool_trace=list(m.tool_trace_json or []),
                cards=dict(m.cards_json or {}),
                usage=m.usage_json,
                created_at=m.created_at,
            )
            for m in c.messages
        ],
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


@router.delete("/agent/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def reset_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    try:
        delete_user_conversation(db, current_user.id, conversation_id)
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        ) from None


# --- G3: Authenticated Live Order Tracking SSE (Zero Gemini calls!) ---

@router.get("/orders/{order_id}/stream")
async def stream_order_status(
    order_id: uuid.UUID,
    request: Request,
    poll_interval_seconds: float | None = Query(default=None, ge=0.2, le=30.0),
    max_duration_seconds: int | None = Query(default=None, ge=1, le=1800),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Push live order status transitions over SSE without invoking Gemini."""
    # Verify ownership immediately before opening the stream (404 for cross-user)
    initial_order = commerce_svc.track_order(db, current_user, order_id)

    settings = get_settings()
    interval = poll_interval_seconds or settings.order_stream_poll_seconds
    max_dur = max_duration_seconds or settings.order_stream_max_seconds
    user_id = current_user.id
    terminal_states = {ORDER_STATUS_DELIVERED, ORDER_STATUS_CANCELLED}

    async def _gen() -> AsyncIterator[str]:
        last_status: str | None = None
        started = time.monotonic()

        # Emit initial snapshot immediately
        yield format_sse_event("order_status", initial_order.model_dump(mode="json"))
        last_status = initial_order.status
        if last_status in terminal_states:
            yield format_sse_event(
                "stream_end", {"order_id": str(order_id), "status": last_status}
            )
            return

        while (time.monotonic() - started) < max_dur:
            if await request.is_disconnected():
                break
            await asyncio.sleep(interval)
            if await request.is_disconnected():
                break
            with SessionLocal() as poll_db:
                fresh_user = poll_db.get(User, user_id)
                if fresh_user is None:
                    break
                updated = commerce_svc.track_order(poll_db, fresh_user, order_id)
                if updated.status != last_status:
                    last_status = updated.status
                    yield format_sse_event("order_status", updated.model_dump(mode="json"))
                if last_status in terminal_states:
                    yield format_sse_event(
                        "stream_end", {"order_id": str(order_id), "status": last_status}
                    )
                    return

        yield format_sse_event(
            "stream_end", {"order_id": str(order_id), "status": last_status}
        )

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
