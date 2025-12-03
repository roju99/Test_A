import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd
import numpy as np
from shapely.wkt import loads
from geopy.distance import geodesic
import matplotlib.pyplot as plt
import seaborn as sns
import os
import datetime
import re
from datetime import datetime


def visualize_trip_data(scenario_type="combined"):
    """
    Visualize trip data for different scenarios.
    
    Args:
        scenario_type (str): Type of scenario to visualize. Options:
            - "combined": General combined data (default)
            - "general": General scenario data
            - "time_of_day": Time of day specific data
            - "weekday_weekend": Weekday/weekend specific data
    """
    
    tripdata_path = "code/data_output"
    orders_path = "code/data/yellow_cab"  # Pfad zu den orders-Dateien

    # Define file patterns based on scenario type
    file_patterns = {
        "combined": "tripdata",  # Default pattern
        "general": "tripdata_general_",
        "time_of_day": "tripdata_time_of_day_",
        "weekday_weekend": "tripdata_weekday_weekend_"
    }
    
    pattern = file_patterns.get(scenario_type, "tripdata")
    
    # Liste alle Dateien im Verzeichnis auf
    tripdata_files = [
        f
        for f in os.listdir(tripdata_path)
        if f.endswith(".csv") and f.startswith(pattern)
    ]
    
    if not tripdata_files:
        print(f"No tripdata files found for scenario type: {scenario_type}")
        print(f"Looking for files starting with: {pattern}")
        return
    
    orders_files = [
        f for f in os.listdir(orders_path) if f.startswith("orders_2015_07")
    ]

    # Extrahieren Sie die Daten aus den Dateinamen der tripdata-Dateien und sortieren Sie sie
    dates = []
    for f in tripdata_files:
        date_match = re.search(r"(\d{4}-\d{2}-\d{2})", f)
        if date_match:
            dates.append(date_match.group(1))
    
    if not dates:
        print(f"No valid dates found in tripdata files for scenario: {scenario_type}")
        return
        
    dates = list(set(dates))  # Remove duplicates
    dates.sort(key=lambda date: datetime.strptime(date, "%Y-%m-%d"))

    # Initialisieren Sie Listen für die Diagrammdaten
    routes_per_day = []
    total_time_reduction = []
    average_time_reduction_per_day = []
    average_occupied_drivers = []
    total_time_reduction_per_car_in_minutes = []
    average_route_length = {
        "driver_to_pickup_distance_km": [],
        "pickup_to_dropoff_distance_km": [],
    }
    average_combi_route_length = {
        "driver_to_pickup_distance_km": [],
        "pickup_to_dropoff_distance_km": [],
        "dropoff_to_destination_distance_km": [],
        "driver_to_dropoff_distance_km": [],
    }
    valid_dates = []  # Track dates that have valid data

    # Berechnen Sie die Daten für alle Diagramme
    for date in dates:
        workload_file_name = f"workload{date}.csv"
        workload_file_path = os.path.join(tripdata_path, workload_file_name)
        if os.path.exists(workload_file_path):
            try:
                workload_data = pd.read_csv(workload_file_path)
                if not workload_data.empty:
                    average_occupied_drivers.append(
                        workload_data["num_of_occupied_driver"].mean()
                    )
                else:
                    average_occupied_drivers.append(0)
            except Exception as e:
                print(f"Error reading workload file for {date}: {e}")
                average_occupied_drivers.append(0)
        else:
            average_occupied_drivers.append(0)

    taxi_zones_file_path = "code/data/taxi_zones.csv"
    if not os.path.exists(taxi_zones_file_path):
        print(f"Taxi zones file not found: {taxi_zones_file_path}")
        return
        
    taxi_zones = pd.read_csv(taxi_zones_file_path)
    # Convert polygon strings to shapely polygon objects
    taxi_zones["polygon"] = taxi_zones["the_geom"].apply(loads)
    # Calculate the latitude and longitude of the center for each zone
    taxi_zones["center"] = taxi_zones["polygon"].apply(
        lambda p: (p.centroid.y, p.centroid.x)
    )
    # Create a dictionary to map zone IDs to their center latitude and longitude
    zone_centers = dict(zip(taxi_zones["LocationID"], taxi_zones["center"]))

    # Define a function to calculate the distance between two zones in kilometers
    def calculate_distance_km(zone1_id, zone2_id):
        if zone1_id in zone_centers and zone2_id in zone_centers:
            # Use geodesic from geopy to calculate the distance
            return geodesic(zone_centers[zone1_id], zone_centers[zone2_id]).kilometers
        else:
            print(f"Warning: Zone {zone1_id} or {zone2_id} not found")
            return 0

    for date in dates:
        # Tripdata-Daten
        tripdata_file_name = f"{pattern}{date}.csv"
        tripdata_file_path = os.path.join(tripdata_path, tripdata_file_name)
        
        if os.path.exists(tripdata_file_path):
            try:
                tripdata = pd.read_csv(tripdata_file_path)
                
                if tripdata.empty:
                    print(f"Warning: Empty tripdata file for {date}")
                    continue
                    
                valid_dates.append(date)
                routes_per_day.append(len(tripdata))
                total_time_reduction.append(tripdata["time_reduction"].sum())
                
                # Calculate distances for each trip in the dataset
                tripdata["driver_to_pickup_distance_km"] = tripdata.apply(
                    lambda x: calculate_distance_km(
                        x["driver_start_zone_id"], x["passenger_pickup_zone_id"]
                    ),
                    axis=1,
                )
                tripdata["pickup_to_dropoff_distance_km"] = tripdata.apply(
                    lambda x: calculate_distance_km(
                        x["passenger_pickup_zone_id"], x["passenger_dropoff_zone_id"]
                    ),
                    axis=1,
                )
                tripdata["dropoff_to_destination_distance_km"] = tripdata.apply(
                    lambda x: calculate_distance_km(
                        x["passenger_dropoff_zone_id"], x["destination_id"]
                    ),
                    axis=1,
                )
                
                # Filter for routes with valid combi_route data
                combi_routes = tripdata[tripdata["combi_route"] == True]
                
                if not combi_routes.empty:
                    average_route_length["driver_to_pickup_distance_km"].append(
                        combi_routes["driver_to_pickup_distance_km"].mean()
                    )
                    average_route_length["pickup_to_dropoff_distance_km"].append(
                        combi_routes["pickup_to_dropoff_distance_km"].mean()
                    )
                    
                    average_combi_route_length["driver_to_pickup_distance_km"].append(
                        combi_routes["driver_to_pickup_distance_km"].mean()
                    )
                    average_combi_route_length["pickup_to_dropoff_distance_km"].append(
                        combi_routes["pickup_to_dropoff_distance_km"].mean()
                    )
                    average_combi_route_length["driver_to_dropoff_distance_km"].append(
                        average_combi_route_length["driver_to_pickup_distance_km"][-1]
                        + average_combi_route_length["pickup_to_dropoff_distance_km"][-1]
                    )
                    average_combi_route_length["dropoff_to_destination_distance_km"].append(
                        combi_routes["dropoff_to_destination_distance_km"].mean()
                    )
                else:
                    # Add zeros if no combi routes found
                    average_route_length["driver_to_pickup_distance_km"].append(0)
                    average_route_length["pickup_to_dropoff_distance_km"].append(0)
                    average_combi_route_length["driver_to_pickup_distance_km"].append(0)
                    average_combi_route_length["pickup_to_dropoff_distance_km"].append(0)
                    average_combi_route_length["driver_to_dropoff_distance_km"].append(0)
                    average_combi_route_length["dropoff_to_destination_distance_km"].append(0)

            except Exception as e:
                print(f"Error processing tripdata file for {date}: {e}")
                continue

    # Update dates to only include valid ones
    dates = valid_dates
    
    if not dates:
        print(f"No valid data found for scenario type: {scenario_type}")
        return

    # Orders-Daten processing
    i = 0
    for date in dates:
        orders_file_name = f"orders_{date}.csv"
        orders_file_path = os.path.join(orders_path, orders_file_name)
        if os.path.exists(orders_file_path):
            try:
                orders = pd.read_csv(orders_file_path)
                num_orders = len(orders)
                if i < len(total_time_reduction) and num_orders > 0:
                    average_time_reduction_per_day.append(
                        total_time_reduction[i] / num_orders
                    )
                else:
                    average_time_reduction_per_day.append(0)
            except Exception as e:
                print(f"Error reading orders file for {date}: {e}")
                average_time_reduction_per_day.append(0)
        else:
            average_time_reduction_per_day.append(0)
        i += 1

    for total_time in total_time_reduction:
        # Teile die Gesamtzeitersparnis durch 100 (für die Anzahl der Autos) und dann durch 60 (für Minuten)
        if not pd.isna(total_time) and total_time != 0:
            time_per_car_in_minutes = (total_time / 100) / 60 / 24
        else:
            time_per_car_in_minutes = 0
        total_time_reduction_per_car_in_minutes.append(time_per_car_in_minutes)

    # Only proceed if we have data
    if not dates or len(dates) == 0:
        print(f"No data to visualize for scenario: {scenario_type}")
        return

    # Erstellen Sie eine Figur mit vier Subplots
    fig, axs = plt.subplots(2, 3, figsize=(15, 12))
    ax1, ax2, ax3, ax4, ax5, ax6 = axs.flatten()

    # Ensure all arrays have the same length as dates
    min_length = len(dates)
    average_occupied_drivers = average_occupied_drivers[:min_length]
    routes_per_day = routes_per_day[:min_length]
    total_time_reduction_per_car_in_minutes = total_time_reduction_per_car_in_minutes[:min_length]
    average_time_reduction_per_day = average_time_reduction_per_day[:min_length]

    # Erster Plot: Anzahl der Routen pro Tag
    if len(average_occupied_drivers) > 0:
        ax1.bar(dates, average_occupied_drivers, color="blue")
        ax1.set_xlabel("Datum")
        ax1.set_ylabel("Durchschnittlich besetzte Fahrer")
        ax1.set_title("Durchschnittlich besetzte Fahrer pro Tag")
        ax1.set_xticklabels(dates, rotation=45)
        ax1.set_ylim(0, 100)

    # Zweiter Plot: Summierte Zeitersparnis pro Tag
    if len(routes_per_day) > 0:
        ax2.bar(dates, routes_per_day, color="blue")
        ax2.set_xlabel("Datum")
        ax2.set_ylabel("Anzahl der Routen")
        ax2.set_title("Anzahl der Routen pro Tag")
        ax2.set_xticklabels(dates, rotation=45)

    if len(total_time_reduction_per_car_in_minutes) > 0:
        ax3.bar(dates, total_time_reduction_per_car_in_minutes, color="red")
        ax3.set_xlabel("Datum")
        ax3.set_ylabel("Zeitersparnis pro Auto (Minuten)")
        ax3.set_title("Summierte Zeitersparnis pro Stunde pro Auto (Minuten)")
        ax3.set_xticklabels(dates, rotation=45)

    # Vierter Plot: Hier fügen Sie Ihren Code für den vierten Plot ein
    if len(average_time_reduction_per_day) > 0:
        ax4.bar(dates, average_time_reduction_per_day, color="orange")
        ax4.set_xlabel("Datum")
        ax4.set_ylabel("Durchschnittliche Zeitersparnis pro Order pro Tag")
        ax4.set_title("Durchschnittliche Zeitersparnis pro Order pro Tag")
        ax4.set_xticklabels(dates, rotation=45)

    # Combined plots only if we have route data
    if len(average_route_length["driver_to_pickup_distance_km"]) > 0:
        ax5.bar(
            dates,
            average_route_length["driver_to_pickup_distance_km"],
            color="#90EE90",
            label="Fahrerposition bis Abholpunkt",
        )
        ax5.bar(
            dates,
            average_route_length["pickup_to_dropoff_distance_km"],
            color="green",
            alpha=0.6,
            label="Abholpunkt bis Ziel",
            bottom=average_route_length["driver_to_pickup_distance_km"],
        )
        ax5.set_xlabel("Datum")
        ax5.set_ylabel("Durchschnittliche Tripdistanzen pro Tag in km")
        ax5.set_title("Durchschnittliche Tripdistanzen pro Tag für Direktrouten")
        ax5.set_xticklabels(dates, rotation=45)
        ax5.legend()

    if len(average_combi_route_length["driver_to_pickup_distance_km"]) > 0:
        ax6.bar(
            dates,
            average_combi_route_length["driver_to_pickup_distance_km"],
            color="#90EE90",
            label="Fahrerposition bis Abholpunkt",
        )
        ax6.bar(
            dates,
            average_combi_route_length["pickup_to_dropoff_distance_km"],
            color="green",
            label="Abholpunkt bis Station",
            bottom=average_combi_route_length["driver_to_pickup_distance_km"],
        )
        ax6.bar(
            dates,
            average_combi_route_length["dropoff_to_destination_distance_km"],
            color="#006400",
            label="Station bis Ziel",
            bottom=average_combi_route_length["driver_to_dropoff_distance_km"],
        )
        ax6.set_xlabel("Datum")
        ax6.set_ylabel("Durchschnittliche Tripdistanzen pro Tag in km")
        ax6.set_title("Durchschnittliche Tripdistanzen pro Tag für Kombinationsrouten")
        ax6.set_xticklabels(dates, rotation=45)
        ax6.legend()

    # Add scenario type to the main title
    fig.suptitle(f'Trip Data Visualization - {scenario_type.replace("_", " ").title()} Scenario', 
                 fontsize=16, y=0.98)

    # Zeige die Figur an
    plt.tight_layout()

    # Calculate and print percentage of combined orders if data exists
    if len(dates) > 0 and len(total_time_reduction) > 0:
        prozentual_combined_orders = []
        for date in dates:
            tripdata_file_name = f"{pattern}{date}.csv"
            tripdata_file_path = os.path.join(tripdata_path, tripdata_file_name)
            if os.path.exists(tripdata_file_path):
                try:
                    tripdata = pd.read_csv(tripdata_file_path)
                    if not tripdata.empty and 'combi_route' in tripdata.columns:
                        prozentual_combined_orders.append(
                            tripdata["combi_route"].sum() / len(tripdata)
                        )
                except Exception as e:
                    print(f"Error calculating combined orders for {date}: {e}")

        if prozentual_combined_orders:
            print(f"Percentage of combined orders per day: {prozentual_combined_orders}")
            print(f"Average percentage of combined orders: {sum(prozentual_combined_orders) / len(prozentual_combined_orders):.2%}")

    plt.show()