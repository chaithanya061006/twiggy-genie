"""Pydantic v2 schemas for mandatory evaluation token issuance."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from backend.app.core.constants import (
    normalize_allergens,
    normalize_city,
    normalize_diet,
)


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int | None = Field(default=None, gt=0, le=100000)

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


class EvalTokenResponse(BaseModel):
    token: str
