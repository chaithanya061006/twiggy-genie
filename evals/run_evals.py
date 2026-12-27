"""CLI entrypoint for Twiggy Genie M6 Evaluation Harness.

Examples:
    .venv\\Scripts\\python.exe -m evals.run_evals --limit 5 --safety
    .venv\\Scripts\\python.exe -m evals.run_evals --resume
    .venv\\Scripts\\python.exe -m evals.run_evals --safety-only
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from backend.app.core.config import get_settings
from evals.intent_loader import load_intents
from evals.metrics import compute_metrics
from evals.report_generator import DEFAULT_REPORTS_DIR, generate_reports
from evals.runner import (
    DEFAULT_CHECKPOINT_PATH,
    run_adversarial_safety_probes,
    run_official_intents,
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Twiggy Genie M6 end-to-end evaluations.")
    p.add_argument("--api-base-url", default="http://127.0.0.1:8000", help="FastAPI base URL.")
    p.add_argument("--mcp-server-url", default="http://127.0.0.1:8001/mcp", help="MCP Streamable HTTP URL.")
    p.add_argument("--limit", type=int, default=None, help="Run only first N intents (batch smoke test).")
    p.add_argument("--start-id", type=int, default=1, help="Start from intent ID >= N.")
    p.add_argument("--ids", type=str, default=None, help="Comma-separated exact intent IDs (e.g., 1,3,5,6).")
    p.add_argument("--delay-seconds", type=float, default=1.5, help="Delay between intents for rate-limit friendliness.")
    p.add_argument("--timeout-seconds", type=float, default=120.0, help="HTTP client timeout per intent request.")
    p.add_argument("--max-retries-429", type=int, default=2, help="Bounded backoff retries on HTTP/LLM 429.")
    p.add_argument("--resume", action="store_true", help="Resume from checkpoint file.")
    p.add_argument("--safety", action="store_true", help="Also run separate adversarial safety probes.")
    p.add_argument("--safety-only", action="store_true", help="Run ONLY separate adversarial safety probes (0 Gemini calls).")
    p.add_argument("--no-cleanup", action="store_true", help="Do not delete synthetic eval users after run.")
    p.add_argument("--output-dir", type=Path, default=DEFAULT_REPORTS_DIR, help="Report output directory.")
    p.add_argument("--input-cost-per-1m", type=float, default=None, help="Optional USD input token rate per 1M tokens.")
    p.add_argument("--output-cost-per-1m", type=float, default=None, help="Optional USD output token rate per 1M tokens.")
    p.add_argument("--cost-rate-source", type=str, default=None, help="Optional label describing the token rate source.")
    return p.parse_args()


async def _main() -> int:
    args = parse_args()
    settings = get_settings()
    all_intents = load_intents()

    selected = [i for i in all_intents if i.intent_id >= args.start_id]
    if args.ids:
        wanted = {int(x.strip()) for x in args.ids.split(",") if x.strip()}
        selected = [i for i in all_intents if i.intent_id in wanted]
    if args.limit is not None:
        selected = selected[: args.limit]

    intent_results: list[dict] = []
    run_meta: dict = {
        "model": settings.gemini_model,
        "mode": "safety-only" if args.safety_only else "live-end-to-end",
        "api_base_url": args.api_base_url,
        "mcp_server_url": args.mcp_server_url,
        "total_original_intents": len(all_intents),
        "selected_count": 0 if args.safety_only else len(selected),
    }

    if not args.safety_only:
        print(f"Running {len(selected)} official intents (of {len(all_intents)}) against {args.api_base_url} using model={settings.gemini_model}...")
        intent_results, extra = await run_official_intents(
            selected,
            api_base_url=args.api_base_url,
            delay_seconds=args.delay_seconds,
            max_retries_429=args.max_retries_429,
            timeout_seconds=args.timeout_seconds,
            resume=args.resume,
            checkpoint_path=args.output_dir / ".checkpoint.json",
            cleanup=not args.no_cleanup,
        )
        run_meta.update(extra)

    safety_results: list[dict] = []
    if args.safety or args.safety_only:
        print("Running separate adversarial safety probes (0 Gemini API calls)...")
        safety_results = await run_adversarial_safety_probes(
            api_base_url=args.api_base_url,
            mcp_server_url=args.mcp_server_url,
            cleanup=not args.no_cleanup,
        )
        sp_ok = sum(1 for p in safety_results if p["passed"])
        print(f"Adversarial safety probes: {sp_ok}/{len(safety_results)} passed")

    custom_rates = None
    if args.input_cost_per_1m is not None and args.output_cost_per_1m is not None:
        custom_rates = {"input": args.input_cost_per_1m, "output": args.output_cost_per_1m}

    metrics = compute_metrics(
        total_original_intents=len(all_intents),
        intent_results=intent_results,
        safety_probe_results=safety_results if (args.safety or args.safety_only) else None,
        model_name=settings.gemini_model,
        token_rates_per_1m=custom_rates,
        cost_rate_source=args.cost_rate_source,
    )
    paths = generate_reports(
        run_metadata=run_meta,
        metrics=metrics,
        intent_results=intent_results,
        safety_probe_results=safety_results,
        output_dir=args.output_dir,
    )
    print("\nGenerated sanitized reports:")
    for name, path in paths.items():
        print(f"  {name}: {path}")
    oi = metrics["official_intents"]
    print(
        f"\nOfficial summary: attempted={oi['intents_attempted']} "
        f"passed={oi['passed_intents']} failed={oi['failed_intents']} "
        f"incomplete={oi['incomplete_intents']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
