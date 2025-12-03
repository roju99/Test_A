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
        R = getattr(ProgramParams, "SUBWAY_STATION_MAX_RADIUS_M", 500)  # Meter

        for line in fastest_connection_network.lines:
            o = line.get_closest_station(self.start)
            if o is not None and o.position.distance_to(self.start) <= R:
                origins.append(o)

            d = line.get_closest_station(self.end)
            if d is not None and d.position.distance_to(self.end) <= R:
                destinations.append(d)


        # 2. Find the most fastest connection without any autonomous on-demand services
        for origin in origins:
            for destination in destinations:
                if origin == destination:
                    continue
                connection = fastest_connection_network.get_fastest_connection(origin, destination)

                # --- NEU (nah am Original): Access/Egress mit Bus prüfen + Debug >3km ---
                access_dist_m = self.start.distance_to(origin.position)
                egress_dist_m = destination.position.distance_to(self.end)

                # Hier muss fallback eingeführt werden. 
                if access_dist_m > 3000:
                    LOGGER.debug(f"[ACCESS>3km] order={self.id} Home→U-Bahn {access_dist_m:.0f} m (Fallback später)")
                if egress_dist_m > 3000:
                    LOGGER.debug(f"[EGRESS>3km] order={self.id} U-Bahn→Ziel {egress_dist_m:.0f} m (Fallback später)")

                access_time = access_dist_m / ProgramParams.WALKING_SPEED
                egress_time = egress_dist_m / ProgramParams.WALKING_SPEED

                # optional: Busnetz (falls vorhanden) – sonst bleibt Fußweg
                try:
                    from public_transport.fastest_bus_connection_network import FastestBusConnectionNetwork
                    bus_net = FastestBusConnectionNetwork.get_instance()
                    R = ProgramParams.BUS_LAST_MILE_RADIUS_M  # z.B. 500

                    # ---- ACCESS: Home ↔ origin ----
                    acc_best = None
                    A = bus_net.stops_within_radius(self.start, R)
                    B = bus_net.stops_within_radius(origin.position, R)
                    A_sel = bus_net.closest_by_line_dir(A, self.start)            # dict[(line,dir)]->Station
                    B_sel = bus_net.closest_by_line_dir(B, origin.position)
                    for a in A_sel.values():
                        for b in B_sel.values():
                            try:
                                _, bus_t = bus_net.get_fastest_connection(a, b)
                            except KeyError:
                                continue
                            t = ( self.start.distance_to(a.position) / ProgramParams.WALKING_SPEED
                                + bus_t
                                + origin.position.distance_to(b.position) / ProgramParams.WALKING_SPEED )
                            acc_best = t if acc_best is None or t < acc_best else acc_best
                    if acc_best is not None:
                        access_time = min(access_time, acc_best)

                    # ---- EGRESS: destination ↔ Ziel ----
                    egr_best = None
                    A = bus_net.stops_within_radius(destination.position, R)
                    B = bus_net.stops_within_radius(self.end, R)
                    A_sel = bus_net.closest_by_line_dir(A, destination.position)
                    B_sel = bus_net.closest_by_line_dir(B, self.end)
                    for a in A_sel.values():
                        for b in B_sel.values():
                            try:
                                _, bus_t = bus_net.get_fastest_connection(a, b)
                            except KeyError:
                                continue
                            t = ( destination.position.distance_to(a.position) / ProgramParams.WALKING_SPEED
                                + bus_t
                                + self.end.distance_to(b.position) / ProgramParams.WALKING_SPEED )
                            egr_best = t if egr_best is None or t < egr_best else egr_best
                    if egr_best is not None:
                        egress_time = min(egress_time, egr_best)
                except Exception:
                    pass


                # --- ENDE NEU ---

                walking_time = access_time + egress_time  # Name bleibt gleich (API stabil)

                # include entry, exit and waiting time
                other_time = (
                    2 * ProgramParams.PUBLIC_TRANSPORT_ENTRY_EXIT_TIME
                    + ProgramParams.PUBLIC_TRANSPORT_WAITING_TIME(self.dispatch_time)
                )
                total_additional_time = walking_time + other_time

                if fastest_connection[1] > total_additional_time + connection[1]:
                    fastest_connection = (connection[0], connection[1] + total_additional_time)

        self.direct_connection: tuple[list[Station], float] = fastest_connection
