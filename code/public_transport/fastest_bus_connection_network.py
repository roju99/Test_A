from __future__ import annotations
import csv
from math import inf
from location.location import Location
from logger import LOGGER
from public_transport.station import Station

# Singleton class containing the global fastest bus connections
class FastestBusConnectionNetwork:
    _connection_network: FastestBusConnectionNetwork = None

    def get_instance():
        if FastestBusConnectionNetwork._connection_network is None:
            LOGGER.debug("Starting to create fastest BUS connection network")

            # Pfade optional aus ProgramParams, sonst Defaults
            try:
                from program.program_params import ProgramParams
                stops_csv_path = ProgramParams.BUS_STOPS_FILE_PATH()
                paths_csv_path = ProgramParams.BUS_SHORTEST_PATHS_FILE_PATH()
                walking_speed = ProgramParams.WALKING_SPEED
            except Exception:
                stops_csv_path = "code/data/bus_stops_continuous.csv"
                paths_csv_path = "code/data/shortest_paths_bus.csv"
                walking_speed = 1.4  # m/s Fallback

            # Bus-Stop-Katalog + Linienaufbau analog Subway
            line_id_to_stop_ids: dict[str, list[int]] = {}
            id_to_stop: dict[int, Station] = {}

            with open(stops_csv_path, mode="r") as file:
                reader = csv.DictReader(file)
                for row in reader:
                    line_id = row["line"]
                    stop_name = row["station_name"]
                    lat = float(row["LAT"])
                    lon = float(row["LONG"])
                    stop_id = int(row["ID"])  # interne eindeutige Netz-ID

                    if stop_id not in id_to_stop:
                        id_to_stop[stop_id] = Station(stop_id, Location(lat, lon), stop_name)
                    if line_id not in line_id_to_stop_ids:
                        line_id_to_stop_ids[line_id] = []
                    line_id_to_stop_ids[line_id].append(stop_id)

            from public_transport.line import Line
            lines = []
            for line_id in line_id_to_stop_ids:
                lines.append(Line([id_to_stop[sid] for sid in line_id_to_stop_ids[line_id]], line_id))
            stations = list(sorted(id_to_stop.values(), key=lambda x: x.id))

            # Station-zu-Station (Stop-zu-Stop) schnellste Verbindungen laden
            fastest_connections: list[tuple[int, int, list[Station], float]] = []
            with open(paths_csv_path, mode="r") as file:
                reader = csv.DictReader(file)
                for row in reader:
                    start_id = int(row["start_station"])
                    end_id = int(row["end_station"])
                    path_str, time_str = row["connection"].split(" -> ")
                    ids_str = path_str.strip("[]").strip()
                    id_list = []
                    if ids_str:
                        id_list = [int(x) for x in ids_str.split(", ")]
                    connections = [id_to_stop[i] for i in id_list if i in id_to_stop]
                    travel_time = float(time_str)
                    fastest_connections.append((start_id, end_id, connections, travel_time))

            FastestBusConnectionNetwork._connection_network = FastestBusConnectionNetwork(
                fastest_connections, stations, lines, walking_speed
            )
            LOGGER.debug("Finished to create fastest BUS connection network")

        return FastestBusConnectionNetwork._connection_network

    def __init__(
        self,
        fastest_connections: list[tuple[int, int, list[Station], float]],
        stations: list[Station],
        lines,
        walking_speed_mps: float,
    ) -> None:
        from public_transport.line import Line
        self.lines: Line = lines
        self.stations: list[Station] = stations
        self.walking_speed_mps: float = walking_speed_mps

        # identische Struktur wie Subway: (min_id,max_id) → (path_stations, time_sec)
        self.connection_network: dict[int, dict[int, tuple[list[Station], float]]] = {}
        for start_id, end_id, path_stations, time_sec in fastest_connections:
            a = start_id if start_id <= end_id else end_id
            b = end_id if start_id <= end_id else start_id
            if a not in self.connection_network:
                self.connection_network[a] = {}
            self.connection_network[a][b] = (path_stations, time_sec)

    # identische Signatur wie Subway-Variante
    # Returns: tuple[List of stations, transit time]
    def get_fastest_connection(self, start: Station, end: Station) -> tuple[list[Station], float]:
        a = start.id if start.id <= end.id else end.id
        b = end.id if start.id <= end.id else start.id
        return self.connection_network[a][b]

    # Zusatz (für Order.dispatch): Punkt → Punkt über Bus+Fuß (ohne Warte-/Entry/Exit-Penalties)
    # Rückgabe: (gesamtzeit_sek, pfad_stations) oder (None, None) falls keine Busverbindung gefunden
    def get_fastest_time_between_points(self, start_point: Location, end_point: Location) -> tuple[float | None, list[Station] | None]:
        # Nächstgelegene Bus-Stops global (nicht pro Linie)
        start_stop = self._get_closest_stop(start_point)
        end_stop = self._get_closest_stop(end_point)
        if start_stop is None or end_stop is None:
            return (None, None)

        # Gehzeiten zu/von den Stops
        access_time = start_point.distance_to(start_stop.position) / self.walking_speed_mps
        egress_time = end_point.distance_to(end_stop.position) / self.walking_speed_mps

        # Buszeit zwischen den Stops (falls vorhanden)
        try:
            path_stations, bus_time = self.get_fastest_connection(start_stop, end_stop)
        except Exception:
            return (None, None)

        total = access_time + bus_time + egress_time
        return (total, path_stations)

    # intern: nächster Stop zu Koordinate
    def _get_closest_stop(self, location: Location) -> Station | None:
        best = None
        best_d = inf
        for s in self.stations:
            d = s.position.distance_to(location)
            if d < best_d:
                best = s
                best_d = d
        return best
