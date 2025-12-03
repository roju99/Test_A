from pathlib import Path
import pandas as pd
import re

BASE_DIR = Path(__file__).resolve().parents[1] / "store" / "baseline_year"

# Allow multiple glob patterns per logical category (e.g. trip_data vs tripdata)
PATTERNS = {
    # Specific pattern for tripdata_general files in this folder
    "trip_data": ["tripdata_general_*.csv", "tripdata_baseline_*.csv", "tripdata*.csv"],
    "relocation_trip_data": ["relocation_trip_data_*.csv", "relocation_trip_data*.csv"],
    # "driverdata": ["driverdata_*.csv"],
    "orders": ["ordersdata_*.csv", "orders_dataa_*.csv", "order_data*.csv"],
}

date_regex = re.compile(r"\d{4}-\d{2}-\d{2}")

def load_category(patterns) -> pd.DataFrame:
    """Load and combine all CSVs matching one or more glob patterns.

    patterns: str | list[str]
    Returns empty DataFrame if nothing found.
    """
    if isinstance(patterns, str):
        patterns = [patterns]
    # Collect unique files
    seen = set()
    files = []
    for pat in patterns:
        for fp in BASE_DIR.rglob(pat):
            if fp not in seen and fp.is_file():
                seen.add(fp)
                files.append(fp)
    if not files:
        return pd.DataFrame()
    frames = []
    for fp in files:
        try:
            df = pd.read_csv(fp)
            df["__source_file"] = fp.name
            m = date_regex.search(str(fp))
            if m:
                df["date"] = m.group(0)
            frames.append(df)
        except Exception as e:
            print(f"Skipping {fp}: {e}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

def load_all():
    data = {key: load_category(patterns) for key, patterns in PATTERNS.items()}
    # Ensure trip_data does NOT include relocation files accidentally matched by broad patterns
    if not data["relocation_trip_data"].empty and not data["trip_data"].empty:
        relocation_files = set(data["relocation_trip_data"]["__source_file"].unique())
        data["trip_data"] = data["trip_data"][~data["trip_data"]["__source_file"].isin(relocation_files)].reset_index(drop=True)
    return data

# Load calendar_year.csv to filter test data
def load_calendar():
    calendar_path = "/home/mickm90/repos/qlearning/calendar_year.csv"
    calendar = pd.read_csv(calendar_path, parse_dates=["date"])
    calendar["date"] = calendar["date"].dt.strftime("%Y-%m-%d")  # Ensure date format matches trip_data
    return calendar

# Filter trip_data for test dates only
def filter_test_data(trip_data, calendar):
    if trip_data.empty:
        return trip_data
    test_dates = calendar.loc[calendar["set"] == "test", "date"]
    return trip_data[trip_data["date"].isin(test_dates)].reset_index(drop=True)

list_tests = ["gnn_year", "general_year", "baseline_year"]

for i in list_tests:
    BASE_DIR = Path(f"/home/mickm90/repos/qlearning/code/store/{i}")

    # Laden und Zusammenführen der Daten für jeden Dateityp
    print(60*"=")
    print(f"Scanning in: {BASE_DIR}")
    datasets = load_all()
    calendar = load_calendar()
    data = filter_test_data(datasets["trip_data"], calendar)
    datarl = datasets["relocation_trip_data"]
    dataorders = datasets["orders"]
    if not data.empty:
        try:
            print(f"Durchschnittliche Zeitersparnis: {round(sum(data['time_reduction'] / 60 / 24 / 7 / 2000), 2)}")
            print(f"Anzahl Orders pro Tag: {len(data) / 7}")
            print(f"Prozentualer Anteil Combirouten: {round(sum(data['combi_route'] / len(data)), 2)}")
            print(f"Durschnittliche Routenlänge: {round(sum(data['total_vehicle_distance'] / len(data)), 2)}")
            print(f"Anzahl der Routen: {len(data)}")

            gesamte_zeitersparnis = round(sum(data["time_reduction"] / 60), 2)
            print(f"Gesame Zeitersparnis in Minute: {gesamte_zeitersparnis}")
            print(f"Durchschnittliche Zeitersparnis pro Minute pro Order: {gesamte_zeitersparnis / len(dataorders)}")
            print(f"Prozentualer Anteil Orders: {len(data) / len(dataorders)}")

            print(f"Anzahl an relocation: {len(datarl)}")
            print(f"Durchschnittliche Entfernung relocation: {round(sum(datarl['distance'] / len(datarl)), 2)}")
            print(60 * "=")
            print("\n")
        except KeyError as e:
            print(f"Missing expected column in trip_data: {e}")
    else:
        print("No test trip data available for metrics calculation.")



