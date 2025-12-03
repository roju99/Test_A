#!/usr/bin/env python3
"""
Quick diagnostics for tripdata outputs in code/data_output.

What it does:
- Scans code/data_output/tripdata_*.csv
- For each file, computes overall metrics and a combi vs direct breakdown:
  * total_trips, avg_time_reduction, total_time_savings_sec
  * combi_share, combi_count, direct_count
  * combi/direct avg_time_reduction and total_time_savings_sec
- Tries to parse method (baseline/qlearning), strategy, date, day_type from filename.
- Writes two CSVs into code/data_output:
  * quick_diagnostics_summary_YYYYMMDD_HHMMSS.csv (one row per tripdata file)
  * quick_diagnostics_pairs_YYYYMMDD_HHMMSS.csv (paired baseline vs qlearning deltas per strategy/date/day_type when both exist)

Usage:
  python code/data_analysis/quick_diagnostics.py
"""

from __future__ import annotations

import os
import sys
import glob
import math
from datetime import datetime
from typing import Dict, Optional, Tuple

import pandas as pd


DATA_DIR = os.path.join("code", "data_output")


KNOWN_STRATEGIES = {
    "general",
    "weekday_weekend",
    "time_of_day",
    "combined",
}


def parse_trip_file_name(path: str) -> Dict[str, Optional[str]]:
    """Parse metadata from a tripdata filename.

    Supported patterns (prefix after 'tripdata_'):
      - baseline_{strategy}_{YYYY-MM-DD}
      - {strategy}_{YYYY-MM-DD}
      - baseline_extended_{YYYY-MM-DD}_{day_type}
      - general_extended_{YYYY-MM-DD}_{day_type}

    Returns a dict with fields: method, strategy, date, day_type, label
    Fields may be None when not inferable.
    """
    base = os.path.basename(path)
    name, _ = os.path.splitext(base)
    if not name.startswith("tripdata_"):
        return {"method": None, "strategy": None, "date": None, "day_type": None, "label": name}
    meta = name[len("tripdata_"):]
    toks = meta.split("_")

    # Defaults
    method: Optional[str] = None
    strategy: Optional[str] = None
    date: Optional[str] = None
    day_type: Optional[str] = None
    label: str = meta

    if not toks:
        return {"method": None, "strategy": None, "date": None, "day_type": None, "label": meta}

    if toks[0] == "baseline":
        method = "baseline"
        if len(toks) >= 2 and toks[1] == "extended":
            # baseline_extended_YYYY-MM-DD_{day}
            strategy = "general"
            if len(toks) >= 3:
                date = toks[2]
            if len(toks) >= 4:
                day_type = toks[3]
        else:
            # baseline_{strategy}_{YYYY-MM-DD}_{day_type?}
            if len(toks) >= 2:
                strategy = toks[1]
            if len(toks) >= 3:
                date = toks[2]
            if len(toks) >= 4:
                day_type = toks[3]
    else:
        # Assume qlearning
        method = "qlearning"
        if len(toks) >= 2 and toks[1] == "extended":
            # {strategy}_extended_YYYY-MM-DD_{day}
            strategy = toks[0]
            if len(toks) >= 3:
                date = toks[2]
            if len(toks) >= 4:
                day_type = toks[3]
        else:
            # {strategy}_{YYYY-MM-DD}_{day_type?}
            strategy = toks[0] if toks[0] in KNOWN_STRATEGIES else toks[0]
            if len(toks) >= 2:
                date = toks[1]
            if len(toks) >= 3:
                day_type = toks[2]

    return {
        "method": method,
        "strategy": strategy,
        "date": date,
        "day_type": day_type,
        "label": label,
    }


def safe_mean(series: pd.Series) -> float:
    try:
        return float(series.mean()) if len(series) > 0 else float("nan")
    except Exception:
        return float("nan")


def safe_sum(series: pd.Series) -> float:
    try:
        return float(series.sum()) if len(series) > 0 else 0.0
    except Exception:
        return 0.0


def compute_file_metrics(path: str) -> Optional[Dict]:
    try:
        df = pd.read_csv(path)
    except Exception as e:
        print(f"[WARN] Failed to read {path}: {e}")
        return None

    if df.empty:
        print(f"[INFO] Empty dataframe: {path}")
        return None

    # Normalize combi_route to boolean
    if "combi_route" not in df.columns:
        print(f"[WARN] No combi_route column in {path}")
        return None
    combi_col = df["combi_route"]
    if combi_col.dtype == object:
        df["combi_route"] = combi_col.astype(str).str.lower().isin(["true", "1", "t", "yes"])  # type: ignore

    meta = parse_trip_file_name(path)

    # Overall
    total_trips = int(len(df))
    avg_tr = safe_mean(df["time_reduction"]) if "time_reduction" in df.columns else float("nan")
    total_tr_sec = safe_sum(df["time_reduction"]) if "time_reduction" in df.columns else 0.0
    combi_share = float((df["combi_route"] == True).mean())  # noqa: E712

    # Split
    combi_df = df[df["combi_route"] == True]  # noqa: E712
    direct_df = df[df["combi_route"] == False]  # noqa: E712

    combi_count = int(len(combi_df))
    direct_count = int(len(direct_df))

    combi_avg_tr = safe_mean(combi_df["time_reduction"]) if not combi_df.empty else float("nan")
    direct_avg_tr = safe_mean(direct_df["time_reduction"]) if not direct_df.empty else float("nan")

    combi_total_tr_sec = safe_sum(combi_df["time_reduction"]) if not combi_df.empty else 0.0
    direct_total_tr_sec = safe_sum(direct_df["time_reduction"]) if not direct_df.empty else 0.0

    avg_vehicle_time = safe_mean(df["vehicle_trip_time"]) if "vehicle_trip_time" in df.columns else float("nan")

    return {
        "file": os.path.basename(path),
        "method": meta.get("method"),
        "strategy": meta.get("strategy"),
        "date": meta.get("date"),
        "day_type": meta.get("day_type"),
        "label": meta.get("label"),
        "total_trips": total_trips,
        "avg_time_reduction": avg_tr,
        "total_time_savings_sec": total_tr_sec,
        "combi_share": combi_share,
        "combi_count": combi_count,
        "direct_count": direct_count,
        "combi_avg_time_reduction": combi_avg_tr,
        "direct_avg_time_reduction": direct_avg_tr,
        "combi_total_time_savings_sec": combi_total_tr_sec,
        "direct_total_time_savings_sec": direct_total_tr_sec,
        "avg_vehicle_time": avg_vehicle_time,
    }


def build_pairs_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Create a paired baseline vs qlearning summary by (strategy, date, day_type).

    Returns a DataFrame with deltas when both methods exist for the same key.
    """
    key_cols = ["strategy", "date", "day_type"]
    # Ensure keys exist
    for c in key_cols:
        if c not in df.columns:
            df[c] = None

    pivot_cols = [
        "total_trips",
        "avg_time_reduction",
        "total_time_savings_sec",
        "combi_share",
        "combi_count",
        "direct_count",
        "combi_avg_time_reduction",
        "direct_avg_time_reduction",
    ]

    # Select rows with method in baseline/qlearning and not-null strategy + date
    sub = df[(df["method"].isin(["baseline", "qlearning"])) & df["strategy"].notna() & df["date"].notna()]
    if sub.empty:
        return pd.DataFrame()

    # Build pairs using groupby
    groups = sub.groupby(key_cols, dropna=False)
    rows = []
    for key, g in groups:
        if set(g["method"]) >= {"baseline", "qlearning"}:
            # Compute deltas qlearning - baseline
            base = g[g["method"] == "baseline"].iloc[0]
            ql = g[g["method"] == "qlearning"].iloc[0]
            row = {"strategy": key[0], "date": key[1], "day_type": key[2]}
            for col in pivot_cols:
                row[f"baseline_{col}"] = base.get(col, math.nan)
                row[f"qlearning_{col}"] = ql.get(col, math.nan)
                try:
                    row[f"delta_{col}"] = float(ql.get(col, math.nan)) - float(base.get(col, math.nan))
                except Exception:
                    row[f"delta_{col}"] = math.nan
            # Derived percentages
            try:
                row["delta_total_trips_pct"] = (row["delta_total_trips"] / row["baseline_total_trips"]) * 100.0 if row["baseline_total_trips"] else math.nan
            except Exception:
                row["delta_total_trips_pct"] = math.nan
            rows.append(row)
    return pd.DataFrame(rows)


def main() -> int:
    pattern = os.path.join(DATA_DIR, "tripdata_*.csv")
    files = sorted(glob.glob(pattern))
    if not files:
        print(f"No files matching {pattern}")
        return 1

    print(f"Scanning {len(files)} tripdata files under {DATA_DIR} ...")
    records = []
    for f in files:
        rec = compute_file_metrics(f)
        if rec:
            records.append(rec)

    if not records:
        print("No usable tripdata files found.")
        return 1

    df = pd.DataFrame(records)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_summary = os.path.join(DATA_DIR, f"quick_diagnostics_summary_{ts}.csv")
    out_pairs = os.path.join(DATA_DIR, f"quick_diagnostics_pairs_{ts}.csv")

    df.to_csv(out_summary, index=False)
    print(f"Wrote per-file summary: {out_summary}")

    pairs = build_pairs_summary(df)
    if not pairs.empty:
        pairs.to_csv(out_pairs, index=False)
        print(f"Wrote baseline vs qlearning pairs: {out_pairs}")
    else:
        print("No baseline/qlearning pairs found for comparison.")

    # Also print a compact view to stdout for quick eyeballing
    display_cols = [
        "file", "method", "strategy", "date", "day_type",
        "total_trips", "avg_time_reduction", "combi_share",
        "combi_count", "direct_count",
        "combi_avg_time_reduction", "direct_avg_time_reduction",
    ]
    to_show = [c for c in display_cols if c in df.columns]
    print("\nPreview (first 20 rows):")
    print(df[to_show].head(20).to_string(index=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
