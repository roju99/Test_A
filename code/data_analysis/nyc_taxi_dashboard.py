# nyc_taxi_dashboard.py

######################
#Wir starten die datei mit: 
#uv run streamlit run "C:\Users\robert.janus\Documents\GitHub\AMOD\qlearning\code\data_analysis\nyc_taxi_dashboard.py"

####################
import os
import io
from dateutil import parser as dateparser
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import pydeck as pdk
from shapely import wkt as shapely_wkt
from shapely.geometry import mapping as shapely_mapping

# =============================
# Constants & Defaults
# =============================
DEFAULT_BASE = r"C:\Users\janur99\Documents\github\autonomous_on_demand_systems\code\data"
DEFAULT_ZONES = r"C:\Users\janur99\Documents\github\autonomous_on_demand_systems\code\data\taxi_zones.csv"

# Schema-Kandidaten
PICKUP_CANDIDATES = [
    "tpep_pickup_datetime", "lpep_pickup_datetime", "pickup_datetime",
    "Pickup_datetime", "pickup_time", "pickup_dt", "pickup_at",
]
DROPOFF_CANDIDATES = [
    "tpep_dropoff_datetime", "lpep_dropoff_datetime", "dropoff_datetime",
    "Dropoff_datetime", "dropoff_time", "dropoff_dt", "dropoff_at",
]
DISTANCE_CANDIDATES = ["trip_distance", "Trip_distance", "distance", "dist_km", "dist_mi"]
FARE_CANDIDATES = ["fare_amount", "Fare_amount", "total_amount", "Total_amount"]
PASSENGER_CANDIDATES = ["passenger_count", "Passenger_count", "passengers"]
VENDOR_CANDIDATES = ["vendorid", "VendorID", "vendor_id"]
PULOCID_CANDIDATES = ["PULocationID", "pu_location_id", "pulocationid", "pu_locationid"]
DOLOCID_CANDIDATES = ["DOLocationID", "do_location_id", "dolocationid", "do_locationid"]
PULAT_CANDS = ["pickup_latitude", "Pickup_latitude", "pickup_lat", "pickup_y"]
PULONG_CANDS = ["pickup_longitude", "Pickup_longitude", "pickup_long", "pickup_x"]
DOLAT_CANDS = ["dropoff_latitude", "Dropoff_latitude", "dropoff_lat", "dropoff_y"]
DOLONG_CANDS = ["dropoff_longitude", "Dropoff_longitude", "dropoff_long", "dropoff_x"]

# =============================
# Cacheable Loaders
# =============================
@st.cache_data(show_spinner=False)
def load_from_directory(base_dir: str, year: str, month: str, days: list[str]) -> pd.DataFrame:
    frames = []
    for day in days:
        fname = f"orders_{year}-{month}-{day}.csv"
        fpath = os.path.join(base_dir, fname)
        if os.path.exists(fpath):
            df = pd.read_csv(fpath)
            df["__source_file"] = fname
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


@st.cache_data(show_spinner=False)
def load_from_uploads(uploaded_files: list[io.BytesIO]) -> pd.DataFrame:
    frames = []
    for f in uploaded_files or []:
        try:
            df = pd.read_csv(f)
            df["__source_file"] = getattr(f, "name", "uploaded.csv")
            frames.append(df)
        except Exception:
            pass
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


@st.cache_data(show_spinner=False)
def load_taxi_zones(csv_path: str):
    """Read taxi_zones.csv (WKT) → (geojson_dict, centroids_by_locid)."""
    if not csv_path or not os.path.exists(csv_path):
        return None, None
    try:
        dfz = pd.read_csv(csv_path)
    except Exception:
        return None, None

    features = []
    centroids = {}
    for _, row in dfz.iterrows():
        loc_id = row.get("LocationID")
        zone = row.get("zone")
        borough = row.get("borough")
        wkt = row.get("the_geom")
        if pd.isna(loc_id) or pd.isna(wkt):
            continue
        try:
            geom = shapely_wkt.loads(wkt)
        except Exception:
            continue
        # centroid per zone
        try:
            c = geom.centroid
            centroids[int(loc_id)] = (float(c.x), float(c.y))
        except Exception:
            pass
        # geojson feature
        try:
            features.append({
                "type": "Feature",
                "properties": {"LocationID": int(loc_id), "zone": zone, "borough": borough},
                "geometry": shapely_mapping(geom),
            })
        except Exception:
            continue
    gj = {"type": "FeatureCollection", "features": features}
    return gj, centroids

@st.cache_data(show_spinner=False)
def aggregate_flows(df: pd.DataFrame, puloc: str, doloc: str) -> pd.DataFrame:
    """Aggregiert df -> OD-Flüsse (src, dst, trips)."""
    if puloc not in df.columns or doloc not in df.columns:
        return pd.DataFrame(columns=["src", "dst", "trips"])
    od = df[[puloc, doloc]].copy()
    od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
    od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
    od = od.dropna().astype(int)
    if od.empty:
        return pd.DataFrame(columns=["src", "dst", "trips"])
    flows = od.value_counts().reset_index(name="trips")
    flows.columns = ["src", "dst", "trips"]
    return flows


# =============================
# Column Detection & Enrichment
# =============================

def _first_existing(df: pd.DataFrame, names):
    for n in names:
        if n in df.columns:
            return n
    return None


def harmonize_columns(df: pd.DataFrame) -> dict:
    return {
        "pickup_col": _first_existing(df, PICKUP_CANDIDATES),
        "dropoff_col": _first_existing(df, DROPOFF_CANDIDATES),
        "distance_col": _first_existing(df, DISTANCE_CANDIDATES),
        "fare_col": _first_existing(df, FARE_CANDIDATES),
        "passenger_col": _first_existing(df, PASSENGER_CANDIDATES),
        "vendor_col": _first_existing(df, VENDOR_CANDIDATES),
        "pulocid_col": _first_existing(df, PULOCID_CANDIDATES),
        "dolocid_col": _first_existing(df, DOLOCID_CANDIDATES),
        "pu_lat": _first_existing(df, PULAT_CANDS),
        "pu_lon": _first_existing(df, PULONG_CANDS),
        "do_lat": _first_existing(df, DOLAT_CANDS),
        "do_lon": _first_existing(df, DOLONG_CANDS),
    }


def coerce_datetime(series: pd.Series):
    if series is None:
        return None
    try:
        return pd.to_datetime(series, errors="coerce")
    except Exception:
        return pd.to_datetime(series.apply(lambda x: dateparser.parse(str(x)) if pd.notnull(x) else None), errors="coerce")


@st.cache_data(show_spinner=False)
def enrich_and_detect(df: pd.DataFrame):
    if df.empty:
        return df, {}
    cols = harmonize_columns(df)
    if cols["pickup_col"] in df:
        df["__pickup_dt"] = coerce_datetime(df[cols["pickup_col"]])
    if cols["dropoff_col"] in df:
        df["__dropoff_dt"] = coerce_datetime(df[cols["dropoff_col"]])
    if "__pickup_dt" in df and "__dropoff_dt" in df:
        df["__duration_min"] = (df["__dropoff_dt"] - df["__pickup_dt"]).dt.total_seconds() / 60.0
    if "__pickup_dt" in df:
        df["__date"] = df["__pickup_dt"].dt.date
        df["__hour"] = df["__pickup_dt"].dt.hour
        df["__weekday"] = df["__pickup_dt"].dt.day_name()
    return df, cols


@st.cache_data(show_spinner=False)
def kpis(df: pd.DataFrame, cols: dict):
    out = {}
    if df.empty:
        return out
    out["rows"] = len(df)
    if "__pickup_dt" in df:
        out["date_range"] = (pd.to_datetime(df["__pickup_dt"].min()), pd.to_datetime(df["__pickup_dt"].max()))
    if cols.get("distance_col") in df:
        out["avg_distance"] = pd.to_numeric(df[cols["distance_col"]], errors="coerce").replace({0: np.nan}).mean()
    if cols.get("fare_col") in df:
        out["avg_fare"] = pd.to_numeric(df[cols["fare_col"]], errors="coerce").mean()
    if "__duration_min" in df:
        out["avg_duration_min"] = df["__duration_min"].mean()
    if cols.get("passenger_col") in df:
        out["avg_passengers"] = pd.to_numeric(df[cols["passenger_col"]], errors="coerce").mean()
    if cols.get("vendor_col") in df:
        out["vendor_counts"] = df[cols["vendor_col"]].astype(str).value_counts().to_dict()
    return out

# =============================
# Global UI: Taxi Zones Controls
# =============================
# ---------- Borough/Airport Mapping & Aggregation ----------

def _zone_is_airport(name: str) -> tuple[bool, str]:
    if not name:
        return False, ""
    n = name.lower()
    if "jfk" in n:         return True, "JFK Airport"
    if "laguardia" in n or "lga" in n:  return True, "LaGuardia Airport"
    if "newark" in n or "ewr" in n:     return True, "Newark Airport"
    if "airport" in n:    return True, "Airport"
    return False, ""

def _locid_to_region(locid: int, locid_to_zone: dict, locid_to_bor: dict) -> str:
    name = locid_to_zone.get(locid, "")
    is_ap, ap = _zone_is_airport(name)
    if is_ap:
        return ap
    bor = locid_to_bor.get(locid, "Unknown")
    # Normalize TLC Schreibweisen
    if bor.upper() == "EWR":
        return "Newark Airport" if "newark" in name.lower() or "ewr" in name.lower() else "Unknown"
    return bor

@st.cache_data(show_spinner=False)
def aggregate_flows_by_region(df: pd.DataFrame, puloc: str, doloc: str,
                              locid_to_zone: dict, locid_to_bor: dict) -> pd.DataFrame:
    """(src_region, dst_region, trips) – Boroughs + Airports."""
    if puloc not in df.columns or doloc not in df.columns:
        return pd.DataFrame(columns=["src_region","dst_region","trips"])
    od = df[[puloc, doloc]].copy()
    od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
    od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
    od = od.dropna().astype(int)
    if od.empty:
        return pd.DataFrame(columns=["src_region","dst_region","trips"])

    od["src_region"] = od[puloc].map(lambda x: _locid_to_region(int(x), locid_to_zone, locid_to_bor))
    od["dst_region"] = od[doloc].map(lambda x: _locid_to_region(int(x), locid_to_zone, locid_to_bor))
    # optional: Unknown/None raus
    od = od[od["src_region"].notna() & od["dst_region"].notna()]
    flows = (od.groupby(["src_region","dst_region"]).size()
               .reset_index(name="trips")
               .sort_values("trips", ascending=False))
    return flows

@st.cache_data(show_spinner=False)
def compute_region_centroids(geojson: dict, cents: dict[int, tuple[float,float]]) -> dict[str, tuple[float,float]]:
    """Mittel der Zonen-Centroids je Borough; Airports direkt aus ihren Zonen."""
    if not geojson or not cents:
        return {}
    from collections import defaultdict
    by_bor = defaultdict(list)
    airports = {}  # name -> (lon,lat)

    for feat in geojson.get("features", []):
        props = feat.get("properties", {}) or {}
        lid = props.get("LocationID")
        bor = props.get("borough", "Unknown")
        zname = (props.get("zone") or "")
        try:
            lid = int(lid)
        except Exception:
            continue
        if lid not in cents:
            continue
        lon, lat = cents[lid]
        # Airports
        is_ap, ap_name = _zone_is_airport(zname)
        if is_ap:
            airports.setdefault(ap_name, (lon, lat))
        else:
            by_bor[bor].append((lon, lat))

    region_cents = {}
    for bor, pts in by_bor.items():
        if not pts:
            continue
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        region_cents[bor] = (float(np.mean(xs)), float(np.mean(ys)))

    region_cents.update(airports)  # JFK, LaGuardia, Newark
    return region_cents



def render_zones_controls():
    st.subheader("Taxi-Zonen (gemeinsam für A & B)")
    zones_path = st.text_input(
        "Pfad zur taxi_zones.csv (mit WKT-Geometrien)",
        value=st.session_state.get("zones_path") or DEFAULT_ZONES,
        key="global_zones_path",
    )
    if st.button("Zonen laden", key="global_zones_load"):
        gj, cents = load_taxi_zones(zones_path)
        st.session_state["zones_path"] = zones_path
        st.session_state["zones_gj"] = gj
        st.session_state["zones_centroids"] = cents
    if st.session_state.get("zones_gj") is None:
        st.info("Kein Taxi-Zonen-File geladen – Karten sind deaktiviert, bis ein Pfad geladen wurde.")

def render_time_filter():
    """Globaler Zeit-Schieberegler (0–24h), 2 Griffe. Wirkt auf alle Grafiken."""
    hmin, hmax = st.slider(
        "Uhrzeitfilter (Pickup-Stunde)",
        min_value=0, max_value=24, value=(0, 24), step=1, key="global_hour_range"
    )
    st.session_state["hour_range"] = (hmin, hmax)

def apply_time_filter(df: pd.DataFrame) -> pd.DataFrame:
    """Filtert nach __hour anhand des globalen Sliders, falls vorhanden."""
    if df is None or df.empty or "__hour" not in df:
        return df
    hr = st.session_state.get("hour_range", (0, 24))
    hmin, hmax = int(hr[0]), int(hr[1])
    return df[(df["__hour"] >= hmin) & (df["__hour"] < hmax)]

# =============================
# Charts / Schema / Map / Overlay
# =============================
# --- Zone-Lookups aus den geladenen Taxi-Zonen (gj) ---

def render_flow_chord_controls(panel_key: str) -> int:
    """Einmaliger Slider je Panel: Sampling in Promille (‰)."""
    st.markdown("**Sampling für Flüsse & Chord (Zonen)**")
    key = f"{panel_key}_sample_permille"
    prm = st.slider(
        "Stichprobe (‰)",
        min_value=1, max_value=100,  # 0,1% .. 10%
        value=5,                    # Default 10‰ = 1%
        step=1,
        key=key,
        help="1‰ = 0,1% der Zeilen, 100‰ = 10%."
    )
    return int(prm)

def _flow_chord_sample(df: pd.DataFrame, panel_key: str) -> pd.DataFrame:
    """
    Zieht eine Stichprobe per Promille-Regler (1–100 ‰).
    KEINE Widgets hier drin! Liest nur den Wert aus session_state.
    """
    if df is None or df.empty:
        return df

    promille = int(st.session_state.get(f"{panel_key}_sample_promille", 10))  # Default 10 ‰
    promille = max(1, min(100, promille))

    if promille >= 100 or len(df) < 100:
        return df

    n = max(1, int(round(len(df) * (promille / 1000.0))))
    # fester Seed für deterministische Stichprobe ohne extra Widget:
    return df.sample(n=n, replace=False, random_state=42)



def get_zone_lookups():
    gj = st.session_state.get("zones_gj")
    if not gj:
        return {}, {}
    locid_to_borough, locid_to_zone = {}, {}
    for feat in gj.get("features", []):
        props = feat.get("properties", {}) or {}
        try:
            locid = int(props.get("LocationID"))
        except Exception:
            continue
        locid_to_borough[locid] = props.get("borough", "Unknown")
        locid_to_zone[locid] = props.get("zone", f"Zone {locid}")
    return locid_to_borough, locid_to_zone


def render_network_graph(df: pd.DataFrame, cols: dict, panel_key: str):
    """
    Netzwerk-Ansicht (nicht geographisch):
      - Knoten = Zonen, Größe ∝ in+out Trips, Farbe = Borough
      - Kanten = Transaktionen (A->B), 1 Kante je Paar, Breite 1–6 px ∝ sqrt(trips), Dunkelheit ∝ trips
      - Edge-Bundling: Pfade werden über Borough-Hubs „gezogen“ (flach gekrümmt)
      - Start/End je Zone leicht versetzt (±x), um Überdeckung zu mindern
      - Hover-Fokus: beim Hover über Knoten werden nur angrenzende Kanten deutlich, andere stark transparent
    """
    import math
    try:
        import networkx as nx
    except Exception:
        st.warning("Für die Netzwerk-Ansicht wird 'networkx' benötigt. Installiere mit: pip install networkx")
        return
    # optional hover events
    try:
        from streamlit_plotly_events import plotly_events
        HAS_EVENTS = True
    except Exception:
        HAS_EVENTS = False

    puloc = cols.get("pulocid_col")
    doloc = cols.get("dolocid_col")
    if puloc not in df.columns or doloc not in df.columns:
        st.info("Netzwerk braucht PULocationID & DOLocationID.")
        return

    locid_to_borough, locid_to_zone = get_zone_lookups()
    if not locid_to_borough:
        st.info("Borough/Zone-Lookups fehlen (Zonen-Datei nicht geladen).")
        return

    # --- OD-Aggregation: genau 1 Kante pro (src, dst) ---
    od = df[[puloc, doloc]].copy()
    od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
    od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
    od = od.dropna().astype(int)
    if od.empty:
        st.info("Keine OD-Daten verfügbar.")
        return

    flows = od.value_counts().reset_index(name="trips")
    flows.columns = ["src", "dst", "trips"]  # ALLES zeigen (keine Top-N)

    # --- Graph aufbauen ---
    G = nx.DiGraph()
    for _, row in flows.iterrows():
        s, t, w = int(row["src"]), int(row["dst"]), int(row["trips"])
        if s not in locid_to_borough or t not in locid_to_borough:
            continue
        G.add_node(s, borough=locid_to_borough.get(s, "Unknown"), label=locid_to_zone.get(s, f"Zone {s}"))
        G.add_node(t, borough=locid_to_borough.get(t, "Unknown"), label=locid_to_zone.get(t, f"Zone {t}"))
        G.add_edge(s, t, weight=w)

    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        st.info("Keine gültigen Zonen-Knoten/Kanten nach Lookup.")
        return

    # --- Layout (kräftig, reproduzierbar) ---
    # Seed fixieren für stabile Positionen zwischen Runs
    pos = nx.spring_layout(G, k=0.25, iterations=200, seed=42, weight="weight")

    # --- Borough-Hubs (für Bundling) ---
    borough_positions = {}
    from collections import defaultdict
    buckets = defaultdict(list)
    for n, p in pos.items():
        buckets[G.nodes[n].get("borough", "Unknown")].append(p)
    for b, pts in buckets.items():
        if not pts: continue
        xs = [x for x, y in pts]; ys = [y for x, y in pts]
        borough_positions[b] = (float(np.mean(xs)), float(np.mean(ys)))

    # --- Knoten-Größen/Farben ---
    # Größe nach Summe in+out (sqrt-Skalierung)
    degree_weight = {}
    for n in G.nodes:
        out_w = sum(G[n][v]["weight"] for v in G.successors(n))
        in_w  = sum(G[u][n]["weight"] for u in G.predecessors(n))
        degree_weight[n] = out_w + in_w
    deg_vals = np.array(list(degree_weight.values()), dtype=float)
    if deg_vals.size == 0:
        deg_vals = np.array([1.0])
    # Markergröße: 10..40, Linienstärke (Kontur) 1..6 px (wie gewünscht)
    dmin, d95 = max(deg_vals.min(), 1.0), np.percentile(deg_vals, 95)
    def size_scale(v):
        s = (math.sqrt(v) - math.sqrt(dmin)) / (math.sqrt(d95) - math.sqrt(dmin) + 1e-9)
        return float(np.clip(10 + s * (40 - 10), 10, 40))
    def lw_scale(v):
        s = (math.sqrt(v) - math.sqrt(dmin)) / (math.sqrt(d95) - math.sqrt(dmin) + 1e-9)
        return float(np.clip(1 + s * (6 - 1), 1, 6))

    # Borough-Farben (diskret)
    boroughs = sorted({G.nodes[n].get("borough","Unknown") for n in G.nodes})
    palette = {
        b: c for b, c in zip(
            boroughs,
            [[31,119,180],[255,127,14],[44,160,44],[214,39,40],[148,103,189],[140,86,75]]  # 6 Farben
        )
    }
    def rgb_str(rgb): return f"rgb({rgb[0]},{rgb[1]},{rgb[2]})"

    # --- Edges vorbereiten (gebündelte, flache Kurven) ---
    # Breite 1..6 px, Dunkelheit (Alpha) steigt mit Gewicht, zusätzlich grün->rot Verlauf
    e_weights = np.array([G[u][v]["weight"] for u, v in G.edges()], dtype=float)
    e_min, e95 = max(e_weights.min(), 1.0), np.percentile(e_weights, 95)
    def w_scale(w):
        s = (math.sqrt(w) - math.sqrt(e_min)) / (math.sqrt(e95) - math.sqrt(e_min) + 1e-9)
        return float(np.clip(1 + s * (6 - 1), 1, 6))
    def alpha_scale(w):
        s = (w - e_min) / (e95 - e_min + 1e-9)
        return int(np.clip(80 + s * (255 - 80), 80, 255))  # 80..255

    # Bundling-Parameter
    curvature = 0.05   # wie besprochen
    bundle_pull = 0.6  # Zug zum Borough-Hub-Mittel

    # Start/End-Offset (Layout-Koordinate, relativ zur Graph-Spannweite)
    xs = [p[0] for p in pos.values()]; ys = [p[1] for p in pos.values()]
    span = max(max(xs)-min(xs), max(ys)-min(ys), 1e-6)
    x_offset = 0.02 * span  # ~2% der Spannweite

    # Baue Edge-Traces (jeder Edge eine eigene Spur – damit individuelle Farbe/Transparenz geht)
    import plotly.graph_objects as go
    edge_traces = []
    for (u, v, data) in G.edges(data=True):
        w = float(data["weight"])
        (x1, y1) = pos[u]; (x2, y2) = pos[v]
        # Out/In-Anker
        start = (x1 + x_offset, y1)   # out
        end   = (x2 - x_offset, y2)   # in
        # Mittelpunkte & Normal
        mx, my = (start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0
        vx, vy = (end[0] - start[0], end[1] - start[1])
        seg_len = math.hypot(vx, vy) or 1e-9
        nx, ny = (-vy/seg_len, vx/seg_len)
        # Borough-Hubs
        b_u = G.nodes[u].get("borough","Unknown")
        b_v = G.nodes[v].get("borough","Unknown")
        hub_u = borough_positions.get(b_u, (mx, my))
        hub_v = borough_positions.get(b_v, (mx, my))
        hub_mid = ((hub_u[0]+hub_v[0])/2.0, (hub_u[1]+hub_v[1])/2.0)
        # Kontrolle: flach + bundling
        cx = mx + nx * seg_len * curvature + bundle_pull * (hub_mid[0] - mx)
        cy = my + ny * seg_len * curvature + bundle_pull * (hub_mid[1] - my)

        # Pfadpunkte (Spline)
        xs_line = [start[0], cx, end[0]]
        ys_line = [start[1], cy, end[1]]

        # Farben: grün -> rot (Alpha ~ Gewicht)
        a = alpha_scale(w)
        green = f"rgba(0,170,80,{a/255:.3f})"
        red   = f"rgba(200,0,50,{a/255:.3f})"
        width = w_scale(w)

        # Zwei Halben (grün/rot), damit Verlauf klar ist
        edge_traces.append(
            go.Scatter(
                x=[xs_line[0], xs_line[1]], y=[ys_line[0], ys_line[1]],
                mode="lines",
                line=dict(color=green, width=width, shape="spline"),
                hoverinfo="text",
                text=f"{locid_to_zone.get(u,u)} → {locid_to_zone.get(v,v)}: {int(w)}",
                opacity=1.0,
                name="",
                showlegend=False,
            )
        )
        edge_traces.append(
            go.Scatter(
                x=[xs_line[1], xs_line[2]], y=[ys_line[1], ys_line[2]],
                mode="lines",
                line=dict(color=red, width=width, shape="spline"),
                hoverinfo="skip",
                opacity=1.0,
                name="",
                showlegend=False,
            )
        )

    # Node-Trace
    node_x, node_y, node_text, node_color, node_size, node_lw = [], [], [], [], [], []
    for n in G.nodes():
        x, y = pos[n]
        node_x.append(x); node_y.append(y)
        node_text.append(f"{locid_to_zone.get(n,n)} ({n})<br>Borough: {locid_to_borough.get(n,'?')}<br>Trips: {degree_weight[n]}")
        rgb = palette.get(G.nodes[n].get("borough","Unknown"), [100,100,100])
        node_color.append(rgb_str(rgb))
        node_size.append(size_scale(degree_weight[n]))
        node_lw.append(lw_scale(degree_weight[n]))

    import plotly.graph_objects as go
    node_trace = go.Scatter(
        x=node_x, y=node_y,
        mode="markers",
        marker=dict(
            size=node_size,
            color=node_color,
            line=dict(width=node_lw, color="rgba(0,0,0,0.6)")
        ),
        text=node_text,
        hoverinfo="text",
        hoverlabel=dict(bgcolor="white"),
        name="Zonen",
    )

    # Basis-Figur
    fig = go.Figure(data=edge_traces + [node_trace])
    fig.update_layout(
        height=700,
        margin=dict(l=10,r=10,t=20,b=10),
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        plot_bgcolor="white",
        hovermode="closest"
    )

    # --- Hover-Fokus (wenn Paket verfügbar) ---
    highlight_idx = None
    if HAS_EVENTS:
        events = plotly_events(fig, hover_event=True, click_event=False, select_event=False, override_height=700, override_width="100%")
        if events:
            # Finde nächsten Node zur Hover-Position (wir bekommen idx nur für Marker)
            if events[0].get("curveNumber") == len(edge_traces):  # node_trace ist letztes
                highlight_idx = events[0].get("pointIndex")

    # Wenn ein Node gehighlightet werden soll: Opazitäten neu setzen
    if highlight_idx is not None:
        # Mapping Index -> Node-ID
        nodes_list = list(G.nodes())
        if 0 <= highlight_idx < len(nodes_list):
            focus = nodes_list[highlight_idx]
            nbrs_out = set(G.successors(focus))
            nbrs_in  = set(G.predecessors(focus))
            connected_pairs = {(focus, v) for v in nbrs_out} | {(u, focus) for u in nbrs_in}

            # Edges sind paarweise (grün/rot) abgelegt; reduziere Opazität aller, die nicht zum Fokus gehören
            new_data = []
            e_iter = iter(fig.data[:-1])  # alle edge traces ohne node_trace
            for (u, v, _) in G.edges(data=True):
                tr1 = next(e_iter); tr2 = next(e_iter)
                if (u, v) in connected_pairs:
                    # Fokus-Kanten stärker und oben
                    tr1.opacity = 1.0; tr2.opacity = 1.0
                    tr1.line.width = max(tr1.line.width, 4); tr2.line.width = max(tr2.line.width, 4)
                    new_data.extend([tr1, tr2])
                else:
                    tr1.opacity = 0.06; tr2.opacity = 0.06
                    new_data.insert(0, tr1); new_data.insert(0, tr2)  # schiebe nach hinten
            # Node-Trace anpassen (Fokus dunkler Rand)
            nt = fig.data[-1]
            # Kein fein-granulares Styling pro Punkt hier; belassen
            fig = go.Figure(data=new_data + [nt])
            fig.update_layout(
                height=700,
                margin=dict(l=10,r=10,t=20,b=10),
                xaxis=dict(visible=False), yaxis=dict(visible=False),
                plot_bgcolor="white",
                hovermode="closest"
            )
            st.plotly_chart(fig, use_container_width=True)
            return

    # Standard-Render (ohne Hover-Fokus oder wenn Paket fehlt)
    st.plotly_chart(fig, use_container_width=True)


def render_charts(df: pd.DataFrame, cols: dict):
    # Fahrten pro Stunde
    if "__hour" in df:
        hourly = df.groupby("__hour").size().reset_index(name="trips")
        fig = px.bar(hourly, x="__hour", y="trips", title="Fahrten pro Stunde")
        st.plotly_chart(fig, use_container_width=True)

    # Fahrten pro Wochentag (nur bei >1 Tag)
    if "__weekday" in df and "__date" in df and df["__date"].nunique() > 1:
        wday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        wday = df.groupby("__weekday").size().reindex(wday_order).reset_index(name="trips").dropna()
        fig = px.bar(wday, x="__weekday", y="trips", title="Fahrten pro Wochentag (nur bei >1 Tag)")
        st.plotly_chart(fig, use_container_width=True)

    # Distanz-Verteilung (falls vorhanden)
    if cols.get("distance_col") in df:
        fig = px.histogram(df, x=cols["distance_col"], nbins=50, title="Verteilung Trip-Distanz")
        st.plotly_chart(fig, use_container_width=True)

    # Dauer-Verteilung: 5-Minuten-Bins 0–200 + 200+  + Kennzahlen & Cross-Zone-Anteil (Text)
    if "__duration_min" in df:
        dur = df["__duration_min"].dropna()
        dur_0_200 = dur[(dur >= 0) & (dur <= 200)]
        edges = np.arange(0, 205, 5)  # 0,5,10,...,200
        labels = [f"{edges[i]}–{edges[i+1]}" for i in range(len(edges)-1)]
        binned = pd.cut(dur_0_200, bins=edges, right=True, include_lowest=True, labels=labels)
        counts = binned.value_counts(sort=False).reset_index()
        counts.columns = ["bucket", "trips"]
        over200 = int((dur > 200).sum())
        counts = pd.concat([counts, pd.DataFrame({"bucket": ["200+"], "trips": [over200]})], ignore_index=True)
        fig = px.bar(counts, x="bucket", y="trips", title="Verteilung Dauer (Minuten)")
        st.plotly_chart(fig, use_container_width=True)

        # --- Kennzahlen unter dem Plot ---
        mean_v = float(dur.mean()) if len(dur) else np.nan
        median_v = float(dur.median()) if len(dur) else np.nan
        q25 = float(dur.quantile(0.25)) if len(dur) else np.nan
        q75 = float(dur.quantile(0.75)) if len(dur) else np.nan
        st.markdown(
            f"**Kennzahlen (Minuten):**  "
            f"Durchschnitt: **{mean_v:.2f}** · Median: **{median_v:.2f}** · "
            f"Q25: **{q25:.2f}** · Q75: **{q75:.2f}**"
        )

        # --- Anteil: Fahrten von einer Zone zu einer anderen (in %) ---
        puloc = cols.get("pulocid_col"); doloc = cols.get("dolocid_col")
        if puloc in df.columns and doloc in df.columns:
            od = df[[puloc, doloc]].copy()
            od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
            od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
            od = od.dropna()
            total_od = len(od)
            if total_od > 0:
                cross_zone = int((od[puloc] != od[doloc]).sum())
                pct = 100.0 * cross_zone / total_od
                st.markdown(
                    f"**Zone → andere Zone:** {pct:.1f}% "
                    f"(*{cross_zone:,} von {total_od:,} Fahrten*)"
                )

        st.markdown("---")
        # neue Manhattan-Buckets
        render_flow_buckets(df, cols)


def render_flow_buckets(df: pd.DataFrame, cols: dict):
    """
    Neue Fahrten-Buckets:
      • in Manhattan rein (Nicht-Manhattan → Manhattan)
      • aus Manhattan raus (Manhattan → Nicht-Manhattan)
      • Manhattan → Manhattan
      • außerhalb → außerhalb (beides ≠ Manhattan)
    """
    locid_to_borough, _locid_to_zone = get_zone_lookups()
    puloc = cols.get("pulocid_col"); doloc = cols.get("dolocid_col")
    if puloc not in df.columns or doloc not in df.columns or not locid_to_borough:
        st.info("Für diese Auswertung werden PULocationID/DOLocationID und Zonen-Lookups benötigt.")
        return

    od = df[[puloc, doloc]].copy()
    od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
    od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
    od = od.dropna().astype(int)
    if od.empty:
        st.info("Keine OD-Daten verfügbar.")
        return

    bor_o = od[puloc].map(lambda lid: locid_to_borough.get(int(lid), "Unknown"))
    bor_d = od[doloc].map(lambda lid: locid_to_borough.get(int(lid), "Unknown"))

    in_manhattan     = ((bor_o != "Manhattan") & (bor_d == "Manhattan")).sum()
    out_manhattan    = ((bor_o == "Manhattan") & (bor_d != "Manhattan")).sum()
    manh_to_manh     = ((bor_o == "Manhattan") & (bor_d == "Manhattan")).sum()
    outside_outside  = ((bor_o != "Manhattan") & (bor_d != "Manhattan")).sum()

    df_b = pd.DataFrame({
        "Kategorie": [
            "In Manhattan rein",
            "Aus Manhattan raus",
            "Manhattan → Manhattan",
            "Außerhalb → Außerhalb",
        ],
        "Fahrten": [in_manhattan, out_manhattan, manh_to_manh, outside_outside],
    })

    fig = px.bar(
        df_b, x="Kategorie", y="Fahrten",
        title="Fahrten-Buckets (Manhattan-Fokus)",
        category_orders={"Kategorie": [
            "In Manhattan rein", "Aus Manhattan raus", "Manhattan → Manhattan", "Außerhalb → Außerhalb"
        ]}
    )
    st.plotly_chart(fig, use_container_width=True)

def render_sampling_promille_control(panel_key: str) -> int:
    """
    Einziger Sampling-Regler (1–100 ‰, Default 10 ‰), positioniert unter Chord-Regionen.
    Speichert den Wert in st.session_state[f"{panel_key}_sample_promille"].
    """
    key = f"{panel_key}_sample_promille"
    return st.slider(
        "Stichprobe (Promille, ‰)",
        min_value=1, max_value=100,
        value=st.session_state.get(key, 5),  # Default 10 ‰
        step=1, key=key,
        help="Anteil der Zeilen, die für Fluss- & Chord-Grafiken verwendet werden."
    )


def render_schema(df: pd.DataFrame, cols: dict):
    st.write("**Erkannte Spalten:**")
    st.json(cols)
    st.write("**Alle Spalten:**")
    st.write(list(df.columns))


def render_map(df: pd.DataFrame, cols: dict, panel_key: str):
    """
    Karten-Tab:
      - Darstellungsmodus:
        * Kreise (Bubbles): 2D, Radius ~ sqrt(Trips), schwarze Label-Zahl
        * Zonen-Fill (Choropleth): Flächenfärbung je Zone + schwarze Label-Zahl am Centroid
      - Helle Basemap
      - Globaler Zeitfilter ist bereits auf df angewandt (im Panel)
    """
    gj = st.session_state.get("zones_gj")
    cents = st.session_state.get("zones_centroids") or {}
    if gj is None:
        st.info("Bitte oben die taxi_zones.csv laden, um Karten zu aktivieren.")
        return

    mode_io = st.radio(
        "Visualisieren:",
        ["Kreise (Bubbles)", "Zonen-Fill (Choropleth)"],
        horizontal=True,
        key=f"{panel_key}_map_vis_mode"
    )
    what = st.radio(
        "Datenbasis:",
        ["Start (Pickup)", "Ende (Dropoff)"],
        horizontal=True,
        key=f"{panel_key}_mapmode"
    )

    # Spaltenauswahl nach Modus
    lat_col = cols["pu_lat"] if what.startswith("Start") else cols["do_lat"]
    lon_col = cols["pu_lon"] if what.startswith("Start") else cols["do_lon"]
    locid_col = cols["pulocid_col"] if what.startswith("Start") else cols["dolocid_col"]

    initial_view_state = pdk.ViewState(latitude=40.72, longitude=-73.98, zoom=10.2, pitch=0)

    # ---------- Helper ----------
    def _valid_coord(x, y):
        try:
            return -74.3 <= float(x) <= -73.6 and 40.4 <= float(y) <= 41.0
        except Exception:
            return False

    def _aggregate_points(dfin: pd.DataFrame) -> pd.DataFrame:
        """Roh-Lat/Lon -> gerasterte Bubbles (~110m), sonst via LocationID -> Centroids."""
        if lat_col in dfin and lon_col in dfin:
            pts = dfin[[lon_col, lat_col]].rename(columns={lon_col: "lon", lat_col: "lat"})
            pts = pts[pts.apply(lambda r: _valid_coord(r["lon"], r["lat"]), axis=1)]
            if pts.empty:
                return pts
            cell = 3  # ~0.001° ~ 110 m
            pts["lon_c"] = pts["lon"].round(cell)
            pts["lat_c"] = pts["lat"].round(cell)
            agg = pts.groupby(["lon_c", "lat_c"]).size().reset_index(name="trips")
            agg.rename(columns={"lon_c": "lon", "lat_c": "lat"}, inplace=True)
            return agg[["lon", "lat", "trips"]]
        elif locid_col in dfin and cents:
            key = pd.to_numeric(dfin[locid_col], errors="coerce").dropna().astype(int)
            vc = key.value_counts().reset_index()
            vc.columns = ["zone", "trips"]
            vc["lon"] = vc["zone"].map(lambda z: cents.get(int(z), (np.nan, np.nan))[0])
            vc["lat"] = vc["zone"].map(lambda z: cents.get(int(z), (np.nan, np.nan))[1])
            return vc.dropna(subset=["lon", "lat"])[["lon", "lat", "trips", "zone"]]
        else:
            return pd.DataFrame()

    def _color_scale(val, vmin, vmax):
        """
        Einfache Blue-Ramp (hell -> dunkel) als RGBA.
        vmin/vmax inkl. Clipping; gibt [r,g,b,a].
        """
        if vmax <= vmin:
            vmax = vmin + 1e-9
        t = float(np.clip((val - vmin) / (vmax - vmin + 1e-9), 0, 1))
        # Helles Blau zu Dunkelblau (ungefähr)
        # low: 230,245,255  high: 8,48,107
        r = int(230 + t * (8 - 230))
        g = int(245 + t * (48 - 245))
        b = int(255 + t * (107 - 255))
        return [r, g, b, 170]  # alpha leicht transparent

    # ---------- Layer: Zonen-Grenzen (dezent) ----------
    border_layer = pdk.Layer(
        "GeoJsonLayer",
        gj,
        stroked=True,
        filled=False,
        get_line_color=[60, 60, 60, 140],
        line_width_min_pixels=1,
    )

    layers = [border_layer]

    if mode_io.startswith("Kreise"):
        # -------- BUBBLE-DARSTELLUNG --------
        pts = _aggregate_points(df)
        if pts.empty:
            st.info("Keine Punkte für die Kartendarstellung gefunden.")
            return

        # Sanfte Skalierung (Meter)
        trips = pts["trips"].astype(float)
        t_min = max(trips.min(), 1.0)
        t_p95 = np.percentile(trips, 95) if len(trips) > 1 else trips.max()
        min_r, max_r = 80, 600
        base = np.sqrt(t_min)
        top = np.sqrt(t_p95) if t_p95 > 0 else 1.0

        def scale(t):
            s = (np.sqrt(t) - base) / (top - base + 1e-9)
            return float(np.clip(min_r + s * (max_r - min_r), min_r, max_r))

        pts["radius"] = trips.apply(scale).astype(float)
        pts["label"] = pts["trips"].astype(int).astype(str)

        layers += [
            pdk.Layer(
                "ScatterplotLayer",
                data=pts,
                get_position='[lon, lat]',
                get_radius="radius",
                pickable=True,
                stroked=True,
                filled=True,
                get_fill_color=[30, 136, 229, 120],
                get_line_color=[30, 136, 229, 200],
                line_width_min_pixels=1,
            ),
            pdk.Layer(
                "TextLayer",
                data=pts,
                get_position='[lon, lat]',
                get_text="label",
                get_size=12,
                get_color=[0, 0, 0, 230],      # <-- schwarze Zahlen
                get_text_anchor='"middle"',
                get_alignment_baseline='"center"',
            )
        ]

    else:
        # -------- CHOROPLETH-DARSTELLUNG --------
        # Trips pro Zone
        trips_by_zone = pd.Series(dtype=float)
        if locid_col in df:
            key = pd.to_numeric(df[locid_col], errors="coerce").dropna().astype(int)
            trips_by_zone = key.value_counts()
        elif lat_col in df and lon_col in df and cents:
            # Fallback: runde auf Centroids / nächstgelegene Zone? (grobes Mapping)
            # Einfacher Workaround: ohne LOC-ID kein Choropleth.
            st.warning("Für die Zonen-Färbung wird eine LocationID-Spalte benötigt.")
            return
        else:
            st.warning("Für die Zonen-Färbung wird eine LocationID-Spalte benötigt.")
            return

        # Min/Max für Farbskala (robust per 95. Perzentil)
        if trips_by_zone.empty:
            st.info("Keine Zonen-Tripdaten für Choropleth vorhanden.")
            return
        vmin = max(trips_by_zone.min(), 0)
        vmax = float(np.percentile(trips_by_zone.values, 95))

        # Kopie der Features mit 'trips' und 'fill_color' in properties
        features_colored = []
        for feat in gj.get("features", []):
            props = dict(feat.get("properties", {}))
            locid = int(props.get("LocationID", -1)) if props.get("LocationID") is not None else -1
            trips_val = float(trips_by_zone.get(locid, 0.0))
            props["trips"] = int(trips_val)
            props["fill_color"] = _color_scale(trips_val, vmin, vmax)
            features_colored.append({
                "type": "Feature",
                "properties": props,
                "geometry": feat.get("geometry")
            })
        gj_colored = {"type": "FeatureCollection", "features": features_colored}

        # Gefüllte Zonen
        layers.append(
            pdk.Layer(
                "GeoJsonLayer",
                gj_colored,
                stroked=True,
                filled=True,
                get_fill_color="properties.fill_color",
                get_line_color=[80, 80, 80, 160],
                line_width_min_pixels=1,
            )
        )

        # Labels am Zonen-Centroid (schwarz)
        labels_df = pd.DataFrame([
            {
                "lon": cents[z][0], "lat": cents[z][1],
                "label": str(int(trips_by_zone.get(z, 0)))
            }
            for z in cents.keys()
            if z in cents and z in trips_by_zone and not any(np.isnan(cents[z]))
        ])
        if not labels_df.empty:
            layers.append(
                pdk.Layer(
                    "TextLayer",
                    data=labels_df,
                    get_position='[lon, lat]',
                    get_text="label",
                    get_size=12,
                    get_color=[0, 0, 0, 230],   # schwarz
                    get_text_anchor='"middle"',
                    get_alignment_baseline='"center"',
                )
            )

    r = pdk.Deck(
        layers=layers,
        initial_view_state=initial_view_state,
        tooltip={"text": "Trips: {trips}"},
        map_style="mapbox://styles/mapbox/light-v9",  # helle Basemap
    )
    st.pydeck_chart(r, use_container_width=True)


def render_balance_map(df: pd.DataFrame, cols: dict, panel_key: str):
    gj = st.session_state.get("zones_gj")
    cents = st.session_state.get("zones_centroids") or {}
    if gj is None:
        st.info("Bitte oben die taxi_zones.csv laden, um Karten zu aktivieren.")
        return

    puloc = cols.get("pulocid_col")
    doloc = cols.get("dolocid_col")
    if puloc not in df.columns or doloc not in df.columns:
        st.warning("Für die Bilanz benötigt die Karte PULocationID und DOLocationID.")
        return

    pu = pd.to_numeric(df[puloc], errors="coerce").dropna().astype(int).value_counts()
    do = pd.to_numeric(df[doloc], errors="coerce").dropna().astype(int).value_counts()

    all_zones = set(pu.index).union(set(do.index))
    balance = {}
    for z in all_zones:
        balance[int(z)] = int(pu.get(z, 0) - do.get(z, 0))

    if not balance:
        st.info("Keine Zonen-Counts vorhanden.")
        return

    vmax_abs = np.percentile(np.abs(list(balance.values())), 95)
    # färbte Features
    colored_feats = []
    for feat in gj.get("features", []):
        props = dict(feat.get("properties", {}))
        locid = props.get("LocationID")
        try:
            locid = int(locid)
        except Exception:
            locid = None
        val = balance.get(locid, 0) if locid is not None else 0
        props["balance"] = int(val)
        props["fill_color"] = _diverging_color(val, vmax_abs)
        colored_feats.append({"type": "Feature", "properties": props, "geometry": feat.get("geometry")})
    gj_bal = {"type": "FeatureCollection", "features": colored_feats}

    # Label-DF (Centroid + Zahl)
    labels = []
    for z, (lon, lat) in cents.items():
        if z in balance and not (np.isnan(lon) or np.isnan(lat)):
            labels.append({"lon": lon, "lat": lat, "label": str(balance[z])})
    labels_df = pd.DataFrame(labels)

    layers = [
        pdk.Layer(
            "GeoJsonLayer",
            gj_bal,
            stroked=True,
            filled=True,
            get_fill_color="properties.fill_color",
            get_line_color=[80, 80, 80, 160],
            line_width_min_pixels=1,
            pickable=True,
        )
    ]
    if not labels_df.empty:
        layers.append(
            pdk.Layer(
                "TextLayer",
                data=labels_df,
                get_position='[lon, lat]',
                get_text="label",
                get_size=12,
                get_color=[0, 0, 0, 230],   # schwarze Labels
                get_text_anchor='"middle"',
                get_alignment_baseline='"center"',
            )
        )

    r = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=40.72, longitude=-73.98, zoom=10.2, pitch=0),
        tooltip={"text": "Bilanz (PU - DO): {balance}"},
        map_style="mapbox://styles/mapbox/light-v9",
    )
    st.pydeck_chart(r, use_container_width=True)

    st.caption("**Farben:** Grün = mehr Pickups als Dropoffs · Rot = mehr Dropoffs als Pickups · Intensität = Betrag der Differenz.")

def render_flow_map_regions(df: pd.DataFrame, cols: dict, panel_key: str,
                            flows_reg: pd.DataFrame | None = None):
    """
    Borough/Airport-Flüsse:
      • Eine Spur pro Kante (keine zwei Halbfarben) → keine „Verdopplung“ mehr
      • Self-Loops entfernt
      • Deutlich dickere Kanten (8–20 px, sqrt-Skalierung)
      • Kleiner roter Zielpunkt am Destination-Anchor
      • Optionales Label "SRC → DST: n" am Kurvenmittelpunkt (standard: an)
    """
    import math
    import numpy as np

    gj = st.session_state.get("zones_gj")
    cents = st.session_state.get("zones_centroids") or {}
    if gj is None:
        st.info("Bitte oben die taxi_zones.csv laden.")
        return

    puloc = cols.get("pulocid_col"); doloc = cols.get("dolocid_col")
    if puloc not in df.columns or doloc not in df.columns:
        st.warning("Für die Flusskarte werden PULocationID und DOLocationID benötigt.")
        return

    # Falls nichts übergeben wurde: aus der Stichprobe aggregieren
    if flows_reg is None or flows_reg.empty:
        df_used = _flow_chord_sample(df, panel_key)
        if df_used is None or df_used.empty:
            st.info("Keine Daten nach Stichprobe.")
            return
        locid_to_bor, locid_to_zone = get_zone_lookups()
        flows_reg = aggregate_flows_by_region(df_used, puloc, doloc, locid_to_zone, locid_to_bor)

    if flows_reg is None or flows_reg.empty:
        st.info("Keine Kanten nach aktuellem Filter.")
        return

    # Self-Loops raus
    flows = flows_reg[flows_reg["src_region"] != flows_reg["dst_region"]].copy()
    if flows.empty:
        st.info("Keine inter-regionalen Kanten.")
        return

    region_cents = compute_region_centroids(gj, cents)
    if not region_cents:
        st.info("Regionen-Centroids konnten nicht ermittelt werden.")
        return

    # Dicke 8..20 px
    t = flows["trips"].astype(float).values
    tmin = max(t.min(), 1.0)
    t95  = np.percentile(t, 95) if len(t) > 1 else tmin
    base = math.sqrt(tmin); top = math.sqrt(t95) if t95 > 0 else 1.0
    def w_scale(x):
        s = (math.sqrt(float(x)) - base) / (top - base + 1e-9)
        return float(np.clip(8.0 + s*(20.0-8.0), 8.0, 20.0))

    # Helper
    def meters_to_deg_lon(meters: float, lat_deg: float) -> float:
        return float(meters / (111_320.0 * max(math.cos(math.radians(lat_deg)), 1e-6)))

    def anchors(region: str, offset_m: float = 220.0):
        if region not in region_cents: return None, None
        lon, lat = region_cents[region]
        dlon = meters_to_deg_lon(offset_m, lat)
        return (lon + dlon, lat), (lon - dlon, lat)

    def curve(p0, p2, c=0.04):
        sx, sy = p0; ex, ey = p2
        mx, my = (sx+ex)/2.0, (sy+ey)/2.0
        vx, vy = (ex-sx, ey-sy)
        L = math.hypot(vx, vy) or 1e-9
        nx, ny = (-vy/L, vx/L)
        return [[sx, sy], [mx + nx*L*c, my + ny*L*c], [ex, ey]]

    # Toggle für Labels (optional, standard: an)
    show_labels = st.checkbox("Labels (A → B: Anzahl) anzeigen", value=True,
                              key=f"{panel_key}_flow_regions_showlabels")

    # Daten für Lagen
    paths, targets, labels = [], [], []
    for s, d, v in flows[["src_region","dst_region","trips"]].itertuples(index=False):
        if s not in region_cents or d not in region_cents:
            continue
        p0_out, _ = anchors(s); _, p2_in = anchors(d)
        if p0_out is None or p2_in is None:
            continue

        path = curve(p0_out, p2_in, c=0.04)
        width = w_scale(v)

        paths.append({"path": path, "trips": int(v), "width": width})
        targets.append({"lon": p2_in[0], "lat": p2_in[1]})
        if show_labels:
            # Mittelpunkts-Label (Kontrollpunkt)
            cx, cy = path[1]
            labels.append({"lon": cx, "lat": cy, "text": f"{s} → {d}: {int(v):,}".replace(",", ".")})

    df_paths = pd.DataFrame(paths)
    df_tgts  = pd.DataFrame(targets)
    df_lbl   = pd.DataFrame(labels) if show_labels and labels else pd.DataFrame()

    layers = [
        pdk.Layer("GeoJsonLayer", st.session_state["zones_gj"],
                  stroked=True, filled=False,
                  get_line_color=[80, 80, 80, 110], line_width_min_pixels=1)
    ]
    if not df_paths.empty:
        layers.append(
            pdk.Layer(
                "PathLayer",
                df_paths,
                get_path="path",
                get_width="width",
                width_units="pixels",
                rounded=True,
                pickable=True,
                auto_highlight=True,
                # eine klare, neutrale Kantenfarbe
                get_color=[50, 50, 50, 230],
            )
        )
    if not df_tgts.empty:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                df_tgts,
                get_position='[lon, lat]',
                get_radius=35,
                filled=True, stroked=True,
                get_fill_color=[200, 0, 50, 220],
                get_line_color=[120, 0, 30, 230],
                line_width_min_pixels=1,
            )
        )
    if show_labels and not df_lbl.empty:
        layers.append(
            pdk.Layer(
                "TextLayer",
                df_lbl,
                get_position='[lon, lat]',
                get_text='text',
                get_size=12,
                get_color=[0, 0, 0, 255],
                get_text_anchor='"middle"',
                get_alignment_baseline='"center"',
            )
        )

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=40.72, longitude=-73.98, zoom=10.2, pitch=0),
        tooltip={"text": "Trips: {trips}"},
        map_style="mapbox://styles/mapbox/light-v9",
    )
    st.pydeck_chart(deck, use_container_width=True)


def render_flow_map(
    df: pd.DataFrame,
    cols: dict,
    panel_key: str,
    flows: pd.DataFrame | None = None
):
    import math

    gj = st.session_state.get("zones_gj")
    cents = st.session_state.get("zones_centroids") or {}
    if gj is None:
        st.info("Bitte oben die taxi_zones.csv laden, um Karten zu aktivieren.")
        return

    puloc = cols.get("pulocid_col")
    doloc = cols.get("dolocid_col")

    # --- Flows vorbereiten (Sampling vor Aggregation) ---
    if flows is None:
        if puloc not in df.columns or doloc not in df.columns:
            st.warning("Für die Flusskarte werden PULocationID und DOLocationID benötigt.")
            return
        df_used = _flow_chord_sample(df, panel_key)
        if df_used is None or df_used.empty:
            st.info("Keine Daten nach Stichprobe.")
            return

        od = df_used[[puloc, doloc]].copy()
        od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
        od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
        od = od.dropna().astype(int)
        if od.empty:
            st.info("Keine OD-Daten verfügbar (nach Stichprobe).")
            return

        flows = od.value_counts().reset_index(name="trips")
        flows.columns = ["src", "dst", "trips"]
    else:
        flows = flows.copy()

    if flows.empty:
        st.info("Keine Kanten nach aktuellem Filter.")
        return

    # Self-Loops separieren
    self_loops = flows[flows["src"] == flows["dst"]].copy()
    flows = flows[flows["src"] != flows["dst"]].copy()

    # Breiten-/Farb-Skalierung (ohne Fokus/Filter)
    t = flows["trips"].astype(float).values
    t_min = max(float(t.min()) if len(t) else 1.0, 1.0)
    t_p95 = float(np.percentile(t, 95)) if len(t) > 1 else t_min

    def width_scale(x: float) -> float:
        base, top = math.sqrt(t_min), math.sqrt(t_p95) if t_p95 > 0 else 1.0
        s = (math.sqrt(float(x)) - base) / (top - base + 1e-9)
        return float(np.clip(2.0 + s * (10.0 - 2.0), 2.0, 10.0))

    def green_shade(val: float, vmin: float, vmax: float, alpha: int) -> list[int]:
        if vmax <= vmin: vmax = vmin + 1e-9
        tt = float(np.clip((val - vmin) / (vmax - vmin), 0, 1))
        r = int(199 + tt * (0   - 199))
        g = int(233 + tt * (109 - 233))
        b = int(192 + tt * (44  - 192))
        return [r, g, b, int(alpha)]

    def red_shade(val: float, vmin: float, vmax: float, alpha: int) -> list[int]:
        if vmax <= vmin: vmax = vmin + 1e-9
        tt = float(np.clip((val - vmin) / (vmax - vmin), 0, 1))
        r = int(254 + tt * (165 - 254))
        g = int(224 + tt * (15  - 224))
        b = int(210 + tt * (21  - 210))
        return [r, g, b, int(alpha)]

    def meters_to_deg_lon(meters: float, lat_deg: float) -> float:
        return float(meters / (111_320.0 * max(math.cos(math.radians(lat_deg)), 1e-6)))

    def anchor_points(zone_id: int, offset_m: float = 120.0):
        if zone_id not in cents:
            return None, None
        lon, lat = cents[zone_id]
        dlon = meters_to_deg_lon(offset_m, lat)
        out_anchor = (lon + dlon, lat)   # Ausgang
        in_anchor  = (lon - dlon, lat)   # Eingang
        return out_anchor, in_anchor

    def curved_path(start: tuple[float,float], end: tuple[float,float], curvature_factor: float = 0.05):
        sx, sy = start; ex, ey = end
        mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
        vx, vy = (ex - sx), (ey - sy)
        seg_len = math.hypot(vx, vy)
        if seg_len == 0:
            return [[sx, sy], [ex, ey]]
        nx, ny = (-vy / seg_len, vx / seg_len)
        ox, oy = (nx * seg_len * curvature_factor, ny * seg_len * curvature_factor)
        cx, cy = (mx + ox, my + oy)
        return [[sx, sy], [cx, cy], [ex, ey]]

    # Pfade bauen
    paths_first, paths_second = [], []
    for src, dst, trips in flows[["src", "dst", "trips"]].itertuples(index=False):
        src = int(src); dst = int(dst); trips = int(trips)
        if src not in cents or dst not in cents:
            continue
        out_src, _ = anchor_points(src)
        _, in_dst = anchor_points(dst)
        if out_src is None or in_dst is None:
            continue

        path = curved_path(out_src, in_dst, curvature_factor=0.05)
        if len(path) == 3:
            p1, p2 = [path[0], path[1]], [path[1], path[2]]
        else:
            mid = [(path[0][0]+path[-1][0])/2.0, (path[0][1]+path[-1][1])/2.0]
            p1, p2 = [path[0], mid], [mid, path[-1]]

        w = width_scale(trips)
        alpha = 220  # konstant, kein Fokus

        col_g = green_shade(trips, t_min, t_p95, alpha)
        col_r = red_shade(trips, t_min, t_p95, alpha)

        paths_first.append({"path": p1, "trips": trips, "width": w, "color": col_g})
        paths_second.append({"path": p2, "trips": trips, "width": w, "color": col_r})

    flows_first = pd.DataFrame(paths_first)
    flows_second = pd.DataFrame(paths_second)

    # Self-Loops als Kreise + Label
    self_pts = pd.DataFrame()
    if not self_loops.empty:
        self_loops["lon"] = self_loops["src"].map(lambda z: cents.get(int(z), (np.nan, np.nan))[0])
        self_loops["lat"] = self_loops["src"].map(lambda z: cents.get(int(z), (np.nan, np.nan))[1])
        self_loops = self_loops.dropna(subset=["lon", "lat"])
        if not self_loops.empty:
            tt = self_loops["trips"].astype(float)
            tt_min = max(tt.min(), 1.0)
            tt_p95 = np.percentile(tt, 95) if len(tt) > 1 else tt.max()
            base_r, top_r = math.sqrt(tt_min), (math.sqrt(tt_p95) if tt_p95 > 0 else 1.0)
            min_r, max_r = 60.0, 300.0
            def r_scale(x):
                s = (math.sqrt(float(x)) - base_r) / (top_r - base_r + 1e-9)
                return float(np.clip(min_r + s * (max_r - min_r), min_r, max_r))
            self_loops["radius"] = self_loops["trips"].apply(r_scale)
            self_loops["label"]  = self_loops["trips"].astype(int).astype(str)
            self_pts = self_loops[["lon", "lat", "radius", "label", "trips"]].copy()

    layers = [
        pdk.Layer("GeoJsonLayer", gj, stroked=True, filled=False,
                  get_line_color=[80, 80, 80, 120], line_width_min_pixels=1)
    ]
    if not flows_first.empty:
        layers.append(pdk.Layer("PathLayer", flows_first, get_path="path", get_color="color",
                                get_width="width", width_units="pixels", width_min_pixels=1,
                                rounded=True, pickable=True, auto_highlight=True))
    if not flows_second.empty:
        layers.append(pdk.Layer("PathLayer", flows_second, get_path="path", get_color="color",
                                get_width="width", width_units="pixels", width_min_pixels=1,
                                rounded=True, pickable=True, auto_highlight=True))
    if not self_pts.empty:
        layers.append(pdk.Layer("ScatterplotLayer", self_pts, get_position='[lon, lat]',
                                get_radius='radius', filled=False, stroked=True,
                                get_line_color=[30, 30, 30, 220], line_width_min_pixels=1.5,
                                pickable=True))
        layers.append(pdk.Layer("TextLayer", self_pts, get_position='[lon, lat]',
                                get_text='label', get_size=12, get_color=[0, 0, 0, 230],
                                get_text_anchor='"middle"', get_alignment_baseline='"center"'))

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=40.72, longitude=-73.98, zoom=10.2, pitch=0),
        tooltip={"text": "Trips: {trips}"},
        map_style="mapbox://styles/mapbox/light-v9",
    )
    st.pydeck_chart(deck, use_container_width=True)


def render_chord_plotly_regions(df: pd.DataFrame, cols: dict, panel_key: str,
                                flows_reg: pd.DataFrame | None = None):
    """
    Chord auf Borough/Airport-Ebene – ohne Fokus.
    Self-Loops werden ignoriert.
    """
    import math
    import plotly.graph_objects as go
    import numpy as np

    # Wenn nichts übergeben: aus Stichprobe aggregieren
    if flows_reg is None or flows_reg.empty:
        puloc = cols.get("pulocid_col"); doloc = cols.get("dolocid_col")
        if puloc not in df.columns or doloc not in df.columns:
            st.info("Keine PULocationID/DOLocationID -> kein Regionen-Chord.")
            return
        df_used = _flow_chord_sample(df, panel_key)
        if df_used is None or df_used.empty:
            st.info("Keine Daten nach Stichprobe.")
            return
        locid_to_bor, locid_to_zone = get_zone_lookups()
        flows_reg = aggregate_flows_by_region(df_used, puloc, doloc, locid_to_zone, locid_to_bor)

    flows = flows_reg[flows_reg["src_region"] != flows_reg["dst_region"]].copy()
    if flows.empty:
        st.info("Keine inter-regionalen Kanten.")
        return

    nodes = sorted(set(flows["src_region"]).union(set(flows["dst_region"])))
    # Kreis-Layout
    N = len(nodes)
    ang = np.linspace(0, 2*np.pi, N, endpoint=False)
    R = 1.0
    pos = {n: (R*math.cos(a), R*math.sin(a)) for n, a in zip(nodes, ang)}

    # Node-Size ∝ in+out
    deg = {n: 0 for n in nodes}
    for s, d, v in flows[["src_region", "dst_region", "trips"]].itertuples(index=False):
        v = int(v); deg[s] += v; deg[d] += v
    dv = np.array(list(deg.values()), dtype=float)
    dmin = max(dv.min(), 1.0); d95 = np.percentile(dv, 95) if len(dv) > 1 else dmin
    def node_size(v):
        s = (math.sqrt(v) - math.sqrt(dmin)) / (math.sqrt(d95) - math.sqrt(dmin) + 1e-9)
        return float(np.clip(10 + s*(40-10), 10, 40))

    # Farben: Boroughs farbig, Airports grau
    def node_color(n: str) -> str:
        airport = n.endswith("Airport")
        pal = {"Manhattan":"#1f77b4","Brooklyn":"#2ca02c","Queens":"#17becf",
               "Bronx":"#9467bd","Staten Island":"#8c564b"}
        return "#7f7f7f" if airport else pal.get(n, "#9e9e9e")

    # Edge-Buckets (performant), Opazität nur nach Gewicht
    val = flows["trips"].astype(float).values
    vmin = max(val.min(), 1.0); v95 = np.percentile(val, 95) if len(val) > 1 else vmin
    def k_norm(x):  # 0..1
        return float(np.clip((math.sqrt(x)-math.sqrt(vmin)) / (math.sqrt(v95)-math.sqrt(vmin)+1e-9), 0, 1))
    bins   = [0.0, 0.25, 0.5, 0.75, 1.0]
    widths = [1.5, 3.0, 4.5, 6.0]
    op_base, op_max = 0.08, 0.9

    def quad(p0, p1, p2, n=24):
        t = np.linspace(0, 1, n)
        bx = (1-t)**2*p0[0] + 2*(1-t)*t*p1[0] + t**2*p2[0]
        by = (1-t)**2*p0[1] + 2*(1-t)*t*p1[1] + t**2*p2[1]
        return bx, by

    traces = [{"x": [], "y": [], "opacity": 0.4} for _ in widths]
    pull = 0.65
    for s, d, v in flows[["src_region","dst_region","trips"]].itertuples(index=False):
        p0 = pos[s]; p2 = pos[d]
        p1 = (pull*(p0[0]+p2[0])/2.0, pull*(p0[1]+p2[1])/2.0)
        bx, by = quad(p0, p1, p2, n=24)
        k = k_norm(v)
        bidx = next(i for i in range(4) if bins[i] <= k <= bins[i+1] or (i==3 and k>=bins[i]))
        op = op_base + k*(op_max - op_base)
        traces[bidx]["x"].extend(list(bx) + [None])
        traces[bidx]["y"].extend(list(by) + [None])
        traces[bidx]["opacity"] = max(traces[bidx]["opacity"], op)

    edge_traces = [
        go.Scatter(
            x=t["x"], y=t["y"], mode="lines",
            line=dict(color="rgba(80,80,80,1.0)", width=widths[i], shape="spline"),
            opacity=t["opacity"], hoverinfo="skip", showlegend=False
        )
        for i, t in enumerate(traces) if t["x"]
    ]

    node_x = [pos[n][0] for n in nodes]
    node_y = [pos[n][1] for n in nodes]
    node_sizes  = [node_size(deg[n]) for n in nodes]
    node_colors = [node_color(n) for n in nodes]

    nodes_trace = go.Scatter(
        x=node_x, y=node_y, mode="markers+text",
        text=nodes, textposition="middle right", textfont=dict(size=11),
        marker=dict(size=node_sizes, color=node_colors,
                    line=dict(width=1, color="rgba(0,0,0,0.5)")),
        hovertext=[f"{n}<br>Trips: {deg[n]:,}".replace(",", ".") for n in nodes],
        hoverinfo="text", showlegend=False,
    )

    fig = go.Figure(edge_traces + [nodes_trace])
    fig.update_layout(
        title="Chord – Regionen (Boroughs + Airports)",
        width=900, height=700, margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        plot_bgcolor="white", hovermode="closest"
    )
    st.plotly_chart(fig, use_container_width=True)



def render_chord_plotly(
    df: pd.DataFrame, cols: dict, panel_key: str, flows: pd.DataFrame | None = None
):
    """
    Plotly-Chord (Zonen):
      - zieht VOR der Aggregation eine Zufallsstichprobe (Panel-weit über _flow_chord_sample),
      - Self-Loops (src==dst) entfernt,
      - Kanten in 4 Breiten-Buckets (performant),
      - KEIN Fokus und KEIN Trips-Min/Max-Filter (nur Sampling-Slider).
    """
    import math
    import plotly.graph_objects as go

    if st.session_state.get("zones_gj") is None:
        st.info("Zonen-Datei nicht geladen – Chord-Darstellung deaktiviert.")
        return

    puloc = cols.get("pulocid_col"); doloc = cols.get("dolocid_col")
    if puloc not in df.columns or doloc not in df.columns:
        st.info("PULocationID/DOLocationID werden für das Chord-Diagramm benötigt.")
        return

    # --- Flows vorbereiten (Sampling vor Aggregation) ---
    if flows is None:
        df_used = _flow_chord_sample(df, panel_key)
        if df_used is None or df_used.empty:
            st.info("Keine Daten nach Stichprobe.")
            return
        od = df_used[[puloc, doloc]].copy()
        od[puloc] = pd.to_numeric(od[puloc], errors="coerce").astype("Int64")
        od[doloc] = pd.to_numeric(od[doloc], errors="coerce").astype("Int64")
        od = od.dropna().astype(int)
        if od.empty:
            st.info("Keine OD-Daten verfügbar (nach Stichprobe).")
            return
        flows = od.value_counts().reset_index(name="trips")
        flows.columns = ["src", "dst", "trips"]
    else:
        flows = flows.copy()

    # Self-Loops raus
    flows = flows[flows["src"] != flows["dst"]]
    if flows.empty:
        st.info("Keine Kanten nach aktueller Stichprobe.")
        return

    locid_to_borough, locid_to_zone = get_zone_lookups()
    node_ids = sorted(set(flows["src"]).union(set(flows["dst"])))
    if not node_ids:
        st.info("Keine Knoten für Chord-Darstellung.")
        return

    # Node-Größe (in+out)
    deg_sum = {
        i: int(flows.loc[flows["src"] == i, "trips"].sum()) + int(flows.loc[flows["dst"] == i, "trips"].sum())
        for i in node_ids
    }
    deg_vals = np.array(list(deg_sum.values()), dtype=float)
    dmin = max(deg_vals.min(), 1.0) if len(deg_vals) else 1.0
    d95  = np.percentile(deg_vals, 95) if len(deg_vals) else dmin
    def node_size(v):
        s = (math.sqrt(v) - math.sqrt(dmin)) / (math.sqrt(d95) - math.sqrt(dmin) + 1e-9)
        return float(np.clip(10 + s * (40 - 10), 10, 40))

    # Kreis-Layout
    N = len(node_ids)
    angles = np.linspace(0, 2*np.pi, N, endpoint=False)
    R = 1.0
    pos = {nid: (R*math.cos(ang), R*math.sin(ang)) for nid, ang in zip(node_ids, angles)}

    # Farben nach Borough
    boroughs = sorted({locid_to_borough.get(i, "Unknown") for i in node_ids})
    pal = {b: c for b, c in zip(boroughs, ["#1f77b4","#ff7f0e","#2ca02c","#d62728","#9467bd","#8c564b"])}

    # Edge-Buckets (Breite/Opazität aus Gewicht)
    val = flows["trips"].astype(float).values
    vmin = max(val.min(), 1.0)
    v95  = np.percentile(val, 95) if len(val) > 1 else vmin
    def w_norm(x):
        return float(np.clip((math.sqrt(x) - math.sqrt(vmin)) / (math.sqrt(v95) - math.sqrt(vmin) + 1e-9), 0, 1))
    bins   = [0.0, 0.25, 0.5, 0.75, 1.0]
    widths = [1.5, 3.0, 4.5, 6.0]
    op_base, op_max = 0.08, 0.9

    def quad_bezier(p0, p1, p2, n=24):
        t  = np.linspace(0, 1, n)
        bx = (1-t)**2*p0[0] + 2*(1-t)*t*p1[0] + t**2*p2[0]
        by = (1-t)**2*p0[1] + 2*(1-t)*t*p1[1] + t**2*p2[1]
        return bx, by

    traces_data = [{"x": [], "y": [], "opacities": []} for _ in widths]
    pull = 0.65
    for src, dst, trips in flows[["src","dst","trips"]].itertuples(index=False):
        if src not in pos or dst not in pos:
            continue
        p0 = pos[src]; p2 = pos[dst]
        p1 = (pull*(p0[0]+p2[0])/2.0, pull*(p0[1]+p2[1])/2.0)
        bx, by = quad_bezier(p0, p1, p2, n=24)

        k = w_norm(trips)
        bidx = next(i for i in range(4) if bins[i] <= k <= bins[i+1] or (i==3 and k>=bins[i]))
        op = op_base + k*(op_max - op_base)

        traces_data[bidx]["x"].extend(list(bx) + [None])
        traces_data[bidx]["y"].extend(list(by) + [None])
        traces_data[bidx]["opacities"].append(op)

    edge_traces = []
    for i, d in enumerate(traces_data):
        if not d["x"]:
            continue
        op_bucket = float(np.max(d["opacities"])) if d["opacities"] else 0.4
        edge_traces.append(
            go.Scatter(
                x=d["x"], y=d["y"], mode="lines",
                line=dict(color="rgba(80,80,80,1.0)", width=widths[i], shape="spline"),
                opacity=op_bucket, hoverinfo="skip", showlegend=False, name=""
            )
        )

    node_x, node_y, node_text, node_color, node_sizes = [], [], [], [], []
    for nid in node_ids:
        x, y = pos[nid]
        node_x.append(x); node_y.append(y)
        node_text.append(
            f"{locid_to_zone.get(nid, nid)} ({nid})"
            f"<br>Borough: {locid_to_borough.get(nid,'?')}"
            f"<br>Trips: {deg_sum[nid]:,}".replace(",", ".")
        )
        node_color.append(pal.get(locid_to_borough.get(nid,"Unknown"), "#999999"))
        node_sizes.append(node_size(deg_sum[nid]))

    nodes_trace = go.Scatter(
        x=node_x, y=node_y, mode="markers+text",
        text=[locid_to_zone.get(n, n) for n in node_ids],
        textposition="middle right", textfont=dict(size=10),
        marker=dict(size=node_sizes, color=node_color, line=dict(width=1, color="rgba(0,0,0,0.5)")),
        hovertext=node_text, hoverinfo="text", name="Zonen"
    )

    fig = go.Figure(edge_traces + [nodes_trace])
    fig.update_layout(
        title="Chord-Diagramm (Plotly) – Zonenflüsse (Sampling)",
        width=900, height=700, margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        plot_bgcolor="white", hovermode="closest"
    )
    st.plotly_chart(fig, use_container_width=True)







def render_overlay(dfA: pd.DataFrame | None, dfB: pd.DataFrame | None):
    st.header("Vergleich & Overlay")
    if dfA is None or dfB is None:
        st.info("Für den Vergleich müssen beide Panels Daten geladen haben.")
        return
    if "__hour" in dfA.columns and "__hour" in dfB.columns:
        hourlyA = dfA.groupby("__hour").size().reset_index(name="tripsA")
        hourlyB = dfB.groupby("__hour").size().reset_index(name="tripsB")
        hourly = pd.merge(hourlyA, hourlyB, on="__hour", how="outer").fillna(0)
        hourly_m = hourly.melt(id_vars=["__hour"], value_vars=["tripsA", "tripsB"], var_name="panel", value_name="trips")
        fig = px.line(hourly_m, x="__hour", y="trips", color="panel", markers=True, title="Overlay: Fahrten pro Stunde (A vs. B)")
        st.plotly_chart(fig, use_container_width=True)


def _diverging_color(val: float, vmax_abs: float) -> list[int]:
    """
    Divergierende Farbskala (RGBA):
      < 0  -> Rot (hell -> dunkel mit |val|)
      = 0  -> hellgrau
      > 0  -> Grün (hell -> dunkel mit val)
    vmax_abs dient als Kappung (z. B. 95. Perzentil).
    """
    if vmax_abs <= 0:
        vmax_abs = 1.0
    t = float(np.clip(abs(val) / vmax_abs, 0, 1))
    # Helle -> dunkle Töne
    if val < 0:
        # rot: low 254,224,210  high 165,15,21
        r = int(254 + t * (165 - 254))
        g = int(224 + t * (15  - 224))
        b = int(210 + t * (21  - 210))
    elif val > 0:
        # grün: low 229,245,224  high 0,109,44
        r = int(229 + t * (0   - 229))
        g = int(245 + t * (109 - 245))
        b = int(224 + t * (44  - 224))
    else:
        r, g, b = 220, 220, 220  # neutral 0
    return [int(r), int(g), int(b), 180]


# =============================
# Panel UI
# =============================

def panel(title_key: str):
    st.subheader(title_key)

    # Quelle auswählen
    source_mode = st.radio(
        "Datenquelle",
        options=["Upload (Drag & Drop)", "Lokal (Pfad & Datum)"],
        horizontal=True,
        key=f"{title_key}_source",
    )

    # Parameter
    files = None
    root_dir = st.session_state.get(f"{title_key}_root", DEFAULT_BASE)
    dataset = st.session_state.get(f"{title_key}_dataset", "yellow_cab")
    year = st.session_state.get(f"{title_key}_year", "2025" if dataset == "yellow_cab" else "2025")
    month = st.session_state.get(f"{title_key}_month", "04")
    days = st.session_state.get(f"{title_key}_days", ["01"])

    if source_mode.startswith("Upload"):
        files = st.file_uploader(
            "CSV-Datei(en) hier ablegen",
            type=["csv"],
            accept_multiple_files=True,
            key=f"{title_key}_uploader",
        )
    else:
        root_dir = st.text_input("Basisordner", value=root_dir, key=f"{title_key}_root")
        dataset = st.selectbox("Datensatz", ["yellow_cab", "for_hire"], index=["yellow_cab","for_hire"].index(dataset), key=f"{title_key}_dataset")
        if dataset == "yellow_cab" and st.session_state.get(f"{title_key}_year") is None:
            year = "2025"
        if dataset == "for_hire" and st.session_state.get(f"{title_key}_year") is None:
            year = "2025"
        year = st.text_input("Jahr (YYYY)", value=year, key=f"{title_key}_year")
        month = st.text_input("Monat (MM)", value=month, key=f"{title_key}_month")
        days = st.multiselect("Tage (01-31)", options=[f"{i:02d}" for i in range(1, 32)], default=days, key=f"{title_key}_days")

    # Laden-Button
    if st.button("Laden", key=f"{title_key}_load_btn"):
        if source_mode.startswith("Upload"):
            temp_df = load_from_uploads(files)
        else:
            base_dir = os.path.join(root_dir, dataset)
            temp_df = load_from_directory(base_dir, year, month, days)
        df_loaded, _ = enrich_and_detect(temp_df)
        st.session_state["A_df" if title_key == "A" else "B_df"] = df_loaded

    # Dataset für Anzeige
    state_key = "A_df" if title_key == "A" else "B_df"
    df = st.session_state.get(state_key)
    if df is None or df.empty:
        st.info("Noch keine Daten im Panel.")
        return None, None

    df, cols = enrich_and_detect(df)
    df = apply_time_filter(df)

    # KPIs
    k = kpis(df, cols)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Zeilen", f"{k.get('rows', 0):,}".replace(",", "."))
    if k.get("date_range"):
        dmin_v, dmax_v = k["date_range"]
        try:
            c2.metric("Zeitraum", f"{pd.to_datetime(dmin_v):%Y-%m-%d} → {pd.to_datetime(dmax_v):%Y-%m-%d}")
        except Exception:
            c2.metric("Zeitraum", "–")
    if k.get("avg_distance") is not None:
        c3.metric("Ø Distanz", f"{k['avg_distance']:.2f}")
    if k.get("avg_fare") is not None:
        c4.metric("Ø Fare", f"{k['avg_fare']:.2f}")

    # Tabs: Charts / Schema / Karte
    with st.expander("Erste 10 Zeilen (Head)"):
        st.dataframe(df.head(10))

    tab1, tab2, tab3 = st.tabs(["Charts", "Schema/Spalten", "Karte"])

    with tab1:
        render_charts(df, cols)

    with tab2:
        render_schema(df, cols)

    with tab3:
        st.subheader("Karte – Kreise / Zonen-Fill")
        render_map(df, cols, title_key)

        st.markdown("---")
        st.subheader("Karte – Bilanz (Pickups − Dropoffs)")
        render_balance_map(df, cols, title_key)

        st.markdown("---")
        st.subheader("Chord – Regionen (Boroughs + Airports)")
        render_chord_plotly_regions(df, cols, title_key)

        # << Regler in Promille NACH dem Regionen-Chord >>
        render_sampling_promille_control(title_key)

        st.markdown("---")
        st.subheader("Karte – Flüsse (von → nach)")
        render_flow_map(df, cols, title_key)  # nutzt _flow_chord_sample → Promille-Regler

        st.markdown("---")
        st.subheader("Chord-Diagramm – Zonenflüsse")
        render_chord_plotly(df, cols, title_key)  # nutzt _flow_chord_sample → Promille-Regler


    return df, cols

# =============================
# Main App
# =============================

st.set_page_config(page_title="NYC Taxi Vergleich", layout="wide")

# Init State
for key in ["A_df", "B_df", "zones_gj", "zones_centroids", "zones_path"]:
    st.session_state.setdefault(key, None)

st.title("NYC Taxi – Interaktives Vergleichs-Dashboard")
st.caption("Zwei Panels unabhängig • Mehrere Tage kombinierbar • NYC-Zonen über CSV • Berechnung nur bei Klick auf 'Laden'")

# Zonen-UI (global)
render_zones_controls()

# Zeitfilter (global, wirkt auf alle Visuals)
render_time_filter()
# Zwei Panels
colA, colB = st.columns(2, gap="large")
with colA:
    st.header("Panel A")
    dfA, colsA = panel("A")
with colB:
    st.header("Panel B")
    dfB, colsB = panel("B")

# Overlay (nur Stunden)
st.divider()
render_overlay(dfA, dfB)
