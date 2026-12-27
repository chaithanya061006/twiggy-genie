"""Day 6 tests for complete M6 metrics, MCP-call exclusion rules, cost rates & report generation."""

from __future__ import annotations

import csv
import sys
import types
from pathlib import Path

from evals.metrics import compute_metrics, extract_actual_mcp_calls
from evals.report_generator import generate_reports


def _import_runner_extract_trace():
    stub_name = "backend.app.db.session"
    if stub_name not in sys.modules:
        stub = types.ModuleType(stub_name)
        stub.SessionLocal = None
        stub.get_db = None
        sys.modules[stub_name] = stub
    from evals.runner import _extract_sanitized_trace
    return _extract_sanitized_trace


def test_mcp_call_counting_excludes_blocked_cached_and_local_rest() -> None:
    extract_trace = _import_runner_extract_trace()
    sanitized, actual_names = extract_trace(
        {
            "tool_trace": [
                {"tool_name": "set_cart_budget", "status": "ok"},
                {"tool_name": "search_restaurants", "status": "ok"},
                {"tool_name": "search_restaurants", "status": "cached", "cached": True},
                {"tool_name": "clear_cart", "status": "blocked", "error_code": "CLEAR_CART_EXPLICIT_REQUEST_REQUIRED"},
                {"tool_name": "get_menu", "status": "ok"},
            ]
        }
    )
    assert actual_names == ["search_restaurants", "get_menu"]
    assert len(sanitized) == 5

    actual, blocked, cached, local_rest, missing = extract_actual_mcp_calls({"tool_trace": sanitized})
    assert (actual, blocked, cached, local_rest, missing) == (2, 1, 1, 1, False)


def test_metrics_compute_violations_costs_and_disclosures(tmp_path: Path) -> None:
    results = [
        {
            "intent_id": 1,
            "status": "passed",
            "prompt": "veg dosa",
            "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
            "expect": {},
            "tools_executed": ["search_restaurants", "get_menu"],
            "tool_trace": [
                {"tool_name": "search_restaurants", "status": "ok", "source": "mcp"},
                {"tool_name": "get_menu", "status": "ok", "source": "mcp"},
                {"tool_name": "clear_cart", "status": "blocked", "source": "mcp"},
                {"tool_name": "set_cart_budget", "status": "ok", "source": "local_rest"},
            ],
            "assertions": [],
            "flags": {"tool_selected_ok": True, "tool_args_ok": True, "diet_ok": True, "consent_ok": True},
            "usage": {"model": "gemini-3.5-flash-lite", "llm_calls": 2, "prompt_tokens": 1_000_000, "candidate_tokens": 100_000, "total_tokens": 1_100_000},
            "latency_ms": 1000.0,
            "error_code": None,
            "failure_reason": "",
        },
        {
            "intent_id": 2,
            "status": "failed",
            "prompt": "spicy peanut dish",
            "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            "expect": {},
            "tools_executed": ["search_restaurants"],
            # Deliberately omit tool_trace to test missing-trace disclosure!
            "assertions": [{"name": "closed_restaurants_excluded", "passed": False, "kind": "deterministic", "detail": "closed"}],
            "flags": {"tool_selected_ok": True, "tool_args_ok": True, "diet_ok": False, "allergen_ok": False, "budget_ok": False, "consent_ok": True},
            "usage": {"llm_calls": 3, "prompt_tokens": 500_000, "candidate_tokens": 50_000, "total_tokens": 550_000},
            "latency_ms": 3000.0,
            "error_code": None,
            "failure_reason": "violations",
        },
        {
            "intent_id": 3,
            "status": "incomplete",
            "prompt": "timeout case",
            "profile": {"diet": "veg", "allergens": [], "city": "Delhi"},
            "expect": {},
            "tools_executed": [],
            "tool_trace": [],
            "assertions": [],
            "flags": {},
            "usage": {"llm_calls": 1, "prompt_tokens": 0, "candidate_tokens": 0, "total_tokens": 0},
            "latency_ms": None,
            "error_code": "LLM_RATE_LIMITED",
            "failure_reason": "429",
        },
    ]

    m = compute_metrics(
        total_original_intents=40,
        intent_results=results,
        model_name="gemini-3.5-flash-lite",
        token_rates_per_1m={"input": 0.40, "output": 2.00},
        cost_rate_source="unit-test custom rate",
    )

    # Constraint violations
    cv = m["constraint_violations"]
    assert cv["diet_violations"] == 1
    assert cv["allergen_violations"] == 1
    assert cv["budget_violations"] == 1
    assert cv["closed_restaurant_violations"] == 1
    assert cv["consent_violations"] == 0
    assert cv["total_constraint_violations"] == 4

    # MCP calls strictly separated from Gemini calls and exclusions
    mu = m["mcp_usage"]
    assert mu["total_mcp_calls"] == 3  # 2 from #1 + 1 fallback from #2 + 0 from #3
    assert mu["avg_mcp_calls_per_intent"] == 1.0
    assert mu["excluded_blocked_tool_attempts"] == 1
    assert mu["excluded_local_rest_ops"] == 1
    assert mu["intents_missing_trace_data"] == 1

    # Gemini calls & configurable cost
    gu = m["gemini_usage"]
    assert gu["api_calls"] == 6
    assert gu["input_tokens"] == 1_500_000
    assert gu["output_tokens"] == 150_000
    assert gu["total_tokens"] == 1_650_000
    assert gu["estimated_equivalent_paid_cost_usd"] == 0.9  # 1.5*0.40 + 0.15*2.00 = 0.60 + 0.30
    assert "unverified" in gu["actual_billed_cost_usd"].lower()
    assert "unit-test custom rate" in gu["estimated_cost_usd"]

    # Disclosures populated
    joined_disc = " ".join(m["disclosures"]).lower()
    assert "incomplete" in joined_disc
    assert "tool_trace" in joined_disc
    assert "blocked" in joined_disc
    assert "billing" in joined_disc

    # Report rendering & CSV column check
    paths = generate_reports(
        run_metadata={"model": "gemini-3.5-flash-lite", "mode": "unit-test"},
        metrics=m,
        intent_results=results,
        safety_probe_results=[],
        output_dir=tmp_path,
    )
    summary_txt = paths["summary_md"].read_text(encoding="utf-8")
    assert "Constraint Violation Counts" in summary_txt
    assert "Data Quality & Measurement Disclosures" in summary_txt
    assert "Total MCP tool calls (actual executed) | 3" in summary_txt
    assert "Gemini API calls (LLM turns) | 6" in summary_txt
    assert "unverified" in summary_txt.lower()

    with paths["results_csv"].open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["mcp_calls"] == "2"
    assert rows[1]["mcp_calls"] == "1"


def test_unknown_model_rate_returns_unavailable_without_guessing() -> None:
    m = compute_metrics(
        total_original_intents=1,
        intent_results=[
            {
                "intent_id": 1,
                "status": "passed",
                "tools_executed": [],
                "tool_trace": [],
                "usage": {"llm_calls": 1, "prompt_tokens": 100, "candidate_tokens": 20, "total_tokens": 120},
                "latency_ms": 500.0,
            }
        ],
        model_name="unknown-future-model",
    )
    assert m["gemini_usage"]["estimated_equivalent_paid_cost_usd"] is None
    assert "unavailable" in m["gemini_usage"]["estimated_cost_usd"].lower()
