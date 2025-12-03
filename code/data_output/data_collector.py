import csv
import os
from interval.time import Time
from order import Order
from location.location import Location
from location.zone import Zone
from program.program_params import ProgramParams


class DataCollector:
    # [(total_seconds, num_of_occupied_driver)]
    workload = []

    # [(total_seconds, start_zone_id, end_zone_id, distance)]
    relocation_trip_data = []

    # [(total_seconds, id, status, lat, lon)]
    # Will be saved each hour
    driver_data = []

    # [(total_seconds, quota_of_unserved_orders, num_of_served_orders)]
    orders_data = []
    orders_dataa = []


    # [(total_seconds, quota_of_saved_time_for_all_served_orders)]
    time_reduction_quota = []

    zone_id_list = []
    # [(total_seconds, driver_start_zone_id, passenger_pickup_zone_id, passenger_dropoff_zone_id, destination_id, vehicle_trip_time, time_reduction, combi_route, total_vehicle_distance)]
    trip_data = []

    def append_workload(current_time: Time, num_of_occupied_driver: int):
        DataCollector.workload.append(
            (current_time.to_total_seconds(), num_of_occupied_driver)
        )

    def append_relocation_trip_data(current_time: Time, start_zone: Zone, end_zone: Zone, distance: int):
        DataCollector.relocation_trip_data.append(
            (current_time.to_total_seconds(), start_zone.id, end_zone.id, distance)
        )

    def append_driver_data(
        current_time: Time, id: int, status: str, position: Location
    ):
        DataCollector.driver_data.append(
            (current_time.to_total_seconds(), id, status, position.lat, position.lon)
        )

    def append_orders_data(
        current_time: Time, quota_of_unserved_orders: float, num_of_served_orders: int
    ):
        DataCollector.orders_data.append(
            (
                current_time.to_total_seconds(),
                quota_of_unserved_orders,
                num_of_served_orders,
            )
        )


    def append_orders_dataa(
        current_time: Time, order: Order, destination_vehicle: Location, destination_time:float):
        DataCollector.orders_dataa.append(
            (
                current_time.to_total_seconds(),
                order.start.lat,
                order.start.lon,
                order.end.lat ,
                order.end.lon,
                destination_vehicle.lat,
                destination_vehicle.lon , 
                destination_time
                
            )
        )

    def append_time_reduction_quota(
        current_time: Time, quota_of_saved_time_for_all_served_orders: float
    ):
        DataCollector.time_reduction_quota.append(
            (current_time.to_total_seconds(), quota_of_saved_time_for_all_served_orders)
        )

    def append_zone_id(current_time: Time, zone_id: int):
        DataCollector.zone_id_list.append(
            (current_time.to_total_seconds(), zone_id)
        )

    def append_trip(
        current_time: Time,
        driver_zone: Zone,
        passenger_pu_zone: Zone,
        passenger_do_zone: Zone,
        destination_zone: Zone,
        total_vehicle_time: int,
        time_reduction: int,
        combi_route: bool,
        total_vehicle_distance: int
    ):
        DataCollector.trip_data.append(
            (
                current_time.to_total_seconds(),
                driver_zone.id,
                passenger_pu_zone.id,
                passenger_do_zone.id,
                destination_zone.id,
                total_vehicle_time,
                time_reduction,
                combi_route,
                total_vehicle_distance
            )
        )

    def export_all_data():
        day_type = ProgramParams.DAY_TYPE_STRING()
        date_str = ProgramParams.SIMULATION_DATE.strftime('%Y-%m-%d')
        
        # Ensure output dir exists
        out_dir = ProgramParams.OUTPUT_DIR()
        os.makedirs(out_dir, exist_ok=True)

        # Export workload data with day type
        csv_file_path = f"{out_dir}/workload_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(["total_seconds", "num_of_occupied_driver"])
            for w in DataCollector.workload:
                writer.writerow([w[0], w[1]])
    
        # Export relocation trip data with day type
        csv_file_path = f"{out_dir}/relocation_trip_data_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(["total_seconds", "start_zone_id", "end_zone_id", "distance"])
            for w in DataCollector.relocation_trip_data:
                writer.writerow([w[0], w[1], w[2], w[3]])
    
        # Export driver data with day type
        csv_file_path = f"{out_dir}/driverdata_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(["total_seconds", "id", "status", "lat", "lon"])
            for w in DataCollector.driver_data:
                writer.writerow([w[0], w[1], w[2], w[3], w[4]])
    
        # Export orders data with day type
        csv_file_path = f"{out_dir}/ordersdata_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(
                ["total_seconds", "quota_of_unserved_orders", "num_of_served_orders"]
            )
            for w in DataCollector.orders_data:
                writer.writerow([w[0], w[1], w[2]])
    
        # Export orders_dataa (keep original filename or add day type if needed)
        csv_file_path = f"{out_dir}/orders_dataa_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(["total_seconds", "start_lat", "start_lon","end_lat","end_lon" , "veh_des_lat", "veh_des_lon","veh_time"])
            for w in DataCollector.orders_dataa:
                writer.writerow([w[0], w[1], w[2],w[3],w[4],w[5],w[6],w[7]])
        
        # Export time reduction data with day type
        csv_file_path = f"{out_dir}/time_reduction_quota_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(
                ["total_seconds", "quota_of_saved_time_for_all_served_orders"]
            )
            for w in DataCollector.time_reduction_quota:
                writer.writerow([w[0], w[1]])
    
        # Export cell id data with day type
        csv_file_path = f"{out_dir}/cell_id_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(["total_seconds", "cell_id"])
            for w in DataCollector.zone_id_list:
                writer.writerow([w[0], w[1]])
    
        # Export trip data with day type - THIS IS THE IMPORTANT ONE FOR YOUR ANALYSIS
        csv_file_path = f"{out_dir}/tripdata_{date_str}_{day_type}.csv"
        with open(csv_file_path, mode="w") as file:
            writer = csv.writer(file)
            writer.writerow(
                [
                    "total_seconds",
                    "driver_start_zone_id",
                    "passenger_pickup_zone_id",
                    "passenger_dropoff_zone_id",
                    "destination_id",
                    "vehicle_trip_time",
                    "time_reduction",
                    "combi_route",
                    "total_vehicle_distance"
                ]
            )
            for w in DataCollector.trip_data:
                writer.writerow([w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7], w[8]])  
    def clear():
        DataCollector.driver_data.clear()
        DataCollector.orders_data.clear()
        DataCollector.relocation_trip_data.clear()
        DataCollector.workload.clear()
        DataCollector.trip_data.clear()
        DataCollector.time_reduction_quota.clear()
        DataCollector.orders_dataa.clear()
        DataCollector.zone_id_list.clear()