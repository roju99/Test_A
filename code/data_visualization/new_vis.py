from statistics import mean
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
from scipy.stats import linregress
from scipy import stats

def compare_time_savings_scenarios_100():
    """
    Compare time savings across different scenarios for 100 vehicles
    """
    anzahl_autos = 100
    base_path = "code/data_output"
    
    # Define scenarios to compare
    scenarios = {
        "combined": "tripdata_",
        "general": "tripdata_general_",
        "time_of_day": "tripdata_time_of_day_",
        "weekday_weekend": "tripdata_weekday_weekend_"
    }
    
    time_savings = {scenario: {} for scenario in scenarios.keys()}

    # Process each scenario
    for scenario_name, file_pattern in scenarios.items():
        # Get all files for this scenario
        scenario_files = [
            f for f in os.listdir(base_path)
            if f.endswith(".csv") and f.startswith(file_pattern)
        ]
        
        for file_name in scenario_files:
            # Extract date from filename
            date_match = re.search(r"(\d{4}-\d{2}-\d{2})", file_name)
            if date_match:
                date = date_match.group(1)
                file_path = os.path.join(base_path, file_name)
                
                try:
                    df = pd.read_csv(file_path)
                    if "time_reduction" in df.columns and not df.empty:
                        total_time_reduction_seconds = df["time_reduction"].sum()
                        avg_time_savings_per_hour_per_car = (
                            total_time_reduction_seconds / 60 / 24
                        ) / anzahl_autos
                        time_savings[scenario_name][date] = avg_time_savings_per_hour_per_car
                except Exception as e:
                    print(f"Error processing {file_name}: {e}")
                    continue

    # Prepare data for visualization
    all_dates = set()
    for scenario_data in time_savings.values():
        all_dates.update(scenario_data.keys())
    
    dates = sorted(list(all_dates))
    
    if not dates:
        print("No valid dates found for any scenario")
        return
    
    # Prepare savings data for each scenario
    scenario_savings = {}
    for scenario_name in scenarios.keys():
        scenario_savings[scenario_name] = [
            time_savings[scenario_name].get(date, 0) for date in dates
        ]

    # Use every second day for better visualization
    dates_every_second_day = dates[::2]
    x_every_second_day = np.arange(len(dates_every_second_day))
    
    # Prepare scenario data for every second day
    scenario_savings_filtered = {}
    for scenario_name in scenarios.keys():
        scenario_savings_filtered[scenario_name] = scenario_savings[scenario_name][::2]

    # Visualization
    plt.figure(figsize=(12, 8))
    
    # Define colors for each scenario
    colors = {
        "combined": "mediumseagreen",
        "general": "sienna", 
        "time_of_day": "goldenrod",
        "weekday_weekend": "cornflowerblue"
    }
    
    # Define labels for better presentation
    labels = {
        "combined": "Combined",
        "general": "General",
        "time_of_day": "Time of Day",
        "weekday_weekend": "Weekday/Weekend"
    }
    
    # Create bars with offset
    bar_width = 0.2
    offsets = [-1.5, -0.5, 0.5, 1.5]
    
    for i, (scenario_name, offset) in enumerate(zip(scenarios.keys(), offsets)):
        plt.bar(
            x_every_second_day + offset * bar_width, 
            scenario_savings_filtered[scenario_name], 
            width=bar_width, 
            label=labels[scenario_name], 
            color=colors[scenario_name]
        )
    
    plt.ylim([0, 200])
    plt.tick_params(axis='y', labelsize='large')
    plt.tick_params(axis='x', labelsize='large')
    plt.xlabel("Date", size=15)
    plt.ylabel("Time saving (minutes)", size=15)
    plt.title("Time Savings Comparison Across Scenarios - 100 Vehicles", size=15, pad=20)
    plt.xticks(x_every_second_day, dates_every_second_day, rotation=45)
    plt.legend(fontsize="large", loc="upper left")
    plt.tight_layout()
    
    # Create directory if it doesn't exist and save the plot
    output_dir = "code/data_output/plots"
    os.makedirs(output_dir, exist_ok=True)
    plt.savefig(f"{output_dir}/compare_scenarios_time_savings_100.png", dpi=300, bbox_inches='tight')
    plt.show()


def compare_time_savings_scenarios_by_date():
    """
    Compare time savings for different scenarios across all available dates
    """
    base_path = "code/data_output"
    
    # Define scenarios to compare
    scenarios = {
        "combined": "tripdata_",
        "general": "tripdata_general_", 
        "time_of_day": "tripdata_time_of_day_",
        "weekday_weekend": "tripdata_weekday_weekend_"
    }
    
    # Assume a standard number of vehicles (adjust as needed)
    anzahl_autos = 100  # You can make this a parameter
    
    time_savings = {scenario: {} for scenario in scenarios.keys()}

    # Process each scenario
    for scenario_name, file_pattern in scenarios.items():
        # Get all files for this scenario
        scenario_files = [
            f for f in os.listdir(base_path)
            if f.endswith(".csv") and f.startswith(file_pattern)
        ]
        
        for file_name in scenario_files:
            # Extract date from filename
            date_match = re.search(r"(\d{4}-\d{2}-\d{2})", file_name)
            if date_match:
                date = date_match.group(1)
                file_path = os.path.join(base_path, file_name)
                
                try:
                    df = pd.read_csv(file_path)
                    if "time_reduction" in df.columns and not df.empty:
                        total_time_reduction_seconds = df["time_reduction"].sum()
                        avg_time_savings_per_hour_per_car = (
                            total_time_reduction_seconds / 60 / 24
                        ) / anzahl_autos
                        time_savings[scenario_name][date] = avg_time_savings_per_hour_per_car
                except Exception as e:
                    print(f"Error processing {file_name}: {e}")
                    continue

    # Find common dates across all scenarios
    common_dates = None
    for scenario_data in time_savings.values():
        scenario_dates = set(scenario_data.keys())
        if common_dates is None:
            common_dates = scenario_dates
        else:
            common_dates = common_dates.intersection(scenario_dates)
    
    if not common_dates:
        print("No common dates found across all scenarios")
        return
    
    dates = sorted(list(common_dates))
    
    # Prepare savings data for each scenario
    scenario_savings = {}
    for scenario_name in scenarios.keys():
        scenario_savings[scenario_name] = [
            time_savings[scenario_name].get(date, 0) for date in dates
        ]

    # Visualization - Box plot comparison
    plt.figure(figsize=(10, 6))
    
    # Prepare data for box plot
    data_for_boxplot = []
    labels_for_boxplot = []
    
    scenario_labels = {
        "combined": "Combined",
        "general": "General", 
        "time_of_day": "Time of Day",
        "weekday_weekend": "Weekday/Weekend"
    }
    
    for scenario_name in scenarios.keys():
        data_for_boxplot.append(scenario_savings[scenario_name])
        labels_for_boxplot.append(scenario_labels[scenario_name])
    
    plt.boxplot(data_for_boxplot, labels=labels_for_boxplot)
    plt.ylabel("Time saving (minutes)", size=12)
    plt.xlabel("Scenario", size=12)
    plt.title("Time Savings Distribution Across Scenarios", size=14, pad=20)
    plt.xticks(rotation=45)
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    
    # Create directory if it doesn't exist and save the plot
    output_dir = "code/data_output/plots"
    os.makedirs(output_dir, exist_ok=True)
    plt.savefig(f"{output_dir}/scenarios_time_savings_boxplot.png", dpi=300, bbox_inches='tight')
    plt.show()
    
    # Print summary statistics
    print("\nSummary Statistics:")
    print("-" * 50)
    for scenario_name in scenarios.keys():
        data = scenario_savings[scenario_name]
        print(f"{scenario_labels[scenario_name]}:")
        print(f"  Mean: {np.mean(data):.2f} minutes")
        print(f"  Median: {np.median(data):.2f} minutes") 
        print(f"  Std Dev: {np.std(data):.2f} minutes")
        print(f"  Min: {np.min(data):.2f} minutes")
        print(f"  Max: {np.max(data):.2f} minutes")
        print()


# Execute the functions
if __name__ == "__main__":
    compare_time_savings_scenarios_100()
    compare_time_savings_scenarios_by_date()