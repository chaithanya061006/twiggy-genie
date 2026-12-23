"""Phase 3 Commerce REST endpoints: cart CRUD, preview, high-value approval, place, track, cancel."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.schemas.commerce import (
    CancelOrderRequest,
    CartAddItemRequest,
    CartBudgetUpdateRequest,
    CartReplaceItemRequest,
    CartResponse,
    CartUpdateItemRequest,
    HighValueApprovalRequest,
    HighValueApprovalResponse,
    OrderListResponse,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
)
from backend.app.services import commerce as commerce_svc

router = APIRouter(tags=["cart-orders"])


# --- Cart Management ---

@router.get("/cart", response_model=CartResponse)
def get_my_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.view_cart(db, current_user)


@router.post("/cart/items", response_model=CartResponse, status_code=status.HTTP_201_CREATED)
def add_item_to_cart(
    payload: CartAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.add_to_cart(
        db,
        current_user,
        payload.dish_id,
        payload.quantity,
        replace_cart=payload.replace_cart,
        max_budget_inr=payload.max_budget_inr,
        extra_diet=payload.extra_diet,
        extra_allergens=payload.extra_allergens,
    )


@router.patch("/cart/items/{dish_id}", response_model=CartResponse)
def update_item_in_cart(
    dish_id: str,
    payload: CartUpdateItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.update_cart_item(
        db, current_user, dish_id, payload.quantity, max_budget_inr=payload.max_budget_inr
    )


@router.put("/cart/items/{dish_id}/replace", response_model=CartResponse)
def replace_item_in_cart(
    dish_id: str,
    payload: CartReplaceItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.replace_cart_item(
        db,
        current_user,
        dish_id,
        payload.new_dish_id,
        payload.quantity,
        max_budget_inr=payload.max_budget_inr,
    )


@router.put("/cart/budget", response_model=CartResponse)
def set_my_cart_budget(
    payload: CartBudgetUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.set_cart_budget(db, current_user, payload.max_budget_inr)


@router.delete("/cart/items/{dish_id}", response_model=CartResponse)
def remove_item_from_cart(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.remove_cart_item(db, current_user, dish_id)


@router.delete("/cart", response_model=CartResponse)
def clear_my_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_svc.clear_cart(db, current_user)


# --- Order Preview, High-Value Approval & Placement ---

@router.post("/orders/preview", response_model=OrderPreviewResponse)
def preview_my_order(
    payload: OrderPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    req = payload or OrderPreviewRequest()
    return commerce_svc.preview_order(
        db,
        current_user,
        delivery_address=req.delivery_address,
        delivery_city=req.delivery_city,
        delivery_lat=req.delivery_lat,
        delivery_lng=req.delivery_lng,
        max_budget_inr=req.max_budget_inr,
        extra_diet=req.extra_diet,
        extra_allergens=req.extra_allergens,
    )


@router.post(
    "/orders/confirmations/{confirmation_id}/approve-high-value",
    response_model=HighValueApprovalResponse,
)
def approve_high_value_order(
    confirmation_id: str,
    payload: HighValueApprovalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HighValueApprovalResponse:
    return commerce_svc.approve_high_value_confirmation(
        db, current_user, confirmation_id, payload.expected_total_inr
    )


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_my_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return commerce_svc.place_order(
        db,
        current_user,
        payload.confirmation_id,
        high_value_approval_id=payload.high_value_approval_id,
    )


# --- Order Listing, Tracking & Cancellation ---

@router.get("/orders", response_model=OrderListResponse)
def list_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return commerce_svc.list_orders(db, current_user)


@router.get("/orders/{order_id}", response_model=OrderResponse)
def track_my_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return commerce_svc.track_order(db, current_user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
def cancel_my_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    req = payload or CancelOrderRequest()
    return commerce_svc.cancel_order(db, current_user, order_id, reason=req.reason)
