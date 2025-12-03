#!/usr/bin/env python3
"""
Simple CLI entrypoint to run one benchmark case on the cluster.
Cases:
 - baseline: only baseline on the 7 test days
 - general | weekday_weekend | time_of_day | combined: trains 14 days then tests 7 days

Examples:
  python -m code.run_benchmark_case --case general
  python -m code.run_benchmark_case --case baseline
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from typing import Dict, List

from logger import LOGGER
from program.program_params import Mode, ProgramParams
from main import start_baseline_performance
from state.state_value_table import StateValueTable

# Import benchmark utilities
from benchmark_conditional import (
    train_strategy_models,
    test_strategy_performance,
    generate_comparison_report,
    collect_performance_metrics,
)


def _reset_runtime_state():
    """Reset flags likely modified during training/testing between runs."""
    ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
    ProgramParams.EXECUTION_MODE = None
    ProgramParams.AUTO_IMPORT_STATE_TABLE = True
    # Ensure state table object is reinitialized on next use
    StateValueTable.reset()


def run_baseline_only() -> Dict[str, List[Dict]]:
    """Run baseline only on the standard 7-day test window and return results structure.

    The output shape mimics test_strategy_performance so downstream CSV save works.
    """
    # Ensure quick smoke test window for baseline-only unless changed
    ProgramParams.QUICK_TEST_MODE = False
    prev_tag = ProgramParams.OUTPUT_TAG
    ProgramParams.OUTPUT_TAG = "baseline"

    if ProgramParams.QUICK_TEST_MODE:
        test_dates = [datetime(2023, 7, 10), datetime(2023, 7, 15)]
    else:
        test_dates = [datetime(2023, 7, 15) + timedelta(days=i) for i in range(7)]

    results: List[Dict] = []

    for test_date in test_dates:
        ProgramParams.SIMULATION_DATE = test_date
        ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
        ProgramParams.EXECUTION_MODE = Mode.BASELINE_PERFORMANCE
        date_str = test_date.strftime('%Y-%m-%d')
        LOGGER.info(f"[baseline] Testing baseline on {date_str} ({ProgramParams.DAY_TYPE_STRING()})")

        # Run baseline
        start_baseline_performance()
        baseline_metrics = collect_performance_metrics(f"baseline_only_{date_str}")

        results.append({
            'date': test_date,
            'day_type': ProgramParams.DAY_TYPE_STRING(),
            'condition_key': None,
            'baseline': baseline_metrics,
            'qlearning': {'error': 'no qlearning in baseline-only'},
            'baseline_time': 0.0,   # not tracked here; optional
            'qlearning_time': 0.0,
        })

    _reset_runtime_state()
    ProgramParams.OUTPUT_TAG = prev_tag
    return { 'strategy': 'baseline', 'results': results }


def run_strategy(strategy: str) -> Dict:
    """Train and test a single strategy end-to-end and return results structure."""
    # Ensure full benchmark window
    ProgramParams.QUICK_TEST_MODE = False
    # Always retrain for cluster runs unless user toggles it in ProgramParams
    # ProgramParams.FORCE_RETRAIN = True  # respect repository default

    ok = train_strategy_models(strategy)
    if not ok:
        raise RuntimeError(f"Training failed for strategy '{strategy}'")
    results = test_strategy_performance(strategy)
    return results


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one conditional benchmark case")
    parser.add_argument(
        "--case",
        required=True,
        help=(
            "Which case to run: baseline | general | weekday_weekend | time_of_day | combined. "
            "Alias 'weekend_weekday' and 'baselin' are accepted."
        ),
    )
    parser.add_argument(
        "--no-report",
        action="store_true",
        help="Skip printing the console comparison report",
    )
    args = parser.parse_args(argv)

    # Normalize case names and synonyms
    case = args.case.strip().lower()
    if case in {"weekend_weekday", "weekday-weekend"}:
        case = "weekday_weekend"
    if case in {"baselin", "base", "baseline_only"}:
        case = "baseline"

    try:
        if case == "baseline":
            strategy_results = run_baseline_only()
            if not args.no_report:
                generate_comparison_report([strategy_results])
            return 0

        if case not in {"general", "weekday_weekend", "time_of_day", "combined"}:
            raise ValueError(
                "Unknown case. Use: baseline | general | weekday_weekend | time_of_day | combined"
            )

        strategy_results = run_strategy(case)
        # Save CSV and optionally print a one-strategy report
        if not args.no_report:
            generate_comparison_report([strategy_results])
        return 0

    except Exception as e:
        LOGGER.error(f"Run failed: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
