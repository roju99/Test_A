#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Shortest paths (bus) – ID-only topology + deep ride-edge diagnostics.

Input  : bus_stops_continuous.csv
Columns: line, station_name, LAT, LONG, station_id, ID, direction, seq

Output : shortest_paths_bus.csv (+ shortest_paths_bus.parquet)

Notes:
- NYC: negative longitudes -> bucketing mit floor() statt int()
- Streaming-Output: CSV & Parquet in Batches, mit sichtbarem Fortschritt
"""

from pathlib import Path
import sys
import math
import os
import gc
from math import floor
from typing import Dict, Tuple, List

import numpy as np
import pandas as pd
import networkx as nx
import csv
import pyarrow as pa
import pyarrow.parquet as pq

# zentrale Parameter
from program.program_params import ProgramParams

SCRIPT_DIR = Path(__file__).parent
STATIONS_CSV = SCRIPT_DIR / "bus_stops_continuous.csv"
OUTPUT_PARQUET = SCRIPT_DIR / "shortest_paths_bus.parquet"

# Note: configuration values moved to ProgramParams (central config)

# ---- helper ----
def haversine_vec(slat: float, slon: float, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Vektorisierte Haversine-Entfernung (Meter) von (slat, slon) zu Arrays lat/lon."""
    R = 6371000.0
    p1 = np.radians(slat)
    p2 = np.radians(lat)
    dphi = np.radians(lat - slat)
    dl   = np.radians(lon - slon)
    a = np.sin(dphi/2.0)**2 + np.cos(p1) * np.cos(p2) * np.sin(dl/2.0)**2
    return 2.0 * R * np.arcsin(np.sqrt(a))

def format_path_output(path_ids: List[str], total_seconds: float) -> str:
    return f"[{', '.join(path_ids)}] -> {int(round(total_seconds))}"

def reconstruct_path_from_pred(pred: Dict[str, List[str]], src: str, tgt: str) -> List[str] | None:
    """Pfad aus Vorgänger-Map rekonstruieren (erstes Elternteil reicht)."""
    if src == tgt:
        return [src]
    if tgt not in pred:
        return None
    path = [tgt]
    cur = tgt
    while cur != src:
        parents = pred.get(cur)
        if not parents:
            return None
        cur = str(parents[0])
        path.append(cur)
    path.reverse()
    return path

# ---- graph ----
def build_graph(nodes: pd.DataFrame) -> nx.DiGraph:
    G = nx.DiGraph()
    BUS_SPEED_MPS = ProgramParams.BUS_SPEED_KMH * 1000.0 / 3600.0

    # Knoten
    for r in nodes.itertuples(index=False):
        G.add_node(
            str(r.ID),
            line=r.line,
            station_name=r.station_name,
            lat=float(r.LAT),
            lon=float(r.LONG),
            direction=str(r.direction),
            station_id=str(r.station_id)
        )

    # Ride-Kanten
    ride_edges_added = 0
    for (ln, d), grp in nodes.groupby(["line", "direction"], sort=False):
        grp_local = grp.copy()
        grp_local["seq"] = pd.to_numeric(grp_local["seq"], errors="coerce")
        grp_local = grp_local.dropna(subset=["seq"])
        if len(grp_local) < 2:
            continue
        ordered = grp_local.sort_values(["seq", "ID"], kind="mergesort")
        prev = None
        for row in ordered.itertuples(index=False):
            if prev is not None:
                dist_m = haversine_m(float(prev.LAT), float(prev.LONG), float(row.LAT), float(row.LONG))
                ride_sec = max(dist_m / BUS_SPEED_MPS, ProgramParams.MIN_RIDE_SEC)
                G.add_edge(str(prev.ID), str(row.ID),
                           kind="ride", line=ln, direction=str(d),
                           distance_m=dist_m, weight=ride_sec)
                ride_edges_added += 1
            prev = row
    print(f"[DEBUG] total ride edges added: {ride_edges_added}")

    # Transfer-Kanten (bidirektional) innerhalb ProgramParams.TRANSFER_RADIUS_M
    cell = max(ProgramParams.TRANSFER_RADIUS_M, 250.0)  # grobes Raster
    buckets: Dict[Tuple[int, int], List[Tuple[str, float, float]]] = {}

    # NYC-spezifische Meter/Grad: ~40.7°
    m_per_deg_lat = 111_132.0
    m_per_deg_lon = 78_847.0  # ~cos(40.7°) * 111_320 (NYC)

    def bucket_key(lat: float, lon: float) -> Tuple[int, int]:
        bx = floor((lon * m_per_deg_lon) / cell)  # wichtig: floor für negative Lons
        by = floor((lat * m_per_deg_lat) / cell)
        return bx, by

    for r in nodes.itertuples(index=False):
        k = bucket_key(float(r.LAT), float(r.LONG))
        buckets.setdefault(k, []).append((str(r.ID), float(r.LAT), float(r.LONG)))

    neigh = [(-1,-1),(-1,0),(-1,1),(0,-1),(0,0),(0,1),(1,-1),(1,0),(1,1)]
    for k, points in buckets.items():
        for dx, dy in neigh:
            k2 = (k[0] + dx, k[1] + dy)
            if k2 not in buckets:
                continue
            pts2 = buckets[k2]
            for id1, lat1, lon1 in points:
                for id2, lat2, lon2 in pts2:
                    if id1 >= id2:
                        continue
                    dist = haversine_m(lat1, lon1, lat2, lon2)
                    if dist <= ProgramParams.TRANSFER_RADIUS_M:
                        w = ProgramParams.TRANSFER_PENALTY_SEC + dist / ProgramParams.WALK_SPEED_MPS
                        # Hinweg
                        if G.has_edge(id1, id2):
                            if G[id1][id2].get("kind") != "ride":
                                if w < G[id1][id2].get("weight", float("inf")):
                                    G[id1][id2].update(kind="transfer", distance_m=dist, weight=w)
                        else:
                            G.add_edge(id1, id2, kind="transfer", distance_m=dist, weight=w)
                        # Rückweg
                        if G.has_edge(id2, id1):
                            if G[id2][id1].get("kind") != "ride":
                                if w < G[id2][id1].get("weight", float("inf")):
                                    G[id2][id1].update(kind="transfer", distance_m=dist, weight=w)
                        else:
                            G.add_edge(id2, id1, kind="transfer", distance_m=dist, weight=w)

    return G

def haversine_m(lat1, lon1, lat2, lon2) -> float:
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl   = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))

# ---- diagnostics ----
def run_debug_checks(G: nx.DiGraph, nodes: pd.DataFrame) -> None:
    id_set = set(nodes["ID"].astype(str))
    ride_cnt = sum(1 for _,_,d in G.edges(data=True) if d.get("kind") == "ride")
    transfer_cnt = G.number_of_edges() - ride_cnt
    print(f"[DEBUG] ride edges in graph: {ride_cnt}")
    print(f"[DEBUG] transfer edges in graph: {transfer_cnt}")

    wrong_space = [
        (u, v) for u, v, d in G.edges(data=True)
        if d.get("kind") == "ride" and (u not in id_set or v not in id_set)
    ]
    print(f"[DEBUG] ride edges NOT in ID-space: {len(wrong_space)} (should be 0)")
    if wrong_space[:3]:
        print("[DEBUG] example wrong ride edge:", wrong_space[0])

    try:
        (ln, d), grp = next(iter(nodes.groupby(["line", "direction"])))
        grp = grp.copy()
        grp["seq"] = pd.to_numeric(grp["seq"], errors="coerce")
        grp = grp.dropna(subset=["seq"]).sort_values(["seq", "ID"])
        probe_ids = grp["ID"].astype(str).head(8).tolist()
        print(f"[DEBUG] first group: line={ln}, direction={d}, first IDs by seq: {probe_ids}")
        if len(probe_ids) >= 2:
            ok_all = True
            for a, b in zip(probe_ids, probe_ids[1:]):
                ok = G.has_edge(a, b) and G[a][b].get("kind") == "ride"
                print(f"[DEBUG] ride {a}->{b} exists:", ok)
                ok_all &= ok
            print("[DEBUG] first chain intact:", ok_all)
    except StopIteration:
        print("[DEBUG] no (line,direction) groups found.")

    special_ids = ["1", "4", "6", "8", "10"]
    have_all = all(x in id_set for x in special_ids)
    if have_all:
        ok_all = True
        for a, b in zip(special_ids, special_ids[1:]):
            ok = G.has_edge(a, b) and G[a][b].get("kind") == "ride"
            print(f"[DEBUG] (special) ride {a}->{b} exists:", ok)
            ok_all &= ok
        print("[DEBUG] (special) chain 1->4->6->8->10 intact:", ok_all)
    else:
        missing = [x for x in special_ids if x not in id_set]
        print(f"[DEBUG] (special) IDs not all present, missing: {missing}")

    if "1" in id_set and "10" in id_set:
        tr = (G.has_edge("1", "10") and G["1"]["10"].get("kind") == "transfer")
        print(f"[DEBUG] transfer 1->10 exists:", tr)

# ---- pipeline ----
def main():
    if not STATIONS_CSV.exists():
        sys.stderr.write(f"[ERR] Stationsdatei nicht gefunden: {STATIONS_CSV}\n")
        sys.exit(1)

    nodes = pd.read_csv(STATIONS_CSV, dtype=str)

    required = {"line","station_name","LAT","LONG","station_id","ID","direction","seq"}
    missing = required.difference(nodes.columns)
    if missing:
        sys.stderr.write(f"[ERR] Stationsdatei fehlt Spalten: {sorted(missing)}\n")
        sys.exit(1)

    # Typen
    nodes["LAT"] = pd.to_numeric(nodes["LAT"], errors="coerce")
    nodes["LONG"] = pd.to_numeric(nodes["LONG"], errors="coerce")
    nodes["seq"] = pd.to_numeric(nodes["seq"], errors="coerce")

    nan_seq = nodes["seq"].isna().sum()
    if nan_seq:
        print(f"[WARN] {nan_seq} rows with NaN seq. They will be ignored for ride edges.")
    nodes = nodes.dropna(subset=["LAT", "LONG", "seq"])

    # Richtung vereinheitlichen
    nodes["direction"] = nodes["direction"].astype(str).str.extract(r"(\d)", expand=False).fillna("")

    # ID muss eindeutig sein
    if not nodes["ID"].is_unique:
        sys.stderr.write("[ERR] Spalte 'ID' ist nicht eindeutig – 1 Node = 1 ID erforderlich.\n")
        sys.exit(1)

    # --- Precompute für schnellen Radius-Check ---
    id_arr  = nodes["ID"].astype(str).to_numpy()
    lat_arr = nodes["LAT"].to_numpy(dtype=float)
    lon_arr = nodes["LONG"].to_numpy(dtype=float)
    id_to_idx = {id_arr[i]: i for i in range(len(id_arr))}

    def targets_within_radius(src_id: str, radius_m: float) -> List[str]:
        """Vektorisiert, ohne apply; nutzt vorgefertigte Arrays."""
        idx = id_to_idx.get(str(src_id))
        if idx is None:
            return []
        slat = float(lat_arr[idx]); slon = float(lon_arr[idx])
        dist = haversine_vec(slat, slon, lat_arr, lon_arr)
        mask = dist <= radius_m
        if mask.sum() == 0:
            return []
        cand = id_arr[mask].tolist()
        if str(src_id) in cand:
            cand.remove(str(src_id))
        return cand

    # Quellen
    all_sources = id_arr.tolist()
    if ProgramParams.MAX_SOURCES is not None:
        all_sources = all_sources[: ProgramParams.MAX_SOURCES]

    print("[INFO] baue Graph …")
    G = build_graph(nodes)
    print(f"[INFO] Knoten: {G.number_of_nodes():,}  Kanten: {G.number_of_edges():,}")

    run_debug_checks(G, nodes)

    # --- Kürzeste Wege: Streaming-Output ---
    Rm = ProgramParams.RADIUS_KM * 1000.0
    pair_count = 0


    # Parquet
    pa_schema = pa.schema([
        ("start_station", pa.string()),
        ("end_station",   pa.string()),
        ("connection",    pa.string()),
    ])
    pq_writer = pq.ParquetWriter(OUTPUT_PARQUET, pa_schema, compression="zstd")
    pq_buf = {"start_station": [], "end_station": [], "connection": []}

    try:
        for i, src in enumerate(all_sources, 1):
            tgt_ids = targets_within_radius(src, Rm)
            if not tgt_ids:
                continue

            # Speicherarm: predecessor + distance
            try:
                pred, dist = nx.dijkstra_predecessor_and_distance(G, src, weight="weight")
            except Exception as e:
                print(f"[WARN] Dijkstra für {src} fehlgeschlagen: {e}", file=sys.stderr)
                continue

            for tgt in tgt_ids:
                if tgt == src:
                    continue
                d = dist.get(tgt)
                if d is None:
                    continue
                path_ids = reconstruct_path_from_pred(pred, src, tgt)
                if not path_ids:
                    continue

                conn = format_path_output(path_ids, float(d))

                # Parquet batch
                pq_buf["start_station"].append(src)
                pq_buf["end_station"].append(tgt)
                pq_buf["connection"].append(conn)
                if len(pq_buf["start_station"]) >= ProgramParams.PARQUET_WRITE_BATCH:
                    pq_writer.write_table(pa.table(pq_buf, schema=pa_schema))
                    pq_buf = {"start_station": [], "end_station": [], "connection": []}
                    print(f"[INFO] Parquet flush nach {pair_count:,} Paaren")

                pair_count += 1

            # große Dicts freigeben
            del pred, dist
            gc.collect()

            if i % 50 == 0:
                print(f"[INFO] verarbeitet: {i} Start-Stationen, bisher {pair_count:,} Paare")


        if pq_buf["start_station"]:
            pq_writer.write_table(pa.table(pq_buf, schema=pa_schema))

    finally:
        pq_writer.close()

    print(f"[OK] Geschrieben (Parquet/pyarrow, zstd): {OUTPUT_PARQUET.resolve()}")
    print(f"[OK] Paare: {pair_count:,}")
    print("[OK] Fertig.")

if __name__ == "__main__":
    main()
