"""Agent runtime configuration loaded from shared backend settings (.env)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.core.config import get_settings


@dataclass(frozen=True)
class AgentConfig:
    gemini_api_key: str
    gemini_model: str
    max_tool_turns: int
    max_output_tokens: int
    max_history_messages: int
    timeout_seconds: float
    mcp_server_url: str
    high_value_threshold_inr: int
    confirmation_expire_minutes: int
    gemini_max_rpm: int = 12
    gemini_max_tpm: int = 200_000
    gemini_max_rpd: int = 480
    gemini_max_retries: int = 2

    @property
    def is_gemini_configured(self) -> bool:
        key = self.gemini_api_key.strip()
        return bool(key) and not key.lower().startswith("your-")


def get_agent_config() -> AgentConfig:
    s = get_settings()
    return AgentConfig(
        gemini_api_key=s.gemini_api_key,
        gemini_model=s.gemini_model,
        max_tool_turns=s.gemini_max_tool_turns,
        max_output_tokens=s.gemini_max_output_tokens,
        max_history_messages=s.agent_max_history_messages,
        timeout_seconds=s.agent_timeout_seconds,
        mcp_server_url=s.mcp_server_url,
        high_value_threshold_inr=s.high_value_order_confirm_inr,
        confirmation_expire_minutes=s.confirmation_expire_minutes,
        gemini_max_rpm=s.gemini_max_rpm,
        gemini_max_tpm=s.gemini_max_tpm,
        gemini_max_rpd=s.gemini_max_rpd,
        gemini_max_retries=s.gemini_max_retries,
    )
