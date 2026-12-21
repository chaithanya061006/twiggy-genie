"""Mandatory evaluation token endpoint: POST /api/eval/token."""

from __future__ import annotations

import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.constants import CITY_CENTROIDS
from backend.app.core.rate_limit import SlidingWindowRateLimiter
from backend.app.core.security import create_access_token, hash_password
from backend.app.db.session import get_db
from backend.app.models.commerce import Cart
from backend.app.models.user import User, UserProfile
from backend.app.schemas.eval import EvalTokenRequest, EvalTokenResponse

router = APIRouter(tags=["eval"])

_eval_rate_limiter = SlidingWindowRateLimiter(
    max_requests=get_settings().eval_token_rate_limit_per_min,
    window_seconds=60,
)


def get_eval_rate_limiter() -> SlidingWindowRateLimiter:
    return _eval_rate_limiter


@router.post("/api/eval/token", response_model=EvalTokenResponse)
def create_eval_token(
    payload: EvalTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
    limiter: SlidingWindowRateLimiter = Depends(get_eval_rate_limiter),
) -> EvalTokenResponse:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    if settings.trust_proxy_headers:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        if forwarded_for:
            first_hop = forwarded_for.split(",")[0].strip()
            if first_hop:
                client_ip = first_hop
    allowed, retry_after = limiter.check(f"eval_token:{client_ip}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for evaluation token endpoint.",
            headers={"Retry-After": str(retry_after)},
        )

    lat, lng = CITY_CENTROIDS[payload.city]
    eval_uid = uuid4()
    user = User(
        id=eval_uid,
        email=f"eval-{eval_uid.hex}@eval.twiggy-genie.local",
        hashed_password=hash_password(secrets.token_urlsafe(32)),
        full_name="Eval User",
        is_active=True,
        is_eval_user=True,
    )
    user.profile = UserProfile(
        address=f"Default Eval Address, {payload.city}",
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget_inr=payload.budget,
    )
    user.cart = Cart()
    db.add(user)
    db.commit()

    token = create_access_token(
        str(user.id),
        email=user.email,
        is_eval=True,
        extra_claims={
            "diet": payload.diet,
            "allergens": payload.allergens,
            "city": payload.city,
            "budget": payload.budget,
        },
    )
    return EvalTokenResponse(token=token)
