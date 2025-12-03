#!/usr/bin/env python3
import argparse
import os
import re
import csv
from datetime import datetime
from typing import List, Tuple

import numpy as np
import pandas as pd

# Optional heavy imports used only for JSD calc against subway distribution
# and mapping vehicle positions to city parts.
from grid.grid import Grid
from location.location import Location


def find_strategy_files(base_path: str, strategy: str) -> List[str]:
    """Find files for a specific strategy (e.g., 'combined', 'general', etc.)"""
    pattern = re.compile(rf"^tripdata_{re.escape(strategy)}_general_(\d{{4}}-\d{{2}}-\d{{2}})\.csv$")
    dates = []
    if not os.path.isdir(base_path):
        return dates
    for name in os.listdir(base_path):
        m = pattern.match(name)
        if m:
            dates.append(m.group(1))
    return sorted(dates)


def load_concat_strategy(base_path: str, file_type: str, strategy: str, dates: List[str]) -> pd.DataFrame:
    """Load and concatenate files for a specific strategy and file type"""
    dfs = []
    for d in dates:
        # Try strategy-specific file first, then fall back to date-only format for compatibility
        strategy_file = os.path.join(base_path, f"{file_type}_{strategy}_general_{d}.csv")
        date_file = os.path.join(base_path, f"{file_type}_{d}.csv")
        
        for p in [strategy_file, date_file]:
            if os.path.exists(p):
                try:
                    dfs.append(pd.read_csv(p))
                    break  # Found file, stop trying
                except Exception:
                    continue  # Try next file or skip
    if dfs:
        return pd.concat(dfs, ignore_index=True)
    return pd.DataFrame()


def load_orders_for_dates(repo_root: str, dates: List[str]) -> pd.DataFrame:
    # Try for_hire first, then yellow_cab
    dfs = []
    for d in dates:
        for sub in ("for_hire", "yellow_cab"):
            p = os.path.join(repo_root, "data", sub, f"orders_{d}.csv")
            if os.path.exists(p):
                try:
                    dfs.append(pd.read_csv(p))
                    break
                except Exception:
                    pass
    if dfs:
        return pd.concat(dfs, ignore_index=True)
    return pd.DataFrame()


def jensen_shannon_divergence(p: np.ndarray, q: np.ndarray) -> float:
    # JSD(P||Q) = sqrt(0.5*KL(P||M) + 0.5*KL(Q||M)), M = (P+Q)/2
    def _kl(a, b):
        mask = (a > 0) & (b > 0)
        return np.sum(a[mask] * (np.log(a[mask]) - np.log(b[mask])))
    m = 0.5 * (p + q)
    return float(np.sqrt(0.5 * _kl(p, m) + 0.5 * _kl(q, m)))


def calculate_vehicle_distribution(vehicle_data: pd.DataFrame, repo_root: str) -> float:
    try:
        # Build subway distribution per city part from CSV
        subway_distribution = {"Manhattan": 0, "Bronx": 0, "Queens": 0, "Brooklyn": 0}
        subway_file = os.path.join(repo_root, "data", "subway_data_city_parts.csv")
        if not os.path.exists(subway_file):
            return 0.0  # Return 0 if subway data not available
            
        with open(subway_file, mode="r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                subway_distribution[row["city_part"]] += 1

        # Map zone to city part
        zone_to_city_part = {}
        zone_file = os.path.join(repo_root, "data", "zone_city_parts.csv")
        if not os.path.exists(zone_file):
            return 0.0  # Return 0 if zone mapping not available
            
        with open(zone_file, mode="r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                zone_to_city_part[int(row["zone_id"])] = row["city_part"]

        # Count vehicle positions per city part via Grid
        vehicle_distribution = {"Manhattan": 0, "Bronx": 0, "Queens": 0, "Brooklyn": 0}
        grid = Grid.get_instance()
        for _, row in vehicle_data.iterrows():
            try:
                z = grid.find_zone(Location(row["lat"], row["lon"]))
                cp = zone_to_city_part.get(z.id)
                if cp in vehicle_distribution:
                    vehicle_distribution[cp] += 1
            except Exception:
                continue

        subway_vec = np.array(list(subway_distribution.values()), dtype=float)
        vehicle_vec = np.array(list(vehicle_distribution.values()), dtype=float)
        subway_vec /= subway_vec.sum() if subway_vec.sum() > 0 else 1.0
        vehicle_vec /= vehicle_vec.sum() if vehicle_vec.sum() > 0 else 1.0

        return jensen_shannon_divergence(subway_vec, vehicle_vec)
    except Exception:
        # Return 0 if any part of JSD calculation fails
        return 0.0


def compute_overview(base_path: str, strategy: str = None) -> Tuple[dict, str]:
    # Resolve repo root relative to this script
    repo_root = os.path.dirname(os.path.abspath(__file__))

    if strategy:
        dates = find_strategy_files(base_path, strategy)
        if not dates:
            raise SystemExit(f"No tripdata files found for strategy '{strategy}' under {base_path}")
        
        # Load strategy-specific files
        tripdata = load_concat_strategy(base_path, "tripdata", strategy, dates)
        datarl = load_concat_strategy(base_path, "relocation_trip_data", strategy, dates)
        datadriver = load_concat_strategy(base_path, "driverdata", strategy, dates)
    else:
        # Fallback to original date-based discovery for backward compatibility
        pattern = re.compile(r"^tripdata(\d{4}-\d{2}-\d{2})\.csv$")
        dates = []
        if os.path.isdir(base_path):
            for name in os.listdir(base_path):
                m = pattern.match(name)
                if m:
                    dates.append(m.group(1))
        dates = sorted(dates)
        
        if not dates:
            raise SystemExit(f"No tripdata files found under {base_path}")
        
        # Use original loading logic
        dfs = []
        for d in dates:
            p = os.path.join(base_path, f"tripdata{d}.csv")
            if os.path.exists(p):
                try:
                    dfs.append(pd.read_csv(p))
                except Exception:
                    pass
        tripdata = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        
        dfs = []
        for d in dates:
            p = os.path.join(base_path, f"relocation_trip_data{d}.csv")
            if os.path.exists(p):
                try:
                    dfs.append(pd.read_csv(p))
                except Exception:
                    pass
        datarl = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        
        dfs = []
        for d in dates:
            p = os.path.join(base_path, f"vehicle_data{d}.csv")
            if os.path.exists(p):
                try:
                    dfs.append(pd.read_csv(p))
                except Exception:
                    pass
        datadriver = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

    orders = load_orders_for_dates(repo_root, dates)

    out = {
        "Average time reduction per vehicle per hour in minutes": 0.0,
        "Amount of served orders per day": 0,
        "Combi route quota": "0.00%",
        "Average vehicle route length in meters": 0.0,
        "Vehicle workload": "0.00%",
        "Relocation workload": "0.00%",
        "Idling quota": "0.00%",
        "Average time reduction per order in minutes": 0.0,
        "Median time reduction per order in minutes": 0.0,
        "Upper quantile time reduction per order in minutes": 0.0,
        "Lower quantile time reduction per order in minutes": 0.0,
        "Percentage of accepted orders": 0.0,
        "Average distance of relocation in meters": 0.0,
        "Jensen-Shannon-Divergence": 0.0,
    }

    ndays = max(1, len(dates))

    # Average time reduction per vehicle-hour
    if not tripdata.empty and not datadriver.empty:
        total_tr_min = float(tripdata["time_reduction"].sum()) / 60.0
        # Use observed vehicle ids to estimate fleet size for that run
        unique_vehicles = datadriver["id"].nunique() if "id" in datadriver.columns else 1
        unique_vehicles = max(1, int(unique_vehicles))
        out["Average time reduction per vehicle per hour in minutes"] = round(
            total_tr_min / 24.0 / ndays / unique_vehicles, 2
        )

    # Served orders per day
    if not tripdata.empty:
        out["Amount of served orders per day"] = int(len(tripdata) / ndays)

    # Combi route quota
    if not tripdata.empty and "combi_route" in tripdata.columns:
        out["Combi route quota"] = f"{round(100.0 * float(tripdata['combi_route'].mean()), 2)}%"

    # Average vehicle route length
    if not tripdata.empty and "total_vehicle_distance" in tripdata.columns:
        out["Average vehicle route length in meters"] = round(
            float(tripdata["total_vehicle_distance"].mean()), 2
        )

    # Workloads
    if not datadriver.empty and "status" in datadriver.columns:
        total_rows = len(datadriver)
        if total_rows > 0:
            occ = (datadriver["status"] == "occupied").sum()
            rel = (datadriver["status"] == "relocation").sum()
            idle = (datadriver["status"] == "idling").sum()
            out["Vehicle workload"] = f"{round(100.0 * occ / total_rows, 2)}%"
            out["Relocation workload"] = f"{round(100.0 * rel / total_rows, 2)}%"
            out["Idling quota"] = f"{round(100.0 * idle / total_rows, 2)}%"

    # Time reduction stats per order
    if not tripdata.empty and "time_reduction" in tripdata.columns:
        tr_minutes = tripdata["time_reduction"] / 60.0
        out["Average time reduction per order in minutes"] = round(float(tr_minutes.mean()), 2)
        out["Median time reduction per order in minutes"] = round(float(tr_minutes.median()), 2)
        out["Upper quantile time reduction per order in minutes"] = round(float(tr_minutes.quantile(0.75)), 2)
        out["Lower quantile time reduction per order in minutes"] = round(float(tr_minutes.quantile(0.25)), 2)

    # Percentage of accepted orders (needs orders data)
    if not tripdata.empty and not orders.empty:
        out["Percentage of accepted orders"] = round(100.0 * len(tripdata) / max(1, len(orders)), 2)

    # Average relocation distance
    if not datarl.empty and "distance" in datarl.columns:
        out["Average distance of relocation in meters"] = round(float(datarl["distance"].mean()), 2)

    # Jensen-Shannon-Divergence
    jsd = 0.0
    jsd = calculate_vehicle_distribution(datadriver, repo_root)
    out["Jensen-Shannon-Divergence"] = round(jsd, 4)

    # Prepare output path
    figures_path = os.path.join(base_path, "figures")
    os.makedirs(figures_path, exist_ok=True)
    
    # Include strategy in filename if provided
    filename = f"analysis_results_{strategy}.txt" if strategy else "analysis_results.txt"
    result_file = os.path.join(figures_path, filename)

    lines = []
    for k, v in out.items():
        lines.append(f"{k}: {v}\n")

    with open(result_file, "w") as f:
        f.writelines(lines)

    return out, result_file


def main():
    parser = argparse.ArgumentParser(description="Compute overview statistics for a run.")
    strategy = "general"
    path = f"code/data_output/{strategy}"
    

    out, result_file = compute_overview(path, strategy)
    strategy_info = f" for strategy '{strategy}'" if strategy else ""
    print(f"Wrote results{strategy_info} to: {result_file}")
    for k, v in out.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
