#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Erzeuge eine kompakte Stationsliste je (Linie, Richtung), einmalig pro Station:
Eingabe:  combined_datasets_bus_trips.csv  (enthält stop_sequence + canonical_seq)
Ausgabe:  nyc_bus_stations_by_line_direction.csv

Zielspalten (Legacy-kompatible ersten 6 Spalten):
- line, station_name, LAT, LONG, station_id, ID
Zusätzliche Spalten für unsere Pipeline:
- direction, seq

Hinweise:
- seq = kanonische Reihenfolge je (line, direction), bevorzugt aus 'canonical_seq'.
- Falls 'canonical_seq' fehlt, wird sie aus 'stop_sequence' via Median je (route_id, direction_, Stop_ID) abgeleitet.
- ID = globale, eindeutige, numerische ID (1..N), deterministisch nach (line, seq, station_id).
"""

from pathlib import Path
import argparse
import sys
import pandas as pd


def build_parser() -> argparse.ArgumentParser:
    """CLI mit relativen Standardpfaden zum Skriptverzeichnis."""
    script_dir = Path(__file__).parent  # Ordner, in dem dieses Skript liegt
    p = argparse.ArgumentParser(description="Reduce GTFS trip-level stops to unique (line, station, direction) and keep canonical order (legacy-first columns).")
    p.add_argument(
        "--input",
        type=Path,
        default=script_dir / "combined_datasets_bus_trips.csv",
        help="Pfad zur Eingabe-CSV (Standard: Datei im selben Ordner wie das Skript)",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=script_dir / "bus_stops_continuous.csv",
        help="Pfad zur Ausgabe-CSV (Standard: Datei im selben Ordner wie das Skript)",
    )
    return p


# Pflicht-/Optionals palten
REQUIRED_BASE = [
    "Stop_ID", "Stop_name", "stop_lat", "stop_lon", "route_id", "direction_"
]
OPTIONAL_COLS = ["canonical_seq", "stop_sequence"]  # wir nutzen preferiert canonical_seq


def main():
    args = build_parser().parse_args()

    if not args.input.exists():
        sys.stderr.write(f"[ERR] Eingabedatei nicht gefunden: {args.input}\n")
        sys.exit(1)

    # Spaltenverfügbarkeit prüfen
    header = pd.read_csv(args.input, nrows=0)
    present = set(header.columns)
    missing_req = [c for c in REQUIRED_BASE if c not in present]
    if missing_req:
        sys.stderr.write(f"[ERR] Eingabe fehlt Spalten: {missing_req}\nVorhanden: {sorted(present)}\n")
        sys.exit(1)

    usecols = [c for c in (REQUIRED_BASE + OPTIONAL_COLS) if c in present]

    # 1) Einlesen
    df = pd.read_csv(args.input, usecols=usecols, dtype=str)

    # 2) Normalisieren / trimmen
    for c in ["Stop_ID", "Stop_name", "route_id", "direction_"]:
        df[c] = df[c].astype(str).str.strip()

    # Koordinaten zu float → invalide entfernen
    df["stop_lat"] = pd.to_numeric(df["stop_lat"], errors="coerce")
    df["stop_lon"] = pd.to_numeric(df["stop_lon"], errors="coerce")
    before = len(df)
    df = df.dropna(subset=["stop_lat", "stop_lon"])
    if before - len(df):
        print(f"[INFO] {before - len(df)} Zeilen ohne gültige Koordinaten verworfen.")

    # direction als "0"/"1"
    df["direction_"] = df["direction_"].astype(str).str.extract(r"(\d)").fillna("")

    # 3) Reihenfolge bestimmen: preferiert canonical_seq; falls nicht vorhanden -> aus stop_sequence aggregieren
    if "canonical_seq" in df.columns:
        df["canonical_seq"] = pd.to_numeric(df["canonical_seq"], errors="coerce")
    elif "stop_sequence" in df.columns:
        df["stop_sequence"] = pd.to_numeric(df["stop_sequence"], errors="coerce")
        agg = (
            df.dropna(subset=["stop_sequence"])
              .groupby(["route_id", "direction_", "Stop_ID"], as_index=False)["stop_sequence"]
              .median()
              .rename(columns={"stop_sequence": "canonical_seq"})
        )
        df = df.merge(agg, on=["route_id", "direction_", "Stop_ID"], how="left")
        df["canonical_seq"] = pd.to_numeric(df["canonical_seq"], errors="coerce")
    else:
        sys.stderr.write("[ERR] Weder 'canonical_seq' noch 'stop_sequence' in der Eingabe. Reihenfolge kann nicht bestimmt werden.\n")
        sys.exit(1)

    # 4) Deduplizieren: genau eine Zeile pro (route_id, Stop_ID, direction_) – mit stabiler Sortierung per canonical_seq
    df = (
        df.sort_values(["route_id", "direction_", "canonical_seq", "Stop_name", "Stop_ID"], kind="mergesort")
          .drop_duplicates(subset=["route_id", "Stop_ID", "direction_"], keep="first")
    )

    # 5) Umbenennen auf Zielschema + seq-Spalte setzen
    df = df.rename(columns={
        "Stop_ID": "station_id",     # GTFS stop_id (String)
        "Stop_name": "station_name",
        "stop_lat": "LAT",
        "stop_lon": "LONG",
        "route_id": "line",
        "direction_": "direction",
    })
    df["seq"] = pd.to_numeric(df["canonical_seq"], errors="coerce").round(3)

    # 6) **Legacy-kompatible numerische ID erzeugen** (global eindeutig, deterministisch)
    # Sortierung für stabile ID-Zuweisung
    df = df.sort_values(["line", "seq", "station_id"], kind="mergesort").reset_index(drop=True)
    df["ID"] = (df.index + 1).astype(int)  # 1..N

    # 7) Spaltenreihenfolge:
    #    ZUERST exakt die 6 Legacy-Spalten, danach unsere Zusatzspalten.
    legacy_cols = ["line", "station_name", "LAT", "LONG", "station_id", "ID"]
    extra_cols  = ["direction", "seq"]
    df = df[legacy_cols + extra_cols]

    # 8) Bereinigen & Export
    df["LAT"] = df["LAT"].astype(float)
    df["LONG"] = df["LONG"].astype(float)
    for c in ["line", "station_name", "station_id", "direction"]:
        df[c] = df[c].fillna("").astype(str)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.output, index=False, encoding="utf-8")

    print(f"[OK] Geschrieben: {args.output.resolve()}")
    print(f"[OK] Zeilen (unique (line, station, direction)): {len(df):,}")


if __name__ == "__main__":
    main()
