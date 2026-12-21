"""User-isolated persistent conversational memory store (PostgreSQL via SQLAlchemy).

Memory stores ONLY temporary conversational context (cuisine, spice preference,
recently discussed dish IDs, selected restaurant, last order reference) and
NEVER modifies or weakens the user's permanent profile restrictions.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.models.agent import Conversation, ConversationMessage


def get_or_create_conversation(
    db: Session,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID | None = None,
    *,
    initial_title: str = "New conversation",
) -> Conversation:
    if conversation_id is not None:
        conv = db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )
        if conv is None:
            raise PermissionError("Conversation not found.")
        return conv

    conv = Conversation(
        user_id=user_id,
        title=initial_title.strip()[:120] or "New conversation",
        turn_count=0,
        preferences_json={},
        pending_action_json=None,
        usage_json={"prompt_tokens": 0, "candidate_tokens": 0, "total_tokens": 0, "llm_calls": 0},
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_user_conversations(db: Session, user_id: uuid.UUID) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        ).all()
    )


def get_user_conversation_detail(
    db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .options(joinedload(Conversation.messages))
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    )
    if conv is None:
        raise PermissionError("Conversation not found.")
    return conv


def delete_user_conversation(
    db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )
    if conv is None:
        raise PermissionError("Conversation not found.")
    db.delete(conv)
    db.commit()


def load_bounded_history(
    db: Session, conversation_id: uuid.UUID, max_messages: int
) -> list[ConversationMessage]:
    rows = list(
        db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at.desc())
            .limit(max_messages)
        ).all()
    )
    rows.reverse()
    return rows


def append_message(
    db: Session,
    conversation: Conversation,
    *,
    role: str,
    content: str,
    turn_number: int,
    tool_trace: list[dict[str, Any]] | None = None,
    cards: dict[str, Any] | None = None,
    usage: dict[str, Any] | None = None,
) -> ConversationMessage:
    msg = ConversationMessage(
        conversation_id=conversation.id,
        turn_number=turn_number,
        role=role,
        content=content,
        tool_trace_json=tool_trace or [],
        cards_json=cards or {},
        usage_json=usage,
    )
    db.add(msg)
    db.flush()
    return msg


def update_temp_preferences_from_tool(
    prefs: dict[str, Any], tool_name: str, args: dict[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    """Extract compact, temporary conversational cues from verified tool calls."""
    updated = dict(prefs or {})
    if tool_name == "search_restaurants":
        if args.get("cuisine"):
            updated["preferred_cuisine"] = args["cuisine"]
        if args.get("max_budget_inr"):
            updated["temp_budget_inr"] = args["max_budget_inr"]
        if args.get("min_spice") is not None or args.get("max_spice") is not None:
            updated["spice_preference"] = {
                "min": args.get("min_spice"),
                "max": args.get("max_spice"),
            }
    elif tool_name == "get_menu":
        rest = result.get("restaurant") or {}
        if rest.get("restaurant_id"):
            updated["selected_restaurant_id"] = rest["restaurant_id"]
            updated["selected_restaurant_name"] = rest.get("name")
        dishes = result.get("dishes") or []
        if dishes:
            updated["recently_discussed_dishes"] = [
                {"dish_id": d.get("dish_id"), "name": d.get("name"), "price_inr": d.get("price_inr")}
                for d in dishes[:6]
            ]
    elif tool_name in {"add_to_cart", "view_cart", "update_cart_item"}:
        if result.get("restaurant_id"):
            updated["selected_restaurant_id"] = result["restaurant_id"]
            updated["selected_restaurant_name"] = result.get("restaurant_name")
        if result.get("effective_budget_inr") is not None:
            updated["temp_budget_inr"] = result["effective_budget_inr"]
    elif tool_name == "place_order" and result.get("id"):
        updated["last_order_id"] = result["id"]
    return updated


def merge_usage(cumulative: dict[str, Any], delta: dict[str, Any]) -> dict[str, Any]:
    return {
        "prompt_tokens": int(cumulative.get("prompt_tokens", 0)) + int(delta.get("prompt_tokens", 0)),
        "candidate_tokens": int(cumulative.get("candidate_tokens", 0)) + int(delta.get("candidate_tokens", 0)),
        "total_tokens": int(cumulative.get("total_tokens", 0)) + int(delta.get("total_tokens", 0)),
        "llm_calls": int(cumulative.get("llm_calls", 0)) + int(delta.get("llm_calls", 0)),
    }
