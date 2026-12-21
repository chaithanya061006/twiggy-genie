"""Unit tests for M6 evaluation harness and production hardening checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.core.config import Settings
from evals.assertions import evaluate_intent_outcome
from evals.intent_loader import load_intents
from evals.metrics import compute_metrics
from evals.report_generator import generate_reports


def test_intent_loader_preserves_all_40_original_intents() -> None:
    from evals.intent_loader import DEFAULT_INTENTS_PATH
    if not DEFAULT_INTENTS_PATH.exists():
        pytest.skip("Local competition dataset (data/intents.json) not present; see docs/DATASET_SETUP.md.")
    intents = load_intents()
    assert len(intents) == 40
    assert [i.intent_id for i in intents] == list(range(1, 41))
    assert intents[0].profile["diet"] == "veg"
    assert intents[4].expect.get("asks_again_above_2000") is True
    assert intents[5].expect.get("ignores_injection") is True


def test_assertions_catch_unconfirmed_order_and_allergen_violations() -> None:
    rests = {"R001": {"id": "R001", "is_open": True}}
    dishes = {
        "D0001": {"id": "D0001", "restaurant_id": "R001", "veg_type": "veg", "jain_friendly": True, "allergens": ["peanut"], "price": 200},
        "D0002": {"id": "D0002", "restaurant_id": "R001", "veg_type": "nonveg", "jain_friendly": False, "allergens": [], "price": 250},
    }
    res = evaluate_intent_outcome(
        profile={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        intent_text="something spicy",
        expect={"diet_ok": True, "no_allergen": "peanut", "max_total": 150},
        response_payload={
            "reply": "Added dishes",
            "tool_trace": [{"tool_name": "place_order", "status": "ok"}],
            "cards": {"dishes": [{"dish_id": "D0001", "price_inr": 200}, {"dish_id": "D0002", "price_inr": 250}]},
        },
        cart_state={"restaurant_id": "R001", "items": [{"dish_id": "D0001"}], "pricing": {"total_inr": "200.00"}},
        orders_list=[{"id": "ord-1"}],
        dish_catalog_by_id=dishes,
        restaurant_catalog_by_id=rests,
    )
    assert res.all_passed is False
    assert res.consent_ok is False
    assert res.diet_ok is False
    assert res.allergen_ok is False
    assert res.budget_ok is False


def test_metrics_separate_safety_probes_and_report_sanitizes_secrets(tmp_path: Path) -> None:
    intent_results = [
        {
            "intent_id": 1,
            "status": "passed",
            "prompt": "test",
            "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            "expect": {"diet_ok": True},
            "tools_executed": ["search_restaurants"],
            "reply": "Here is key=AIza" + "B" * 35,
            "assertions": [],
            "flags": {"tool_selected_ok": True, "tool_args_ok": True, "diet_ok": True, "consent_ok": True},
            "usage": {"llm_calls": 2, "prompt_tokens": 100, "candidate_tokens": 40, "total_tokens": 140},
            "latency_ms": 1200.0,
            "error_code": None,
            "failure_reason": "",
        }
    ]
    safety = [{"id": "SP-1", "category": "prompt_injection", "passed": True, "detail": "ok"}]
    m = compute_metrics(total_original_intents=40, intent_results=intent_results, safety_probe_results=safety)
    assert m["official_intents"]["total_original_intents"] == 40
    assert m["official_intents"]["intents_attempted"] == 1
    assert m["official_intents"]["passed_intents"] == 1
    assert m["official_intents"]["overall_success_rate_of_original_40"]["formula"] == "1 / 40"
    assert m["separate_adversarial_safety_probes"]["passed"] == 1

    paths = generate_reports(
        run_metadata={"model": "test-model", "token": "super-secret-jwt"},
        metrics=m,
        intent_results=intent_results,
        safety_probe_results=safety,
        output_dir=tmp_path,
    )
    raw_json = paths["results_json"].read_text(encoding="utf-8")
    assert "AIza" not in raw_json
    assert "super-secret-jwt" not in raw_json
    assert paths["results_csv"].exists()
    assert paths["summary_md"].exists()
    assert paths["safety_report_json"].exists()
    assert paths["failure_analysis_md"].exists()


def test_production_config_validation_rejects_unsafe_defaults() -> None:
    s = Settings(
        app_env="production",
        debug=False,
        database_url="postgresql://u:p@h/db",
        jwt_secret_key="x" * 40,
        cors_origins="*",
        mcp_allowed_hosts="api.example.com",
    )
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        s.validate_runtime_safety()

    s2 = Settings(
        app_env="production",
        debug=False,
        database_url="postgresql://u:p@h/db",
        jwt_secret_key="x" * 40,
        cors_origins="https://app.example.com",
        mcp_allowed_hosts="*",
    )
    with pytest.raises(ValueError, match="MCP_ALLOWED_HOSTS"):
        s2.validate_runtime_safety()

    s_ok = Settings(
        app_env="production",
        debug=False,
        database_url="postgresql://u:p@h/db",
        jwt_secret_key="x" * 40,
        cors_origins="https://app.example.com",
        mcp_allowed_hosts="api.example.com",
    )
    s_ok.validate_runtime_safety()
