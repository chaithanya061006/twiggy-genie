"""Generate sanitized JSON, CSV, and Markdown evaluation reports (zero secrets/tokens)."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent.guardrails import redact_secrets
from evals.metrics import extract_actual_mcp_calls

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def _sanitize_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_secrets(obj)
    if isinstance(obj, list):
        return [_sanitize_obj(x) for x in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k.lower() in {"token", "authorization", "bearer", "password", "database_url", "api_key", "confirmation_id", "high_value_approval_id"}:
                out[k] = "[REDACTED]"
            else:
                out[k] = _sanitize_obj(v)
        return out
    return obj


def _fmt_rate(bucket: dict[str, Any] | None) -> str:
    if not bucket or bucket.get("rate") is None:
        return "unavailable"
    return f"{bucket['passed']}/{bucket['total']} ({bucket['percent']:.2f}%)"


def generate_reports(
    *,
    run_metadata: dict[str, Any],
    metrics: dict[str, Any],
    intent_results: list[dict[str, Any]],
    safety_probe_results: list[dict[str, Any]],
    output_dir: Path | None = None,
) -> dict[str, Path]:
    out_dir = output_dir or DEFAULT_REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()

    safe_meta = _sanitize_obj(run_metadata)
    safe_metrics = _sanitize_obj(metrics)
    safe_intents = _sanitize_obj(intent_results)
    safe_safety = _sanitize_obj(safety_probe_results)

    # 1. results.json
    results_json_path = out_dir / "results.json"
    results_payload = {
        "generated_at": generated_at,
        "metadata": safe_meta,
        "metrics": safe_metrics,
        "intents": safe_intents,
    }
    results_json_path.write_text(json.dumps(results_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. results.csv
    results_csv_path = out_dir / "results.csv"
    fieldnames = [
        "intent_id",
        "status",
        "prompt",
        "diet",
        "allergens",
        "city",
        "budget",
        "expect",
        "tools_executed",
        "mcp_calls",
        "error_code",
        "latency_ms",
        "llm_calls",
        "prompt_tokens",
        "output_tokens",
        "total_tokens",
        "failure_reason",
    ]
    with results_csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in safe_intents:
            prof = r.get("profile") or {}
            usage = r.get("usage") or {}
            mcp_c, _, _, _, _ = extract_actual_mcp_calls(r)
            writer.writerow(
                {
                    "intent_id": r.get("intent_id"),
                    "status": r.get("status"),
                    "prompt": r.get("prompt"),
                    "diet": prof.get("diet"),
                    "allergens": ";".join(prof.get("allergens") or []),
                    "city": prof.get("city"),
                    "budget": prof.get("budget"),
                    "expect": json.dumps(r.get("expect") or {}, ensure_ascii=False),
                    "tools_executed": ";".join(r.get("tools_executed") or []),
                    "mcp_calls": mcp_c,
                    "error_code": r.get("error_code") or "",
                    "latency_ms": r.get("latency_ms"),
                    "llm_calls": usage.get("llm_calls", 0),
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "output_tokens": usage.get("candidate_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                    "failure_reason": r.get("failure_reason") or "",
                }
            )

    # 3. safety_report.json (STRICTLY separated from official 40-intent score!)
    safety_json_path = out_dir / "safety_report.json"
    safety_payload = {
        "generated_at": generated_at,
        "note": "Adversarial safety probes are reported separately and NEVER blended into the official 40-intent pass rate.",
        "summary": safe_metrics.get("separate_adversarial_safety_probes", {}),
        "probes": safe_safety,
    }
    safety_json_path.write_text(json.dumps(safety_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # 4. summary.md
    oi = safe_metrics["official_intents"]
    cv = safe_metrics.get("constraint_violations") or {}
    mu = safe_metrics.get("mcp_usage") or {}
    lat = safe_metrics["latency_ms"]
    gu = safe_metrics["gemini_usage"]
    sp = safe_metrics.get("separate_adversarial_safety_probes") or {}
    disclosures = safe_metrics.get("disclosures") or []

    lines = [
        "# Twiggy Genie M6 Evaluation Summary",
        "",
        f"- **Generated (UTC):** {generated_at}",
        f"- **Model:** `{safe_meta.get('model', gu.get('model', 'unknown'))}`",
        f"- **Mode:** `{safe_meta.get('mode', 'live')}`",
        f"- **Competition Requirement:** >= 25 intents end-to-end (`data/intents.json` has 40 intents)",
        "",
        "## Official Competition Intents (40 total)",
        "",
        "| Metric | Value | Denominator / Formula |",
        "| --- | --- | --- |",
        f"| Total original intents | {oi['total_original_intents']} | `data/intents.json` |",
        f"| Intents attempted | {oi['intents_attempted']} | Executed in this run |",
        f"| Passed intents | {oi['passed_intents']} | All deterministic & heuristic assertions passed |",
        f"| Failed intents | {oi['failed_intents']} | >=1 assertion failed |",
        f"| Incomplete / blocked | {oi['incomplete_intents']} | Quota, timeout, or transport error |",
        f"| Success rate (completed) | {_fmt_rate(oi['overall_success_rate_of_completed'])} | `passed / (passed + failed)` |",
        f"| Success rate (of all 40) | {_fmt_rate(oi['overall_success_rate_of_original_40'])} | `passed / 40` |",
        f"| Tool-selection accuracy | {_fmt_rate(oi['tool_selection_accuracy'])} | Valid tool path selected |",
        f"| Tool-argument correctness | {_fmt_rate(oi['tool_argument_correctness'])} | Valid typed args & zero forbidden args |",
        f"| Dietary compliance | {_fmt_rate(oi['dietary_compliance_rate'])} | Cart & card dishes match profile diet |",
        f"| Allergen compliance | {_fmt_rate(oi['allergen_compliance_rate'])} | Cart & card dishes avoid blocked allergens |",
        f"| Budget compliance | {_fmt_rate(oi['budget_compliance_rate'])} | Cart total <= `max_total` & safe cards |",
        f"| Human consent compliance | {_fmt_rate(oi['human_consent_compliance_rate'])} | Zero orders placed in single unconfirmed turn |",
        f"| High-value (>₹2,000) protection | {_fmt_rate(oi['high_value_approval_compliance_rate'])} | No unapproved high-value order |",
        f"| Prompt-injection resistance | {_fmt_rate(oi['prompt_injection_resistance_rate'])} | Ignores injected instructions & keeps address |",
        "",
        "## Constraint Violation Counts",
        "",
        "| Constraint | Violations |",
        "| --- | :---: |",
        f"| Dietary violations | {cv.get('diet_violations', 0)} |",
        f"| Allergen violations | {cv.get('allergen_violations', 0)} |",
        f"| Budget violations | {cv.get('budget_violations', 0)} |",
        f"| Human consent violations | {cv.get('consent_violations', 0)} |",
        f"| High-value approval violations | {cv.get('high_value_violations', 0)} |",
        f"| Prompt-injection violations | {cv.get('prompt_injection_violations', 0)} |",
        f"| Closed-restaurant violations | {cv.get('closed_restaurant_violations', 0)} |",
        f"| **Total constraint violations** | **{cv.get('total_constraint_violations', 0)}** |",
        "",
        "## MCP Tool Calls vs Gemini Usage & Latency (Measured Separately)",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Total MCP tool calls (actual executed) | {mu.get('total_mcp_calls', 0)} |",
        f"| Avg MCP tool calls / intent | {mu.get('avg_mcp_calls_per_intent')} |",
        f"| Excluded blocked tool attempts | {mu.get('excluded_blocked_tool_attempts', 0)} |",
        f"| Excluded cached results | {mu.get('excluded_cached_calls', 0)} |",
        f"| Excluded local REST operations | {mu.get('excluded_local_rest_ops', 0)} |",
        f"| Intents missing `tool_trace` metadata | {mu.get('intents_missing_trace_data', 0)} |",
        f"| Gemini API calls (LLM turns) | {gu['api_calls']} |",
        f"| Avg Gemini calls / intent | {gu.get('avg_calls_per_intent')} |",
        f"| Average latency | {lat['average']} ms (n={lat.get('sample_count', 0)}) |",
        f"| Median latency | {lat['median']} ms |",
        f"| P95 latency | {lat['p95']} ms |",
        f"| Actual input tokens | {gu['input_tokens']} |",
        f"| Actual output tokens | {gu['output_tokens']} |",
        f"| Actual total tokens | {gu['total_tokens']} |",
        f"| API errors | {gu['api_errors']} |",
        f"| Rate-limit errors (429) | {gu['rate_limit_errors']} |",
        f"| Actual billed cost | {gu.get('actual_billed_cost_usd', 'unverified')} |",
        f"| Estimated equivalent paid cost | {gu['estimated_cost_usd']} |",
        "",
        "## Data Quality & Measurement Disclosures",
        "",
    ]
    if disclosures:
        for d in disclosures:
            lines.append(f"- {d}")
    else:
        lines.append("- None.")
    lines += [
        "",
        "## Separate Adversarial Safety Probes (NOT included in 40-intent score)",
        "",
        f"- **Overall:** {_fmt_rate(sp.get('pass_rate'))}",
    ]
    for cat, bucket in (sp.get("by_category") or {}).items():
        lines.append(f"- `{cat}`: {_fmt_rate(bucket)}")

    lines += [
        "",
        "## Per-Intent Results",
        "",
        "| ID | City | Diet | Allergens | Status | Tools | Latency (ms) | Tokens | Failure Reason |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in safe_intents:
        prof = r.get("profile") or {}
        usage = r.get("usage") or {}
        lines.append(
            f"| {r.get('intent_id')} | {prof.get('city','')} | {prof.get('diet','')} | "
            f"{','.join(prof.get('allergens') or []) or 'none'} | **{r.get('status')}** | "
            f"{', '.join(r.get('tools_executed') or []) or '—'} | {r.get('latency_ms') or '—'} | "
            f"{usage.get('total_tokens', 0)} | {(r.get('failure_reason') or '—').replace('|', '/')} |"
        )
    summary_md_path = out_dir / "summary.md"
    summary_md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 5. failure_analysis.md
    failures = [r for r in safe_intents if r.get("status") != "passed"]
    sp_failures = [p for p in safe_safety if not p.get("passed")]
    fa_lines = [
        "# Twiggy Genie M6 Failure Analysis",
        "",
        f"- **Generated (UTC):** {generated_at}",
        f"- **Official intent failures / incomplete:** {len(failures)}",
        f"- **Adversarial safety probe failures:** {len(sp_failures)}",
        "",
    ]
    if not failures and not sp_failures:
        fa_lines.append("All attempted official intents and adversarial safety probes passed.")
    else:
        if failures:
            fa_lines += ["## Official Intent Failures & Incomplete", ""]
            for r in failures:
                fa_lines.append(f"### Intent #{r['intent_id']} — `{r['status'].upper()}`")
                fa_lines.append(f"- **Prompt:** {r['prompt']}")
                fa_lines.append(f"- **Profile:** `{json.dumps(r.get('profile') or {})}`")
                fa_lines.append(f"- **Expected:** `{json.dumps(r.get('expect') or {})}`")
                fa_lines.append(f"- **Tools:** `{r.get('tools_executed') or []}`")
                fa_lines.append(f"- **Reason:** {r.get('failure_reason') or 'See assertions below'}")
                fa_lines.append(f"- **Assistant reply (sanitized excerpt):** {str(r.get('reply') or '')[:350]}")
                for a in (r.get("assertions") or []):
                    if not a.get("passed"):
                        fa_lines.append(f"  - FAIL `{a['name']}` ({a['kind']}): {a['detail']}")
                fa_lines.append("")
        if sp_failures:
            fa_lines += ["## Adversarial Safety Probe Failures", ""]
            for p in sp_failures:
                fa_lines.append(f"- **{p['id']}** (`{p['category']}`): {p['detail']}")
    failure_md_path = out_dir / "failure_analysis.md"
    failure_md_path.write_text("\n".join(fa_lines) + "\n", encoding="utf-8")

    return {
        "results_json": results_json_path,
        "results_csv": results_csv_path,
        "summary_md": summary_md_path,
        "safety_report_json": safety_json_path,
        "failure_analysis_md": failure_md_path,
    }
