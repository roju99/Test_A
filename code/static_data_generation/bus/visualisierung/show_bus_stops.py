#!/usr/bin/env python3
"""
show_stops_map_vscode.py
------------------------
Einfach auf ▶️ in VS Code drücken. Das Skript:
- findet 'bus_stops_gis.csv' RELATIV zum Skript (unabhängig vom VS Code Arbeitsverzeichnis),
- versucht zusätzlich Current Working Directory,
- sucht notfalls case-insensitive,
- und öffnet zuletzt einen Dateiauswahldialog.

Erfordert: pip install folium pandas
"""

import sys
import pandas as pd
import webbrowser
from pathlib import Path

# Optional: Dateidialog nur wenn nötig
def pick_file_dialog():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw()
        path = filedialog.askopenfilename(
            title="Wähle die CSV mit den Stops",
            filetypes=[("CSV", "*.csv"), ("Alle Dateien", "*.*")]
        )
        return Path(path) if path else None
    except Exception:
        return None

def find_csv(target_name: str) -> Path | None:
    target_lower = target_name.lower()
    script_dir = Path(__file__).resolve().parent
    cwd = Path.cwd()

    candidates = [
        script_dir / target_name,
        cwd / target_name,
    ]

    # Case-insensitive Suche im Skript-Ordner und im CWD
    for base in [script_dir, cwd]:
        try:
            for p in base.iterdir():
                if p.is_file() and p.name.lower() == target_lower:
                    candidates.append(p)
        except Exception:
            pass

    for c in candidates:
        if c and c.exists():
            return c.resolve()

    # Letzter Versuch: Dateidialog
    return pick_file_dialog()

def main():
    TARGET = "bus_stops_continuous.csv"
    csv_path = find_csv(TARGET)
    if not csv_path:
        print(f"Fehler: '{TARGET}' nicht gefunden. Lege die Datei neben dieses Skript ODER wähle sie im Dialog aus.", file=sys.stderr)
        sys.exit(2)

    print(f"Verwende CSV: {csv_path}")

    try:
        import folium
        from folium.plugins import FastMarkerCluster
    except Exception:
        print("Das Paket 'folium' fehlt. Installiere es mit:\n    pip install folium", file=sys.stderr)
        sys.exit(3)

    # CSV laden
    df = pd.read_csv(csv_path)

    # Spalten erkennen
    lat_col = None; lon_col = None
    for c in df.columns:
        cl = c.lower()
        if lat_col is None and ("lat" in cl):
            lat_col = c
        if lon_col is None and ("lon" in cl or "long" in cl):
            lon_col = c

    if not lat_col or not lon_col:
        print("Konnte Latitude/Longitude-Spalten nicht erkennen. Verfügbare Spalten:", list(df.columns), file=sys.stderr)
        sys.exit(4)

    # Filter & Center
    df = df[df[lat_col].between(-90, 90) & df[lon_col].between(-180, 180)].copy()
    if df.empty:
        print("Keine gültigen Koordinaten gefunden.", file=sys.stderr)
        sys.exit(5)

    center = [df[lat_col].mean(), df[lon_col].mean()]

    # Karte bauen
    m = folium.Map(location=center, zoom_start=11, control_scale=True)

    # Cluster für Marker mit Tooltip (ID aus Spalte "ID")
    from folium.plugins import MarkerCluster
    marker_cluster = MarkerCluster()
    for _, row in df.iterrows():
        lat = row[lat_col]
        lon = row[lon_col]
        stop_id = row["ID"] if "ID" in row else ""
        folium.Marker(
            location=[lat, lon],
            tooltip=f"ID: {stop_id}",
            popup=f"{row.get('station_name', '')}<br>ID: {stop_id}"
        ).add_to(marker_cluster)
    m.add_child(marker_cluster)

    # Optional: Heatmap für Übersicht
    try:
        from folium.plugins import HeatMap
        m.add_child(HeatMap(df[[lat_col, lon_col]].values.tolist(), radius=10, blur=15))
    except Exception:
        pass

    out_html = Path(__file__).with_name("stops_map.html")
    m.save(out_html)
    print(f"Karte gespeichert: {out_html} (Points: {len(df)})")

    try:
        webbrowser.open_new_tab(out_html.resolve().as_uri())
    except Exception:
        pass

if __name__ == "__main__":
    main()
