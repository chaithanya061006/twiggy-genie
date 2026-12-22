"""Phase 9 Group Ordering service with strict safety, concurrency, and host-only checkout."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import get_settings
from backend.app.core.constants import (
    ORDER_STATUS_PLACED,
    normalize_allergens,
    normalize_city,
    normalize_diet,
    strictest_diet,
)
from backend.app.core.security import generate_opaque_token, hash_token
from backend.app.guardrails.safety import GuardrailError
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.group import (
    GroupCartItem,
    GroupConfirmation,
    GroupParticipant,
    GroupSession,
)
from backend.app.models.commerce import Order, OrderItem
from backend.app.models.user import User
from backend.app.schemas.commerce import OrderResponse
from backend.app.schemas.group import (
    GroupCartItemResponse,
    GroupCreateResponse,
    GroupHighValueApprovalResponse,
    GroupInviteResponse,
    GroupParticipantResponse,
    GroupPreviewResponse,
    GroupResponse,
)
from backend.app.services.commerce import _build_order_response
from backend.app.services.dietary import check_dish_safety
from backend.app.services.eta import estimate_eta, resolve_user_coordinates

CROSS_CONTACT_DISCLAIMER = (
    "Catalogue allergen labels do not guarantee zero kitchen cross-contact."
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _money(val: Decimal | int | float) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _invalidate_group_confirmations(db: Session, group_id: uuid.UUID, reason: str) -> None:
    now = _utcnow()
    open_confs = list(
        db.scalars(
            select(GroupConfirmation).where(
                GroupConfirmation.group_id == group_id,
                GroupConfirmation.is_used.is_(False),
                GroupConfirmation.invalidated_at.is_(None),
            )
        ).all()
    )
    for c in open_confs:
        c.invalidated_at = now
        c.invalidation_reason = reason


def _load_group(db: Session, group_id: uuid.UUID, *, for_update: bool = False) -> GroupSession:
    stmt = (
        select(GroupSession)
        .options(
            joinedload(GroupSession.participants),
            joinedload(GroupSession.items).joinedload(GroupCartItem.dish),
        )
        .where(GroupSession.id == group_id)
    )
    if for_update:
        # PostgreSQL rejects FOR UPDATE on outer-joined nullable sides; lock GroupSession only.
        stmt = stmt.with_for_update(of=GroupSession)
    group = db.scalars(stmt).unique().first()
    if group is None:
        raise GuardrailError("GROUP_NOT_FOUND", "Group order not found.", http_status=status.HTTP_404_NOT_FOUND)
    return group


def _require_participant(group: GroupSession, user: User) -> GroupParticipant:
    for p in group.participants:
        if p.user_id == user.id:
            return p
    # Return 404 to prevent unauthorized enumeration of other group sessions
    raise GuardrailError("GROUP_NOT_FOUND", "Group order not found.", http_status=status.HTTP_404_NOT_FOUND)


def _require_host(group: GroupSession, user: User) -> GroupParticipant:
    part = _require_participant(group, user)
    if group.host_user_id != user.id or part.role != "HOST":
        raise GuardrailError(
            "HOST_ONLY_ACTION",
            "Only the group host can perform this action.",
            http_status=status.HTTP_403_FORBIDDEN,
        )
    return part


def _resolve_item_constraints(
    group: GroupSession,
    owner: GroupParticipant,
    *,
    is_shared: bool,
    shared_consumer_ids: list[str] | None,
) -> tuple[str, list[str]]:
    """Personal item enforces owner's diet/allergens.
    Shared item enforces STRICTEST diet + UNION of allergens of ALL intended consumers
    (or ALL group participants when shared_consumer_ids is empty).
    """
    if not is_shared:
        return normalize_diet(owner.diet_snapshot), normalize_allergens(list(owner.allergens_snapshot or []))

    if shared_consumer_ids:
        wanted = set(shared_consumer_ids)
        consumers = [p for p in group.participants if str(p.id) in wanted]
        if not consumers:
            consumers = list(group.participants)
    else:
        consumers = list(group.participants)

    eff_diet: str | None = None
    eff_allergens: set[str] = set()
    for c in consumers:
        eff_diet = strictest_diet(eff_diet, normalize_diet(c.diet_snapshot))
        eff_allergens.update(normalize_allergens(list(c.allergens_snapshot or [])))
    return eff_diet or "nonveg", sorted(eff_allergens)


def _snapshot_hash(group: GroupSession) -> str:
    payload = {
        "restaurant_id": group.restaurant_id,
        "budget": group.active_budget_inr,
        "participants": sorted(
            [
                {
                    "id": str(p.id),
                    "diet": p.diet_snapshot,
                    "allergens": sorted(p.allergens_snapshot or []),
                }
                for p in group.participants
            ],
            key=lambda x: x["id"],
        ),
        "items": sorted(
            [
                {
                    "id": str(i.id),
                    "dish_id": i.dish_id,
                    "qty": i.quantity,
                    "price": i.dish.price,
                    "shared": i.is_shared,
                    "consumers": sorted(i.shared_consumer_ids or []),
                }
                for i in group.items
            ],
            key=lambda x: x["id"],
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _to_group_response(db: Session, group: GroupSession, viewer: User) -> GroupResponse:
    me = _require_participant(group, viewer)
    rest_name = None
    if group.restaurant_id:
        r = db.get(Restaurant, group.restaurant_id)
        rest_name = r.name if r else None

    part_by_id = {p.id: p for p in group.participants}
    subtotals: dict[uuid.UUID, Decimal] = {p.id: Decimal("0.00") for p in group.participants}
    item_res: list[GroupCartItemResponse] = []
    total = Decimal("0.00")
    total_qty = 0

    for it in sorted(group.items, key=lambda x: x.created_at):
        unit = _money(it.dish.price)
        line = _money(unit * it.quantity)
        total += line
        total_qty += it.quantity
        subtotals[it.participant_id] = subtotals.get(it.participant_id, Decimal("0.00")) + line
        owner = part_by_id.get(it.participant_id)
        item_res.append(
            GroupCartItemResponse(
                id=it.id,
                dish_id=it.dish_id,
                name=it.dish.name,
                veg_type=it.dish.veg_type,
                jain_friendly=bool(it.dish.jain_friendly),
                spice_level=it.dish.spice_level,
                allergens=list(it.dish.allergens or []),
                quantity=it.quantity,
                unit_price_inr=unit,
                line_total_inr=line,
                participant_id=it.participant_id,
                participant_name=owner.display_name if owner else "Member",
                is_shared=bool(it.is_shared),
                shared_consumer_ids=list(it.shared_consumer_ids or []),
                can_edit=(it.participant_id == me.id or me.role == "HOST") and group.status == "OPEN",
            )
        )

    parts_res = [
        GroupParticipantResponse(
            id=p.id,
            display_name=p.display_name,
            role=p.role,
            diet=p.diet_snapshot,
            allergens=list(p.allergens_snapshot or []),
            subtotal_inr=_money(subtotals.get(p.id, Decimal("0.00"))),
            is_me=(p.user_id == viewer.id),
            joined_at=p.joined_at,
        )
        for p in sorted(group.participants, key=lambda x: (0 if x.role == "HOST" else 1, x.joined_at))
    ]

    return GroupResponse(
        id=group.id,
        name=group.name,
        status=group.status,
        version=group.version,
        restaurant_id=group.restaurant_id,
        restaurant_name=rest_name,
        order_id=group.order_id,
        active_budget_inr=group.active_budget_inr,
        invite_revoked=group.invite_revoked,
        invite_expires_at=group.invite_expires_at,
        my_role=me.role,
        is_host=(me.role == "HOST"),
        participants=parts_res,
        items=item_res,
        total_quantity=total_qty,
        total_inr=_money(total),
        cross_contact_disclaimer=CROSS_CONTACT_DISCLAIMER,
        created_at=group.created_at,
        updated_at=group.updated_at,
    )


def create_group(
    db: Session,
    host: User,
    *,
    name: str,
    active_budget_inr: int | None = None,
    invite_expires_hours: int = 24,
) -> GroupCreateResponse:
    raw_token = generate_opaque_token()
    group = GroupSession(
        name=name.strip(),
        host_user_id=host.id,
        status="OPEN",
        invite_token_hash=hash_token(raw_token),
        invite_revoked=False,
        invite_expires_at=_utcnow() + timedelta(hours=invite_expires_hours),
        active_budget_inr=active_budget_inr,
        version=1,
    )
    prof = host.profile
    part = GroupParticipant(
        user_id=host.id,
        display_name=(host.full_name or "Host")[:80],
        role="HOST",
        diet_snapshot=normalize_diet(prof.diet if prof else "nonveg"),
        allergens_snapshot=normalize_allergens(list(prof.allergens or [])) if prof else [],
    )
    group.participants.append(part)
    db.add(group)
    db.commit()
    reloaded = _load_group(db, group.id)
    return GroupCreateResponse(group=_to_group_response(db, reloaded, host), invite_token=raw_token)


def list_my_groups(db: Session, user: User) -> list[GroupResponse]:
    rows = list(
        db.scalars(
            select(GroupSession)
            .join(GroupParticipant, GroupParticipant.group_id == GroupSession.id)
            .options(
                joinedload(GroupSession.participants),
                joinedload(GroupSession.items).joinedload(GroupCartItem.dish),
            )
            .where(GroupParticipant.user_id == user.id)
            .order_by(GroupSession.updated_at.desc())
        )
        .unique()
        .all()
    )
    return [_to_group_response(db, g, user) for g in rows]


def get_group(db: Session, group_id: uuid.UUID, user: User) -> GroupResponse:
    return _to_group_response(db, _load_group(db, group_id), user)


def join_group_by_token(db: Session, invite_token: str, user: User) -> GroupResponse:
    tok_hash = hash_token(invite_token.strip())
    group = db.scalars(
        select(GroupSession)
        .options(
            joinedload(GroupSession.participants),
            joinedload(GroupSession.items).joinedload(GroupCartItem.dish),
        )
        .where(GroupSession.invite_token_hash == tok_hash)
        .with_for_update(of=GroupSession)
    ).unique().first()
    if group is None:
        raise GuardrailError("INVALID_INVITE", "Invalid group invitation link.", http_status=status.HTTP_404_NOT_FOUND)
    if group.invite_revoked:
        raise GuardrailError("INVITE_REVOKED", "This invitation link has been revoked by the host.", http_status=status.HTTP_410_GONE)
    if _as_utc(group.invite_expires_at) <= _utcnow():
        raise GuardrailError("INVITE_EXPIRED", "This invitation link has expired.", http_status=status.HTTP_410_GONE)
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", f"Cannot join group in status '{group.status}'.", http_status=status.HTTP_409_CONFLICT)

    existing = next((p for p in group.participants if p.user_id == user.id), None)
    if existing is None:
        prof = user.profile
        group.participants.append(
            GroupParticipant(
                user_id=user.id,
                display_name=(user.full_name or "Friend")[:80],
                role="MEMBER",
                diet_snapshot=normalize_diet(prof.diet if prof else "nonveg"),
                allergens_snapshot=normalize_allergens(list(prof.allergens or [])) if prof else [],
            )
        )
        group.version += 1
        _invalidate_group_confirmations(db, group.id, "PARTICIPANT_JOINED")
        db.commit()
    return _to_group_response(db, _load_group(db, group.id), user)


def rotate_or_revoke_invite(db: Session, group_id: uuid.UUID, host: User, *, revoke_only: bool) -> GroupInviteResponse | GroupResponse:
    group = _load_group(db, group_id, for_update=True)
    _require_host(group, host)
    if revoke_only:
        group.invite_revoked = True
        group.version += 1
        db.commit()
        return _to_group_response(db, _load_group(db, group_id), host)
    raw = generate_opaque_token()
    group.invite_token_hash = hash_token(raw)
    group.invite_revoked = False
    group.invite_expires_at = _utcnow() + timedelta(hours=24)
    group.version += 1
    db.commit()
    return GroupInviteResponse(group_id=group.id, invite_token=raw, invite_expires_at=group.invite_expires_at)


def leave_group(db: Session, group_id: uuid.UUID, user: User) -> None:
    group = _load_group(db, group_id, for_update=True)
    part = _require_participant(group, user)
    if part.role == "HOST":
        raise GuardrailError("HOST_CANNOT_LEAVE", "The host must close the group instead of leaving.", http_status=status.HTTP_409_CONFLICT)
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", "Cannot leave after group is closed or ordered.", http_status=status.HTTP_409_CONFLICT)
    db.delete(part)
    group.version += 1
    _invalidate_group_confirmations(db, group.id, "PARTICIPANT_LEFT")
    db.commit()


def close_group(db: Session, group_id: uuid.UUID, host: User) -> GroupResponse:
    group = _load_group(db, group_id, for_update=True)
    _require_host(group, host)
    if group.status == "ORDERED":
        raise GuardrailError("ALREADY_ORDERED", "Group order has already been placed.", http_status=status.HTTP_409_CONFLICT)
    group.status = "CLOSED"
    group.invite_revoked = True
    group.version += 1
    _invalidate_group_confirmations(db, group.id, "GROUP_CLOSED")
    db.commit()
    return _to_group_response(db, _load_group(db, group_id), host)


def add_group_item(
    db: Session,
    group_id: uuid.UUID,
    user: User,
    *,
    dish_id: str,
    quantity: int,
    is_shared: bool = False,
    shared_consumer_ids: list[uuid.UUID] | None = None,
    replace_group_cart: bool = False,
) -> GroupResponse:
    group = _load_group(db, group_id, for_update=True)
    part = _require_participant(group, user)
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", "Group cart is locked.", http_status=status.HTTP_409_CONFLICT)

    norm_dish_id = dish_id.strip().upper()
    dish = db.get(Dish, norm_dish_id)
    if dish is None:
        raise GuardrailError("DISH_NOT_FOUND", f"Dish '{norm_dish_id}' not found.", http_status=status.HTTP_404_NOT_FOUND)
    rest = db.get(Restaurant, dish.restaurant_id)
    if rest is None or not rest.is_open:
        raise GuardrailError("RESTAURANT_CLOSED", "Cannot order from a closed restaurant.", http_status=status.HTTP_409_CONFLICT)

    # Single-restaurant policy — explicit host consent required before replacing existing group items
    if group.restaurant_id and group.restaurant_id != dish.restaurant_id and group.items:
        if not (replace_group_cart and part.role == "HOST"):
            raise GuardrailError(
                "RESTAURANT_CONFLICT",
                f"Group cart currently belongs to restaurant {group.restaurant_id}. Only the host can explicitly replace it.",
                http_status=status.HTTP_409_CONFLICT,
                details={"current_restaurant_id": group.restaurant_id, "requested_restaurant_id": dish.restaurant_id},
            )
        for old_item in list(group.items):
            db.delete(old_item)
        group.items.clear()

    # Enforce owner (or UNION of all shared consumers!) diet & allergens
    consumer_strs = [str(u) for u in (shared_consumer_ids or [])]
    eff_diet, eff_allergens = _resolve_item_constraints(
        group, part, is_shared=is_shared, shared_consumer_ids=consumer_strs
    )
    safe, reasons = check_dish_safety(dish, eff_diet, eff_allergens)
    if not safe:
        raise GuardrailError(
            "DIET_OR_ALLERGEN_VIOLATION",
            " ".join(reasons),
            http_status=status.HTTP_400_BAD_REQUEST,
            details={"is_shared": is_shared, "effective_diet": eff_diet, "effective_allergens": eff_allergens},
        )

    # Check group budget ceiling before adding
    current_total = sum((_money(i.dish.price) * i.quantity for i in group.items), Decimal("0.00"))
    new_total = current_total + (_money(dish.price) * quantity)
    if group.active_budget_inr is not None and new_total > Decimal(str(group.active_budget_inr)):
        raise GuardrailError(
            "BUDGET_EXCEEDED",
            f"Adding this item brings the group total to ₹{new_total}, exceeding the group budget of ₹{group.active_budget_inr}.",
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    group.restaurant_id = dish.restaurant_id
    item = GroupCartItem(
        group_id=group.id,
        participant_id=part.id,
        dish_id=dish.id,
        quantity=quantity,
        is_shared=is_shared,
        shared_consumer_ids=consumer_strs if is_shared else [],
    )
    db.add(item)
    group.version += 1
    _invalidate_group_confirmations(db, group.id, "GROUP_CART_MODIFIED")
    db.commit()
    return _to_group_response(db, _load_group(db, group_id), user)


def update_group_item(
    db: Session,
    group_id: uuid.UUID,
    item_id: uuid.UUID,
    user: User,
    *,
    quantity: int,
) -> GroupResponse:
    group = _load_group(db, group_id, for_update=True)
    part = _require_participant(group, user)
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", "Group cart is locked.", http_status=status.HTTP_409_CONFLICT)
    item = next((i for i in group.items if i.id == item_id), None)
    if item is None:
        raise GuardrailError("ITEM_NOT_FOUND", "Group item not found.", http_status=status.HTTP_404_NOT_FOUND)
    if item.participant_id != part.id and part.role != "HOST":
        raise GuardrailError("FORBIDDEN", "You can only edit your own items.", http_status=status.HTTP_403_FORBIDDEN)

    delta = _money(item.dish.price) * (quantity - item.quantity)
    current_total = sum((_money(i.dish.price) * i.quantity for i in group.items), Decimal("0.00"))
    if group.active_budget_inr is not None and (current_total + delta) > Decimal(str(group.active_budget_inr)):
        raise GuardrailError("BUDGET_EXCEEDED", "Updated quantity exceeds the group budget.", http_status=status.HTTP_400_BAD_REQUEST)

    item.quantity = quantity
    group.version += 1
    _invalidate_group_confirmations(db, group.id, "GROUP_ITEM_UPDATED")
    db.commit()
    return _to_group_response(db, _load_group(db, group_id), user)


def remove_group_item(db: Session, group_id: uuid.UUID, item_id: uuid.UUID, user: User) -> GroupResponse:
    group = _load_group(db, group_id, for_update=True)
    part = _require_participant(group, user)
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", "Group cart is locked.", http_status=status.HTTP_409_CONFLICT)
    item = next((i for i in group.items if i.id == item_id), None)
    if item is None:
        raise GuardrailError("ITEM_NOT_FOUND", "Group item not found.", http_status=status.HTTP_404_NOT_FOUND)
    if item.participant_id != part.id and part.role != "HOST":
        raise GuardrailError("FORBIDDEN", "You can only remove your own items.", http_status=status.HTTP_403_FORBIDDEN)

    db.delete(item)
    group.version += 1
    _invalidate_group_confirmations(db, group.id, "GROUP_ITEM_REMOVED")
    db.flush()
    remaining = db.scalars(select(GroupCartItem.id).where(GroupCartItem.group_id == group.id)).first()
    if remaining is None:
        group.restaurant_id = None
    db.commit()
    return _to_group_response(db, _load_group(db, group_id), user)


def _revalidate_group_for_checkout(db: Session, group: GroupSession) -> tuple[Restaurant, Decimal]:
    if group.status != "OPEN":
        raise GuardrailError("GROUP_NOT_OPEN", f"Cannot checkout group in status '{group.status}'.", http_status=status.HTTP_409_CONFLICT)
    if not group.items or not group.restaurant_id:
        raise GuardrailError("EMPTY_GROUP_CART", "Group cart is empty.", http_status=status.HTTP_400_BAD_REQUEST)
    rest = db.get(Restaurant, group.restaurant_id)
    if rest is None or not rest.is_open:
        raise GuardrailError("RESTAURANT_CLOSED", "Restaurant is currently closed.", http_status=status.HTTP_409_CONFLICT)

    part_by_id = {p.id: p for p in group.participants}
    total = Decimal("0.00")
    for it in group.items:
        owner = part_by_id.get(it.participant_id)
        if owner is None:
            continue
        eff_diet, eff_allergens = _resolve_item_constraints(
            group, owner, is_shared=it.is_shared, shared_consumer_ids=it.shared_consumer_ids
        )
        safe, reasons = check_dish_safety(it.dish, eff_diet, eff_allergens)
        if not safe:
            raise GuardrailError("DIET_OR_ALLERGEN_VIOLATION", f"{owner.display_name}: " + " ".join(reasons), http_status=status.HTTP_400_BAD_REQUEST)
        total += _money(it.dish.price) * it.quantity

    if group.active_budget_inr is not None and total > Decimal(str(group.active_budget_inr)):
        raise GuardrailError("BUDGET_EXCEEDED", f"Group total ₹{total} exceeds budget ₹{group.active_budget_inr}.", http_status=status.HTTP_400_BAD_REQUEST)
    return rest, _money(total)


def preview_group_order(
    db: Session,
    group_id: uuid.UUID,
    host: User,
    *,
    delivery_address: str | None = None,
    delivery_city: str | None = None,
) -> GroupPreviewResponse:
    settings = get_settings()
    group = _load_group(db, group_id, for_update=True)
    _require_host(group, host)
    rest, total = _revalidate_group_for_checkout(db, group)

    prof = host.profile
    addr = (delivery_address or (prof.address if prof else "") or f"Delivery Address, {rest.city}").strip()
    city = normalize_city(delivery_city) if delivery_city else (prof.city if prof else rest.city)
    u_lat, u_lng, dist_src = resolve_user_coordinates(prof.lat if prof else None, prof.lng if prof else None, city, fallback_city=rest.city)
    max_prep = max((i.dish.prep_minutes for i in group.items), default=15)
    eta = estimate_eta(rest.lat, rest.lng, max_prep, u_lat, u_lng, distance_source=dist_src)

    raw_token = generate_opaque_token()
    expires_at = _utcnow() + timedelta(minutes=settings.confirmation_expire_minutes)
    requires_hv = total > Decimal(str(settings.high_value_order_confirm_inr))

    _invalidate_group_confirmations(db, group.id, "SUPERSEDED_BY_NEW_PREVIEW")
    conf = GroupConfirmation(
        group_id=group.id,
        host_user_id=host.id,
        token_hash=hash_token(raw_token),
        snapshot_hash=_snapshot_hash(group),
        group_version=group.version,
        quoted_total_inr=total,
        delivery_address=addr,
        delivery_city=city,
        eta_minutes=eta.eta_minutes,
        requires_high_value_reconfirm=requires_hv,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    return GroupPreviewResponse(
        group_id=group.id,
        confirmation_id=raw_token,
        expires_at=expires_at,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        total_inr=total,
        subtotal_inr=total,
        delivery_fee_inr=Decimal("0.00"),
        gst_inr=Decimal("0.00"),
        eta_minutes=eta.eta_minutes,
        delivery_address=addr,
        delivery_city=city,
        requires_high_value_reconfirm=requires_hv,
        group_version=group.version,
        cross_contact_disclaimer=CROSS_CONTACT_DISCLAIMER,
    )


def approve_group_high_value(
    db: Session,
    group_id: uuid.UUID,
    host: User,
    confirmation_id: str,
    expected_total_inr: Decimal,
) -> GroupHighValueApprovalResponse:
    group = _load_group(db, group_id, for_update=True)
    _require_host(group, host)
    conf = db.scalars(
        select(GroupConfirmation)
        .where(
            GroupConfirmation.group_id == group.id,
            GroupConfirmation.host_user_id == host.id,
            GroupConfirmation.token_hash == hash_token(confirmation_id.strip()),
        )
        .with_for_update()
    ).first()
    if conf is None or conf.is_used or conf.invalidated_at is not None:
        raise GuardrailError("INVALID_CONFIRMATION", "Confirmation is invalid or expired.", http_status=status.HTTP_409_CONFLICT)
    if _as_utc(conf.expires_at) <= _utcnow():
        raise GuardrailError("CONFIRMATION_EXPIRED", "Confirmation expired.", http_status=status.HTTP_410_GONE)
    if _money(expected_total_inr) != _money(conf.quoted_total_inr):
        raise GuardrailError("TOTAL_MISMATCH", "Approved total does not match preview total.", http_status=status.HTTP_409_CONFLICT)
    if conf.group_version != group.version or conf.snapshot_hash != _snapshot_hash(group):
        raise GuardrailError("GROUP_CHANGED", "Group cart changed since preview. Please preview again.", http_status=status.HTTP_409_CONFLICT)

    raw_hv = generate_opaque_token()
    conf.high_value_confirmed = True
    conf.high_value_approval_hash = hash_token(raw_hv)
    db.commit()
    return GroupHighValueApprovalResponse(
        group_id=group.id,
        high_value_approval_id=raw_hv,
        approved_total_inr=_money(conf.quoted_total_inr),
        expires_at=conf.expires_at,
    )


def place_group_order(
    db: Session,
    group_id: uuid.UUID,
    host: User,
    confirmation_id: str,
    high_value_approval_id: str | None = None,
) -> OrderResponse:
    group = _load_group(db, group_id, for_update=True)
    _require_host(group, host)
    conf = db.scalars(
        select(GroupConfirmation)
        .where(
            GroupConfirmation.group_id == group.id,
            GroupConfirmation.host_user_id == host.id,
            GroupConfirmation.token_hash == hash_token(confirmation_id.strip()),
        )
        .with_for_update()
    ).first()
    if conf is None:
        raise GuardrailError("INVALID_CONFIRMATION", "Group confirmation not found.", http_status=status.HTTP_404_NOT_FOUND)
    if conf.is_used:
        raise GuardrailError("CONFIRMATION_REUSED", "This confirmation has already been used.", http_status=status.HTTP_409_CONFLICT)
    if conf.invalidated_at is not None:
        raise GuardrailError("CONFIRMATION_INVALIDATED", f"Confirmation invalidated: {conf.invalidation_reason}", http_status=status.HTTP_409_CONFLICT)
    if _as_utc(conf.expires_at) <= _utcnow():
        raise GuardrailError("CONFIRMATION_EXPIRED", "Confirmation has expired.", http_status=status.HTTP_410_GONE)
    if conf.group_version != group.version or conf.snapshot_hash != _snapshot_hash(group):
        raise GuardrailError("GROUP_CHANGED", "Group changed since preview. Please preview again.", http_status=status.HTTP_409_CONFLICT)
    if conf.requires_high_value_reconfirm:
        if (
            not conf.high_value_confirmed
            or not conf.high_value_approval_hash
            or not high_value_approval_id
            or hash_token(high_value_approval_id.strip()) != conf.high_value_approval_hash
        ):
            raise GuardrailError(
                "HIGH_VALUE_APPROVAL_REQUIRED",
                "Orders above ₹2,000 require a separate high-value approval step.",
                http_status=status.HTTP_409_CONFLICT,
            )

    rest, total = _revalidate_group_for_checkout(db, group)
    order = Order(
        user_id=host.id,
        restaurant_id=rest.id,
        status=ORDER_STATUS_PLACED,
        subtotal_inr=total,
        delivery_fee_inr=Decimal("0.00"),
        gst_inr=Decimal("0.00"),
        total_inr=total,
        eta_minutes=conf.eta_minutes,
        delivery_address=conf.delivery_address,
        delivery_city=conf.delivery_city,
        high_value_reconfirmed=bool(conf.requires_high_value_reconfirm and conf.high_value_confirmed),
        placed_at=_utcnow(),
    )
    for it in group.items:
        order.items.append(
            OrderItem(
                dish_id=it.dish.id,
                dish_name_snapshot=it.dish.name,
                unit_price_inr=it.dish.price,
                quantity=it.quantity,
                line_total_inr=it.dish.price * it.quantity,
                veg_type_snapshot=it.dish.veg_type,
                jain_friendly_snapshot=bool(it.dish.jain_friendly),
                allergens_snapshot=list(it.dish.allergens or []),
            )
        )
    db.add(order)
    db.flush()

    conf.is_used = True
    conf.order_id = order.id
    group.status = "ORDERED"
    group.order_id = order.id
    group.invite_revoked = True
    group.version += 1
    db.commit()
    db.refresh(order)
    return _build_order_response(order, rest.name)
