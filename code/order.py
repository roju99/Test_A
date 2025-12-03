from __future__ import annotations
import csv
import random
from grid.grid import Grid
from interval.time import Time
from location.zone import Zone
from logger import LOGGER
from program.program_params import ProgramParams
from utils import IdProvider
from location.location import Location
import pandas as pd
import os, csv

ID_PROVIDER = IdProvider()


class Order:
    _orders_by_time = None

    # Resets the orders
    def reset() -> None:
        Order._orders_by_time = None

    def get_orders_by_time() -> dict[Time, list[Order]]:
        if Order._orders_by_time == None:
            Order._orders_by_time = {
                Time(hour, minute): [] for minute in range(60) for hour in range(24)
            }
            with open(ProgramParams.ORDERS_FILE_PATH(), mode="r") as file:
                reader = csv.DictReader(file)
                for i, row in enumerate(reader):
                    # Sample orders for quick testing - only process every Nth order
                    if i % 10 != 0:  # Use only 10% of orders
                        continue
                        
                    if i % 50000 == 0:
                        LOGGER.debug(f"Processed {(i // 50000)*50000} orders...")
                    # Extract hour and minute from the pickup datetime
                    hour = int(row["pickup_time"][0:2])
                    minute = int(row["pickup_time"][3:5])
                    # Create a tuple of Pickup and Dropoff Zone IDs
                    pu_zone_id = int(row["PULocationID"])
                    do_zone_id = int(row["DOLocationID"])
                    order = Order(
                        Time(hour, minute),
                        random.Random(i)
                        .choice(Grid.get_instance().cells_dict[pu_zone_id])
                        .center,
                        random.Random(i + 1)
                        .choice(Grid.get_instance().cells_dict[do_zone_id])
                        .center,
                        Grid.get_instance().zones_dict[pu_zone_id],
                    )
                    Order._orders_by_time[Time(hour, minute)].append(order)
        return Order._orders_by_time

    def __init__(
        self, dispatch_time: Time, start: Location, end: Location, zone: Zone
    ) -> None:
        self.id = ID_PROVIDER.get_id()
        self.dispatch_time = dispatch_time
        self.start = start
        self.end = end
        self.zone = zone
        # Initialized as not dispatched
        self.expires = None
        self.direct_connection = None

    def dispatch(self) -> None:
        self.expires = ProgramParams.ORDER_EXPIRY_DURATION

        # Init fastest connection with walking speed
        fastest_connection = (
            [],
            self.start.distance_to(self.end) / ProgramParams.WALKING_SPEED,
        )
        from public_transport.fastest_station_connection_network import (
            FastestStationConnectionNetwork,
        )

        fastest_connection_network = FastestStationConnectionNetwork.get_instance()

        # 1. Get the closest start and end station for each line
        from public_transport.station import Station

        origins: list[Station] = []
        destinations: list[Station] = []
        for line in fastest_connection_network.lines:
            origins.append(line.get_closest_station(self.start))
            destinations.append(line.get_closest_station(self.end))

        # 2. Find the most fastest connection without any autonomous on-demand services
        for origin in origins:
            for destination in destinations:
                if origin == destination:
                    continue
                connection = fastest_connection_network.get_fastest_connection(
                    origin, destination
                )
                walking_time = (
                    self.start.distance_to(origin.position)
                    + destination.position.distance_to(self.end)
                ) / ProgramParams.WALKING_SPEED
                # include entry, exit and waiting time
                other_time = (
                    2 * ProgramParams.PUBLIC_TRANSPORT_ENTRY_EXIT_TIME
                    + ProgramParams.PUBLIC_TRANSPORT_WAITING_TIME(self.dispatch_time)
                )
                total_additional_time = walking_time + other_time
                if fastest_connection[1] > total_additional_time + connection[1]:
                    fastest_connection = (
                        connection[0],
                        connection[1] + total_additional_time,
                    )
                    best_origin = origin                # Origin und Destination für Bus-Optimierung merken
                    best_destination = destination
                    best_access_walk_time = (
                    self.start.distance_to(origin.position) / ProgramParams.WALKING_SPEED
                    )               # Access walk time für Bus-Optimierung merken
                    best_egress_walk_time = (
                    destination.position.distance_to(self.end) / ProgramParams.WALKING_SPEED
                    )            # Egress walk time für Bus-Optimierung merken  
                    best_other_time = (
                    2 * ProgramParams.PUBLIC_TRANSPORT_ENTRY_EXIT_TIME
                    + ProgramParams.PUBLIC_TRANSPORT_WAITING_TIME(self.dispatch_time)
                    )               # Sonstige Zeiten für Bus-Optimierung merken
        

############### write Data in csv - begin ##########################
        # ... nach der Doppelschleife (NUR Meter, KEINE Division durch WALKING_SPEED!)
        if "best_origin" in locals() and "best_destination" in locals():
            walk_home_m = round(self.start.distance_to(best_origin.position), 1)
            walk_dest_m = round(best_destination.position.distance_to(self.end), 1)
        else:
            # Falls direkte Fußverbindung am schnellsten war, setze Station-Wege auf 0
            walk_home_m = 0.0
            walk_dest_m = 0.0

        direct_walk_m = round(self.start.distance_to(self.end), 1)

        # CSV schreiben
        out_dir = "code/data_output"
        out_path = f"{out_dir}/walking_segments.csv"
        os.makedirs(out_dir, exist_ok=True)

        row = {
            "order_id": self.id,
            "dispatch_time": str(self.dispatch_time),
            "walk_home_m": walk_home_m,
            "walk_dest_m": walk_dest_m,
            "direct_walk_m": direct_walk_m,
        }

        write_header = (not os.path.exists(out_path)) or os.path.getsize(out_path) == 0
        with open(out_path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=row.keys())
            if write_header:
                writer.writeheader()
            writer.writerow(row)
  ############### write Data in csv - end #############################
        # --- Metriken für Zusammenfassung (vor Bus-Optimierung) ---
        pre_bus_total = fastest_connection[1]
        pt_won_before_bus = 1 if fastest_connection[0] else 0  # 1=PT, 0=Fußweg
        used_bus_access = False
        used_bus_egress = False
        bus_only_used = False
        acc_best = None
        egr_best = None

        ############################################################
        #Hier gilt es die Busse einzufügen. 
        ############################################################
        ############################################################
        # Bus-Nachoptimierung:
        # - Wenn PT gewinnt: Bus für Access/Egress prüfen
        # - Wenn Fußweg gewinnt: Bus-only Start→Ziel prüfen
        ############################################################
        # Voraussetzungen:
        # - Bei PT-Sieger existieren: best_origin, best_destination,
        #   best_access_walk_time, best_egress_walk_time
        try:
            from public_transport.fastest_bus_connection_network import FastestBusConnectionNetwork
            bus_net = FastestBusConnectionNetwork.get_instance()
            R = getattr(ProgramParams, "BUS_LAST_MILE_RADIUS_M", ProgramParams.Max_Laufdistanz_for_Bus)  # max Laufdistanz pro Seite (m)

            def nearest_stop_within_radius(point):
                stop = bus_net._get_closest_stop(point)  # Meter-Distanz via distance_to()
                if stop is None:
                    return None, None
                d_m = point.distance_to(stop.position)
                return (stop, d_m) if d_m <= R else (None, d_m)

            # Gründe/Diagnose (für dispatch_summary.csv)
            bus_access_reason = ""
            bus_egress_reason = ""
            bus_only_reason = ""

            if pt_won_before_bus == 1 and "best_origin" in locals() and "best_destination" in locals():
                new_total = fastest_connection[1]

                # ACCESS: Home -> best_origin
                sA, dA = nearest_stop_within_radius(self.start)
                sB, dB = nearest_stop_within_radius(best_origin.position)
                if sA is None or sB is None:
                    bus_access_reason = "no_stop_in_radius"
                else:
                    try:
                        _, bus_t = bus_net.get_fastest_connection(sA, sB)  # Sekunden
                        t_acc = dA/ProgramParams.WALKING_SPEED + bus_t + dB/ProgramParams.WALKING_SPEED
                        if t_acc < best_access_walk_time:
                            new_total -= (best_access_walk_time - t_acc)
                            used_bus_access = True
                        else:
                            bus_access_reason = "bus_slower_than_walk"
                    except Exception:
                        bus_access_reason = "no_bus_path"

                # EGRESS: best_destination -> End
                sC, dC = nearest_stop_within_radius(best_destination.position)
                sD, dD = nearest_stop_within_radius(self.end)
                if sC is None or sD is None:
                    bus_egress_reason = "no_stop_in_radius"
                else:
                    try:
                        _, bus_t = bus_net.get_fastest_connection(sC, sD)
                        t_egr = dC/ProgramParams.WALKING_SPEED + bus_t + dD/ProgramParams.WALKING_SPEED
                        if t_egr < best_egress_walk_time:
                            new_total -= (best_egress_walk_time - t_egr)
                            used_bus_egress = True
                        else:
                            bus_egress_reason = "bus_slower_than_walk"
                    except Exception:
                        bus_egress_reason = "no_bus_path"

                if (used_bus_access or used_bus_egress) and new_total < fastest_connection[1]:
                    fastest_connection = (fastest_connection[0], new_total)

            else:
                # Fußweg-Sieger → Bus-only Start->End prüfen
                s1, d1 = nearest_stop_within_radius(self.start)
                s2, d2 = nearest_stop_within_radius(self.end)
                if s1 is None or s2 is None:
                    bus_only_reason = "no_stop_in_radius"
                else:
                    try:
                        _, bus_t = bus_net.get_fastest_connection(s1, s2)
                        t_total = d1/ProgramParams.WALKING_SPEED + bus_t + d2/ProgramParams.WALKING_SPEED
                        if t_total < fastest_connection[1]:
                            fastest_connection = ([], t_total)  # Pfad nicht relevant
                            bus_only_used = True
                        else:
                            bus_only_reason = "bus_slower_than_walk"
                    except Exception:
                        bus_only_reason = "no_bus_path"

        except Exception as e:
            LOGGER.warning(f"[BUS] error: {type(e).__name__}: {e}")

##################
        # --- Zusammenfassung in CSV schreiben ---
        out_dir2 = "code/data_output"
        out_path2 = f"{out_dir2}/dispatch_summary.csv"
        os.makedirs(out_dir2, exist_ok=True)

        final_total = fastest_connection[1]
        improvement_s = max(0.0, pre_bus_total - final_total)
        improvement_pct = (improvement_s / pre_bus_total * 100.0) if pre_bus_total > 0 else 0.0

        row2 = {
            "order_id": self.id,
            "dispatch_time": str(self.dispatch_time),
            "pt_won_before_bus": pt_won_before_bus,            # 1=PT, 0=Fußweg
            "used_bus_access": 1 if used_bus_access else 0,    # Home→Station
            "used_bus_egress": 1 if used_bus_egress else 0,    # Station→Ziel
            "bus_only_used": 1 if bus_only_used else 0,        # nur wenn Fußweg-Sieger
            "access_walk_m": round(self.start.distance_to(best_origin.position), 1) if "best_origin" in locals() else "",
            "egress_walk_m": round(best_destination.position.distance_to(self.end), 1) if "best_destination" in locals() else "",
            "acc_best_s": round(acc_best, 1) if acc_best is not None else "",
            "egr_best_s": round(egr_best, 1) if egr_best is not None else "",
            "pre_bus_total_s": round(pre_bus_total, 1),
            "final_total_s": round(final_total, 1),
            "improvement_pct": round(improvement_pct, 1),
            "bus_access_reason": bus_access_reason,
            "bus_egress_reason": bus_egress_reason,
            "bus_only_reason": bus_only_reason,

        }

        write_header2 = (not os.path.exists(out_path2)) or os.path.getsize(out_path2) == 0
        with open(out_path2, "a", newline="") as f2:
            w2 = csv.DictWriter(f2, fieldnames=row2.keys())
            if write_header2:
                w2.writeheader()
            w2.writerow(row2)


###############
        self.direct_connection: tuple[list[Station], float] = fastest_connection
