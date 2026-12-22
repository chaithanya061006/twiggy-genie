"""Authentication and user profile API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from backend.app.api.deps import get_current_user
from backend.app.core.config import get_settings
from backend.app.core.constants import CITY_CENTROIDS
from backend.app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from backend.app.db.session import get_db
from backend.app.models.commerce import Cart
from backend.app.models.user import User, UserProfile
from backend.app.schemas.auth import (
    PreferenceMemoryToggleRequest,
    ProfileUpdateRequest,
    TokenResponse,
    UserLoginRequest,
    UserProfileResponse,
    UserRegisterRequest,
    UserResponse,
)
from backend.app.services.commerce import invalidate_open_confirmations
from backend.app.services import preferences as pref_svc

router = APIRouter(tags=["auth"])


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    existing = db.scalar(select(User.id).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    lat, lng = payload.resolve_coordinates()
    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
        is_eval_user=False,
    )
    user.profile = UserProfile(
        address=payload.address,
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget_inr=payload.default_budget_inr,
    )
    user.cart = Cart()
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None
    db.refresh(user)
    user = db.scalar(
        select(User).options(joinedload(User.profile)).where(User.id == user.id)
    )
    assert user is not None

    settings = get_settings()
    token = create_access_token(
        str(user.id),
        email=user.email,
        is_eval=False,
        extra_claims={
            "diet": user.profile.diet,
            "allergens": user.profile.allergens,
            "city": user.profile.city,
        },
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile))
        .where(User.email == payload.email)
    )
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    token = create_access_token(
        str(user.id),
        email=user.email,
        is_eval=user.is_eval_user,
        extra_claims={
            "diet": user.profile.diet,
            "allergens": user.profile.allergens,
            "city": user.profile.city,
        },
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.get("/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.get("/profile", response_model=UserProfileResponse)
def get_profile(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse.model_validate(current_user.profile)


@router.put("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    profile = current_user.profile
    updates = payload.model_dump(exclude_unset=True)

    # Evaluation users cannot weaken diet or remove allergens after token issuance.
    if current_user.is_eval_user:
        if "diet" in updates and updates["diet"] != profile.diet:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Evaluation user diet constraints are immutable.",
            )
        if "allergens" in updates:
            existing_allergens = set(profile.allergens or [])
            new_allergens = set(updates["allergens"] or [])
            if not existing_allergens.issubset(new_allergens):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Evaluation user allergens cannot be removed.",
                )

    # Require both lat and lng together (including when clearing to null)
    if ("lat" in updates) != ("lng" in updates):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Both 'lat' and 'lng' must be supplied together.",
        )
    if "lat" in updates and "lng" in updates:
        if (updates["lat"] is None) != (updates["lng"] is None):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Both 'lat' and 'lng' must either be numbers or both null.",
            )

    relevant_fields = {
        "diet",
        "allergens",
        "default_budget_inr",
        "city",
        "address",
        "lat",
        "lng",
    }
    changed = any(
        field in updates and getattr(profile, field) != updates[field]
        for field in relevant_fields
    )

    for field, value in updates.items():
        setattr(profile, field, value)

    if "city" in updates and "lat" not in updates and "lng" not in updates:
        centroid = CITY_CENTROIDS.get(profile.city)
        if centroid is not None:
            profile.lat, profile.lng = centroid

    db.add(profile)
    if changed:
        invalidate_open_confirmations(db, current_user.id, "profile_updated")
    db.commit()
    db.refresh(profile)
    return UserProfileResponse.model_validate(profile)


@router.get("/profile/preferences")
def get_learned_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return G2 preference memory derived strictly from the user's own past orders."""
    return pref_svc.get_user_past_order_preferences(db, current_user)


@router.put("/profile/preferences")
def toggle_learned_preferences(
    payload: PreferenceMemoryToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Enable or disable learned past-order preference memory for this user."""
    return pref_svc.set_preference_memory_enabled(db, current_user, payload.enabled)


@router.delete("/profile/preferences")
def reset_learned_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Clear learned preference memory without deleting actual order history."""
    return pref_svc.clear_preference_memory(db, current_user)
