#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
NYC Bus-Stops + Routen (aktuelle GTFS) → CSV

Ausgangsdaten (pro Borough/Agentur als GTFS-ZIP):
- stops.txt:        stop_id, stop_name, stop_lat, stop_lon, ...
- trips.txt:        trip_id, route_id, direction_id, shape_id, ...
- stop_times.txt:   trip_id, stop_id, stop_sequence, ...

Optionale Geodaten (für GEOID/County):
- Shapefile/GeoJSON/ZIP mit County-Polygonen (z. B. TIGER/Line Counties für NY).
  Es müssen mindestens die Attribute "GEOID" und "NAME" (oder äquivalent) enthalten sein.
  Falls nicht vorhanden, bleiben GEOID/County leer.

Ergebnis:
- CSV mit Spalten:
  Stop_ID,Stop_name,stop_lat,stop_lon,GEOID,County,trip_id,route_id,direction_,shape_id
  (Eine Zeile = Stop-Occurrence in einem Trip)
"""
# Wir erstellen eine kombinierte CSV-Datei mit allen Bus-Stops und den zugehörigen Trips/Routen
# aus den aktuellen GTFS-Daten der MTA (Bus).
# dies ergibt ca. 7Mio. Zeilen (Stop-Occurrences in Trips).
# in einer weiteren Datei (bus_trips_to_bus_stops.py) wird dies runtergebrochen auf ca. 16.000 Stop-Locations 
#https://data.ny.gov/Transportation/MTA-General-Transit-Feed-Specification-GTFS-Static/fgm6-ccue/about_data
#https://catalog.data.gov/dataset/tiger-line-shapefile-2023-nation-u-s-county-and-equivalent-entities?utm_source=chatgpt.com
from pathlib import Path
import sys
from typing import List, Optional

import pandas as pd

# Geo optional
try:
    import geopandas as gpd
    from shapely.geometry import Point
    GEO_AVAILABLE = True
except Exception:
    GEO_AVAILABLE = False

from zipfile import ZipFile, BadZipFile


# =========================
# ===== KONFIGURATION =====
# =========================

# 1) Pfade zu den aktuellen MTA-GTFS-ZIPs (Bus) – Boroughs/Agenturen, die du brauchst:
GTFS_ZIPS: List[Path] = [
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_bx.zip"),   # Bronx
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_b.zip"),    # Brooklyn
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_m.zip"),    # Manhattan
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_q.zip"),    # Queens
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_si.zip"),   # Staten Island
    Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\gtfs_busco.zip")# MTA Bus Company
]

# 2) OPTIONAL: County-Polygon-Datei (Shapefile/GeoJSON/ZIP) für GEOID/County-Zuordnung
#    Beispiel: TIGER/Line Counties (USA), später auf NY (STATEFP==36) filtern.
COUNTY_POLYGONS: Optional[Path] = Path(
    r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\bus_stop_data_raw\ny_counties.geojson"
)

# 3) Namen der Attributspalten in der County-Datei
COUNTY_GEOID_FIELD = "GEOID"  # z. B. "GEOID" oder "GEOID10"
COUNTY_NAME_FIELD  = "NAME"   # z. B. "NAME"  oder "NAME10"

# 4) Ausgabedatei
OUTPUT_CSV = Path(r"C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\static_data_generation\bus\combined_datasets_bus_trips.csv")

# =========================
# ===== HILFSFUNKTION =====
# =========================

def read_gtfs_table(zip_path: Path, filename: str, usecols=None) -> pd.DataFrame:
    """
    Liest eine Datei aus einer GTFS-ZIP (plattformsicher, ohne fsspec/URIs).
    """
    if not zip_path.exists():
        raise FileNotFoundError(f"GTFS-ZIP nicht gefunden: {zip_path}")
    if not zip_path.is_file():
        raise FileNotFoundError(f"Pfad ist keine Datei (ist es evtl. ein Ordner?): {zip_path}")
    try:
        with ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            if filename not in names:
                preview = ", ".join(sorted(names)[:10])
                raise FileNotFoundError(f"'{filename}' nicht in ZIP {zip_path.name} gefunden. Enthalten: {preview} …")
            with zf.open(filename) as fh:
                return pd.read_csv(fh, dtype=str, usecols=usecols)
    except BadZipFile as e:
        raise RuntimeError(f"Defekte ZIP oder kein ZIP: {zip_path} ({e})")
    except Exception as e:
        raise RuntimeError(f"Fehler beim Lesen von {filename} aus {zip_path}: {e}")

def load_single_feed(zip_path: Path) -> pd.DataFrame:
    """
    Lädt einen GTFS-Busfeed (ZIP) und erzeugt die Zeilen (Stop im Trip),
    inkl. Stop-Name/Koordinaten und Trip/Route/Directions/Shape.

    Rückgabe-Spalten (dtype String):
      Stop_ID, Stop_name, stop_lat, stop_lon, trip_id, route_id, direction_, shape_id
    """
    # Pflichtdateien vorhanden?
    with ZipFile(zip_path, "r") as zf:
        missing = [f for f in ("stops.txt", "trips.txt", "stop_times.txt") if f not in zf.namelist()]
        if missing:
            raise FileNotFoundError(f"Im Feed {zip_path.name} fehlen: {missing}")

    # 1) Stops
    stops = read_gtfs_table(zip_path, "stops.txt",
                            usecols=["stop_id", "stop_name", "stop_lat", "stop_lon"])
    # 2) Trips
    trips = read_gtfs_table(zip_path, "trips.txt",
                            usecols=["trip_id", "route_id", "direction_id", "shape_id"])
    # 3) Stop Times
    stop_times = read_gtfs_table(zip_path, "stop_times.txt",
                                 usecols=["trip_id", "stop_id", "stop_sequence"])

    # Merge: stop_times × trips
    st_tr = stop_times.merge(trips, on="trip_id", how="inner")
    # Merge mit stops
    res = st_tr.merge(stops, on="stop_id", how="left")

    # Umbenennen & ordnen
    res = res.rename(columns={
        "stop_id": "Stop_ID",
        "stop_name": "Stop_name",
        "direction_id": "direction_"
    })[["Stop_ID", "Stop_name", "stop_lat", "stop_lon",
        "trip_id", "route_id", "direction_", "shape_id", "stop_sequence"]]

    # Strings trimmen
    for c in ["Stop_ID", "Stop_name", "trip_id", "route_id", "direction_", "shape_id"]:
        res[c] = res[c].astype(str).str.strip()

    # stop_sequence numerisch + pro Trip sortieren
    res["stop_sequence"] = pd.to_numeric(res["stop_sequence"], errors="coerce")
    res = res.dropna(subset=["stop_sequence"])
    res = res.sort_values(["trip_id", "stop_sequence"]).reset_index(drop=True)

    # Spaltenauswahl (inkl. stop_sequence!)
    res = res[[
        "Stop_ID", "Stop_name", "stop_lat", "stop_lon",
        "trip_id", "route_id", "direction_", "shape_id",
        "stop_sequence"
    ]]

    return res

def concat_feeds(zip_paths: List[Path]) -> pd.DataFrame:
    frames = []
    for z in zip_paths:
        if not z.exists():
            raise FileNotFoundError(f"GTFS-ZIP nicht gefunden: {z}")
        frames.append(load_single_feed(z))
    if not frames:
        return pd.DataFrame(columns=[
            "Stop_ID", "Stop_name", "stop_lat", "stop_lon",
            "trip_id", "route_id", "direction_", "shape_id",
            "stop_sequence"
        ])

    return pd.concat(frames, ignore_index=True)

def attach_county_geoid(df: pd.DataFrame,
                        county_file: Path,
                        geoid_col: str,
                        name_col: str) -> pd.DataFrame:
    """
    Ermittelt GEOID/County via räumlichem Join (Punkt∈Polygon).
    Akzeptiert GeoJSON, Shapefile-Ordner oder ZIP-Shapefile.
    """
    if not GEO_AVAILABLE:
        sys.stderr.write("[WARN] GeoPandas/Shapely nicht verfügbar – GEOID/County leer.\n")
        df["GEOID"] = ""
        df["County"] = ""
        return df

    if not county_file or not county_file.exists():
        sys.stderr.write("[WARN] County-Polygon-Datei nicht gefunden – GEOID/County leer.\n")
        df["GEOID"] = ""
        df["County"] = ""
        return df

    # Punkte bauen
    gdf_pts = gpd.GeoDataFrame(
        df.copy(),
        geometry=[Point(float(xy[1]), float(xy[0])) for xy in df[["stop_lat", "stop_lon"]].astype(float).values],
        crs="EPSG:4326"
    )

    # Polygone laden (ZIP robust via zip://)
    try:
        county_uri = county_file
        if county_file.suffix.lower() == ".zip":
            county_uri = f"zip:///{county_file.as_posix()}"  # führende /// für absolute Windows-Pfade
        gdf_poly = gpd.read_file(county_uri)
    except Exception as e:
        sys.stderr.write(f"[WARN] County-Datei konnte nicht gelesen werden ({e}) – GEOID/County leer.\n")
        df["GEOID"] = ""
        df["County"] = ""
        return df

    # Nur New York State (STATEFP == "36"), falls vorhanden
    if "STATEFP" in gdf_poly.columns:
        gdf_poly = gdf_poly[gdf_poly["STATEFP"] == "36"].copy()

    if geoid_col not in gdf_poly.columns or name_col not in gdf_poly.columns:
        sys.stderr.write("[WARN] County-Attribute nicht gefunden – GEOID/County leer.\n")
        df["GEOID"] = ""
        df["County"] = ""
        return df

    # CRS angleichen
    try:
        if gdf_poly.crs is None:
            gdf_poly.set_crs("EPSG:4326", inplace=True)
        elif gdf_poly.crs.to_string() != "EPSG:4326":
            gdf_poly = gdf_poly.to_crs("EPSG:4326")
    except Exception:
        pass

    # Räumlicher Join
    joined = gpd.sjoin(gdf_pts, gdf_poly[[geoid_col, name_col, "geometry"]],
                       how="left", predicate="within")
    out = pd.DataFrame(joined.drop(columns=["geometry"]))
    out["GEOID"] = out.get(geoid_col, "").fillna("").astype(str)
    out["County"] = out.get(name_col, "").fillna("").astype(str)
    out = out.drop(columns=[geoid_col, name_col, "index_right"], errors="ignore")

    return out

def finalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Koordinaten konsistent
    df["stop_lat"] = pd.to_numeric(df["stop_lat"], errors="coerce")
    df["stop_lon"] = pd.to_numeric(df["stop_lon"], errors="coerce")

    # stop_sequence sicher numerisch halten
    df["stop_sequence"] = pd.to_numeric(df["stop_sequence"], errors="coerce")

    # --- NEU: kanonische Reihenfolge je (route_id, direction_, Stop_ID)
    # Median über alle Trips -> robuste Linien-Reihenfolge ohne PCA
    agg = (
        df.groupby(["route_id", "direction_", "Stop_ID"], as_index=False)["stop_sequence"]
          .median()
          .rename(columns={"stop_sequence": "canonical_seq"})
    )

    # Merge zurück (broadcast auf alle Zeilen dieser (route,dir,stop)-Kombination)
    df = df.merge(
        agg,
        on=["route_id", "direction_", "Stop_ID"],
        how="left"
    )

    # Finale Spaltenreihenfolge (inkl. stop_sequence & canonical_seq)
    cols = [
        "Stop_ID", "Stop_name", "stop_lat", "stop_lon",
        "GEOID", "County",
        "trip_id", "route_id", "direction_", "shape_id",
        "stop_sequence", "canonical_seq"
    ]
    for c in cols:
        if c not in df.columns:
            df[c] = "" if c in ("GEOID", "County") else df.get(c, "")

    return df[cols]


# =========================
# ========= MAIN ==========
# =========================

def main():
    if not GTFS_ZIPS:
        sys.stderr.write(
            "Bitte trage oben Pfade zu mindestens einem GTFS-Bus-Feed (ZIP) ein.\n"
        )
        sys.exit(1)

    # 1) GTFS laden & mergen (Stop-Times × Trips × Stops)
    df = concat_feeds(GTFS_ZIPS)

    # 2) Optional: County/GEOID anreichern
    if COUNTY_POLYGONS is not None:
        df = attach_county_geoid(df, COUNTY_POLYGONS, COUNTY_GEOID_FIELD, COUNTY_NAME_FIELD)
    else:
        df["GEOID"] = ""
        df["County"] = ""

    # 3) Finalisieren & speichern
    df = finalize_columns(df)
    # Duplikate vermeiden (gleiche Stop-Occurrence pro Trip)
    df = df.drop_duplicates(subset=["Stop_ID", "trip_id", "stop_sequence"]).reset_index(drop=True)


    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8")
    print(f"Fertig. Geschrieben: {OUTPUT_CSV.resolve()}")
    print(f"Zeilen: {len(df):,}")

if __name__ == "__main__":
    main()
