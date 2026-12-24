"""Application configuration loaded strictly from environment variables / .env."""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def normalize_sqlalchemy_postgres_url(url: str) -> str:
    """Convert standard postgres:// or postgresql:// URLs to psycopg v3 dialect."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        str_strip_whitespace=True,
    )

    # App
    app_name: str = "Twiggy Genie"
    app_env: str = "development"
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = Field(..., min_length=1)
    db_echo: bool = False

    # JWT
    jwt_secret_key: str = Field(..., min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)

    # Gemini / Agent (Phase 5 + Day 2 free-tier quota guard)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_max_tool_turns: int = Field(default=6, ge=1, le=12)
    gemini_max_output_tokens: int = Field(default=1024, ge=128, le=8192)
    gemini_max_rpm: int = Field(default=12, ge=1, le=1000)
    gemini_max_tpm: int = Field(default=200_000, ge=1000, le=5_000_000)
    gemini_max_rpd: int = Field(default=480, ge=1, le=100_000)
    gemini_max_retries: int = Field(default=2, ge=0, le=5)
    agent_max_history_messages: int = Field(default=12, ge=2, le=50)
    agent_timeout_seconds: float = Field(default=30.0, gt=1.0, le=120.0)
    order_stream_poll_seconds: float = Field(default=2.0, ge=0.2, le=30.0)
    order_stream_max_seconds: int = Field(default=300, ge=5, le=1800)

    # MCP (Phase 4)
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    mcp_path: str = "/mcp"
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*"
    backend_api_base_url: str = "http://127.0.0.1:8000/api/v1"

    # Commerce & ETA assumptions
    # Pricing rule: use original dataset dish prices; unspecified extra charges default to 0.
    high_value_order_confirm_inr: int = Field(default=2000, ge=1)
    avg_delivery_speed_kmph: float = Field(default=20.0, gt=0)
    road_distance_multiplier: float = Field(default=1.3, ge=1.0)
    base_handoff_minutes: int = Field(default=5, ge=0)
    delivery_fee_inr: float = Field(default=0.0, ge=0.0)
    gst_rate: float = Field(default=0.0, ge=0.0, le=0.5)
    confirmation_expire_minutes: int = Field(default=5, ge=1, le=60)

    # Order lifecycle simulator cumulative seconds from placed_at
    order_accept_after_seconds: int = Field(default=15, ge=1)
    order_prepare_after_seconds: int = Field(default=45, ge=2)
    order_out_for_delivery_after_seconds: int = Field(default=90, ge=3)
    order_deliver_after_seconds: int = Field(default=150, ge=4)

    # Rate limits & request protection
    eval_token_rate_limit_per_min: int = Field(default=120, ge=1)
    trust_proxy_headers: bool = False
    max_request_body_bytes: int = Field(default=1_048_576, ge=4096, le=10_485_760)

    @field_validator("database_url")
    @classmethod
    def _validate_db_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty.")
        return cleaned

    @field_validator("jwt_algorithm")
    @classmethod
    def _validate_jwt_algorithm(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT_ALGORITHM '{value}'. Must be one of: "
                f"{', '.join(sorted(ALLOWED_JWT_ALGORITHMS))}."
            )
        return cleaned

    @field_validator("jwt_secret_key")
    @classmethod
    def _validate_jwt_secret(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned == "replace-with-a-long-random-secret-key":
            raise ValueError("JWT_SECRET_KEY must be set to a real random secret.")
        return cleaned

    def validate_runtime_safety(self) -> None:
        if self.app_env.lower() == "production":
            if len(self.jwt_secret_key) < 32:
                raise ValueError("Production JWT_SECRET_KEY must be at least 32 characters.")
            if self.debug:
                raise ValueError("DEBUG must be False when APP_ENV=production.")
            if "*" in self.cors_origin_list:
                raise ValueError("Production CORS_ORIGINS must not contain wildcard '*'.")
            if "*" in self.mcp_allowed_host_list:
                raise ValueError("Production MCP_ALLOWED_HOSTS must not contain wildcard '*'.")

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_sqlalchemy_postgres_url(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def mcp_allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    @property
    def resolved_backend_api_base_url(self) -> str:
        return resolve_backend_api_base_url(
            self.backend_api_base_url,
            env_override=os.getenv("BACKEND_API_BASE_URL"),
            configured_explicitly="backend_api_base_url" in self.model_fields_set,
            env_port=os.getenv("PORT"),
            fallback_port=self.api_port,
        )

    @property
    def data_dir(self) -> Path:
        return PROJECT_ROOT / "data"


def resolve_backend_api_base_url(
    configured_url: str | None = None,
    *,
    env_override: str | None = None,
    configured_explicitly: bool = False,
    env_port: str | None = None,
    fallback_port: int = 8000,
) -> str:
    """Resolve the loopback FastAPI base URL reliably across local dev and Render PORTs.

    Priority:
    1. Explicit ``BACKEND_API_BASE_URL`` env var.
    2. Explicitly configured ``backend_api_base_url`` (e.g. from ``.env`` file).
    3. Dynamic ``PORT`` env var (e.g. Render sets ``PORT=10000``).
    4. Fallback ``http://127.0.0.1:{fallback_port}/api/v1`` (local dev default).
    """
    if env_override and env_override.strip():
        return env_override.strip().rstrip("/")
    if configured_explicitly and configured_url and configured_url.strip():
        return configured_url.strip().rstrip("/")
    if env_port and env_port.strip():
        try:
            port_num = int(env_port.strip())
            if 1 <= port_num <= 65535:
                return f"http://127.0.0.1:{port_num}/api/v1"
        except ValueError:
            pass
    if configured_url and configured_url.strip():
        return configured_url.strip().rstrip("/")
    return f"http://127.0.0.1:{fallback_port}/api/v1"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
