"""Phase 9 Group Ordering REST API + lightweight authenticated SSE sync (zero Gemini calls)."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from agent.streaming import format_sse_event
from backend.app.api.deps import get_current_user
from backend.app.db.session import SessionLocal, get_db
from backend.app.models.user import User
from backend.app.schemas.commerce import OrderResponse
from backend.app.schemas.group import (
    GroupAddItemRequest,
    GroupCreateRequest,
    GroupCreateResponse,
    GroupHighValueApprovalRequest,
    GroupHighValueApprovalResponse,
    GroupInviteResponse,
    GroupJoinRequest,
    GroupPlaceOrderRequest,
    GroupPreviewRequest,
    GroupPreviewResponse,
    GroupResponse,
    GroupUpdateItemRequest,
)
from backend.app.services import group as group_svc

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("", response_model=GroupCreateResponse, status_code=status.HTTP_201_CREATED)
def create_group(
    payload: GroupCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupCreateResponse:
    return group_svc.create_group(
        db,
        current_user,
        name=payload.name,
        active_budget_inr=payload.active_budget_inr,
        invite_expires_hours=payload.invite_expires_hours,
    )


@router.get("", response_model=list[GroupResponse])
def list_groups(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GroupResponse]:
    return group_svc.list_my_groups(db, current_user)


@router.post("/join", response_model=GroupResponse)
def join_group(
    payload: GroupJoinRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.join_group_by_token(db, payload.invite_token, current_user)


@router.get("/{group_id}", response_model=GroupResponse)
def get_group(
    group_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.get_group(db, group_id, current_user)


@router.post("/{group_id}/invite/rotate", response_model=GroupInviteResponse)
def rotate_invite(
    group_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupInviteResponse:
    res = group_svc.rotate_or_revoke_invite(db, group_id, current_user, revoke_only=False)
    assert isinstance(res, GroupInviteResponse)
    return res


@router.post("/{group_id}/invite/revoke", response_model=GroupResponse)
def revoke_invite(
    group_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    res = group_svc.rotate_or_revoke_invite(db, group_id, current_user, revoke_only=True)
    assert isinstance(res, GroupResponse)
    return res


@router.post("/{group_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_group(
    group_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    group_svc.leave_group(db, group_id, current_user)


@router.post("/{group_id}/close", response_model=GroupResponse)
def close_group(
    group_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.close_group(db, group_id, current_user)


@router.post("/{group_id}/items", response_model=GroupResponse, status_code=status.HTTP_201_CREATED)
def add_item(
    group_id: uuid.UUID,
    payload: GroupAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.add_group_item(
        db,
        group_id,
        current_user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        is_shared=payload.is_shared,
        shared_consumer_ids=payload.shared_consumer_ids,
        replace_group_cart=payload.replace_group_cart,
    )


@router.patch("/{group_id}/items/{item_id}", response_model=GroupResponse)
def update_item(
    group_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: GroupUpdateItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.update_group_item(db, group_id, item_id, current_user, quantity=payload.quantity)


@router.delete("/{group_id}/items/{item_id}", response_model=GroupResponse)
def delete_item(
    group_id: uuid.UUID,
    item_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    return group_svc.remove_group_item(db, group_id, item_id, current_user)


@router.post("/{group_id}/preview", response_model=GroupPreviewResponse)
def preview_group(
    group_id: uuid.UUID,
    payload: GroupPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupPreviewResponse:
    req = payload or GroupPreviewRequest()
    return group_svc.preview_group_order(
        db,
        group_id,
        current_user,
        delivery_address=req.delivery_address,
        delivery_city=req.delivery_city,
    )


@router.post(
    "/{group_id}/confirmations/{confirmation_id}/approve-high-value",
    response_model=GroupHighValueApprovalResponse,
)
def approve_high_value(
    group_id: uuid.UUID,
    confirmation_id: str,
    payload: GroupHighValueApprovalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupHighValueApprovalResponse:
    return group_svc.approve_group_high_value(
        db, group_id, current_user, confirmation_id, payload.expected_total_inr
    )


@router.post("/{group_id}/place-order", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_group(
    group_id: uuid.UUID,
    payload: GroupPlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return group_svc.place_group_order(
        db,
        group_id,
        current_user,
        payload.confirmation_id,
        high_value_approval_id=payload.high_value_approval_id,
    )


@router.get("/{group_id}/stream")
async def stream_group_updates(
    group_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Push live group cart changes via authenticated SSE without Gemini calls."""
    initial = group_svc.get_group(db, group_id, current_user)
    user_id = current_user.id

    async def _gen() -> AsyncIterator[str]:
        last_ver = initial.version
        last_status = initial.status
        started = time.monotonic()
        yield format_sse_event("group_update", initial.model_dump(mode="json"))

        while (time.monotonic() - started) < 300:
            if await request.is_disconnected():
                break
            await asyncio.sleep(2.5)
            if await request.is_disconnected():
                break
            with SessionLocal() as poll_db:
                fresh_user = poll_db.get(User, user_id)
                if fresh_user is None:
                    break
                try:
                    snap = group_svc.get_group(poll_db, group_id, fresh_user)
                except Exception:
                    break
                if snap.version != last_ver or snap.status != last_status:
                    last_ver = snap.version
                    last_status = snap.status
                    yield format_sse_event("group_update", snap.model_dump(mode="json"))
                if last_status in {"CLOSED", "ORDERED"}:
                    yield format_sse_event("stream_end", {"group_id": str(group_id), "status": last_status})
                    return
        yield format_sse_event("stream_end", {"group_id": str(group_id), "status": last_status})

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
