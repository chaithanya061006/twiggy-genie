"""Pydantic v2 schemas for authentication and user profile management."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.app.core.constants import (
    CITY_CENTROIDS,
    normalize_allergens,
    normalize_city,
    normalize_diet,
)


class ProfileBase(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str = Field(default="Bengaluru", min_length=2, max_length=64)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    default_budget_inr: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("diet")
    @classmethod
    def _validate_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)


class UserRegisterRequest(ProfileBase):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def _validate_password_strength(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must contain at least one letter and one digit.")
        return value

    def resolve_coordinates(self) -> tuple[float, float]:
        if self.lat is not None and self.lng is not None:
            return self.lat, self.lng
        return CITY_CENTROIDS[self.city]


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ProfileUpdateRequest(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=2, max_length=64)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget_inr: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("diet")
    @classmethod
    def _validate_diet(cls, value: str | None) -> str | None:
        return normalize_diet(value) if value is not None else None

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str | None) -> str | None:
        return normalize_city(value) if value is not None else None

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, value: list[str] | None) -> list[str] | None:
        return normalize_allergens(value) if value is not None else None


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    address: str | None
    city: str
    lat: float | None
    lng: float | None
    diet: str
    allergens: list[str]
    default_budget_inr: int | None
    preference_memory_enabled: bool = True
    preference_memory_cleared_at: datetime | None = None
    updated_at: datetime


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    # Use `str` on response serialization so synthetic eval emails (.local) succeed on /auth/me;
    # registration and login requests still strictly enforce EmailStr.
    email: str
    full_name: str
    is_active: bool
    is_eval_user: bool
    created_at: datetime
    profile: UserProfileResponse


class PreferenceMemoryToggleRequest(BaseModel):
    enabled: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
