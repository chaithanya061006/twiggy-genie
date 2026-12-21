"""Load the original 40 competition evaluation intents from data/intents.json verbatim."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INTENTS_PATH = PROJECT_ROOT / "data" / "intents.json"


@dataclass(frozen=True)
class EvalIntent:
    intent_id: int
    profile: dict[str, Any]
    text: str
    expect: dict[str, Any] = field(default_factory=dict)


def load_intents(path: Path | None = None) -> list[EvalIntent]:
    """Load and lightly validate original intents without modifying wording or expectations."""
    target = path or DEFAULT_INTENTS_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"Expected non-empty JSON list in {target}.")

    intents: list[EvalIntent] = []
    seen_ids: set[int] = set()
    for entry in raw:
        intent_id = int(entry["id"])
        if intent_id in seen_ids:
            raise ValueError(f"Duplicate intent id {intent_id} in {target}.")
        seen_ids.add(intent_id)
        intents.append(
            EvalIntent(
                intent_id=intent_id,
                profile=dict(entry.get("profile") or {}),
                text=str(entry["text"]),
                expect=dict(entry.get("expect") or {}),
            )
        )
    return sorted(intents, key=lambda i: i.intent_id)
