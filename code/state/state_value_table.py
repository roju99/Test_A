from __future__ import annotations
import csv
import os
import itertools
from grid.grid import Grid
from grid.grid_cell import GridCell
from location.location import Location
from interval.time_series import GridInterval, TimeSeries, Time
from location.zone import Zone
from program.program_params import ProgramParams
from utils import IdProvider

ID_PROVIDER = IdProvider()

# Singleton class
class StateValueTable:
    _state_value_table: StateValueTable = None

    def get_state_value_table() -> StateValueTable:
        if StateValueTable._state_value_table == None:
            StateValueTable._state_value_table = StateValueTable(
                Grid.get_instance(),
                TimeSeries.get_instance(),
            )
        return StateValueTable._state_value_table

    @staticmethod
    def reset() -> None:
        """Reset the singleton so it is recreated with the current TimeSeries intervals.
        Must be called after changing ProgramParams.CURRENT_TRAINING_TIME_BUCKET and TimeSeries.reset().
        """
        StateValueTable._state_value_table = None

    def __init__(self, grid: Grid, time_series: TimeSeries) -> None:
        self.value_grid = {
            interval: {zone: 0 for zone in grid.zones_dict.values()}
            for interval in time_series.intervals
        }

    def adjust_state_value(
        self,
        reward: float,
        current_time: Time = None,
        current_interval: GridInterval = None,
        current_location: Location = None,
        current_zone: GridCell = None,
        next_time: Time = None,
        next_interval: GridInterval = None,
        next_location: Location = None,
        next_zone: GridCell = None,
    ) -> None:
        # If we're in evaluation-only mode, do not update the table
        if ProgramParams.POLICY_EVAL:
            return

        if current_zone and current_location:
            raise Exception("Only current zone or location is allowed")
        if not current_zone and not current_location:
            raise Exception("No current zone or location was specified")

        if current_time and current_interval:
            raise Exception("Only current time or interval is allowed")
        if not current_time and not current_interval:
            raise Exception("No current time or interval was specified")

        if next_location and next_zone:
            raise Exception("Only next zone or location is allowed")
        if not next_location and not next_zone:
            raise Exception("No next zone or location was specified")

        if next_interval and next_time:
            raise Exception("Only next time or interval is allowed")
        if not next_interval and not next_time:
            raise Exception("No next time or interval was specified")

        if current_zone == None:
            current_zone = Grid.get_instance().find_zone(current_location)
        if current_interval == None:
            current_interval = TimeSeries.get_instance().find_interval(current_time)
        if next_zone == None:
            next_zone = Grid.get_instance().find_zone(next_location)
        if next_interval == None:
            next_interval = TimeSeries.get_instance().find_interval(next_time)

        new_state_value = self.value_grid[
            current_interval
        ][current_zone] + ProgramParams.LEARNING_RATE * (
            reward/(ProgramParams.AMOUNT_OF_DRIVERS/100)
            + ProgramParams.DISCOUNT_FACTOR(current_interval.start.distance_to(next_interval.start))
            * self.value_grid[next_interval][next_zone]
            - self.value_grid[current_interval][current_zone]
        )

        if new_state_value > ProgramParams.MAXIMUM_STATE_VALUE:
            new_state_value = ProgramParams.MAXIMUM_STATE_VALUE
        elif new_state_value < ProgramParams.MINIMUM_STATE_VALUE:
            new_state_value = ProgramParams.MINIMUM_STATE_VALUE

        self.value_grid[current_interval][current_zone] = new_state_value

    def get_state_value(self, zone: Zone, interval: GridInterval) -> float:
        return self.value_grid[interval][zone]
    
    def export_state_value_table_to_csv(self, filename=None):
        if filename:
            csv_file_path = filename
        else:
            day_type = ProgramParams.DAY_TYPE_STRING()
            base_dir = ProgramParams.TRAINING_DIR()
            csv_file_path = f"{base_dir}/state_value_table_{day_type}.csv"
        # Ensure directory exists
        os.makedirs(os.path.dirname(csv_file_path), exist_ok=True)
        
        with open(csv_file_path, "w") as file:
            writer = csv.writer(file)
            writer.writerow(["start_time", "end_time", "zone_id", "state_value"])
            for time_interval in self.value_grid:
                for zone in self.value_grid[
                    time_interval
                ]:
                    writer.writerow(
                        [
                            int(time_interval.start.to_total_seconds()),
                            int(time_interval.end.to_total_seconds()),
                            int(zone.id),
                            self.value_grid[
                                time_interval
                            ][zone],
                        ]
                    )

    def import_state_value_table_from_csv(self, filename=None):
        try:
            if filename:
                csv_file_path = filename
            else:
                day_type = ProgramParams.DAY_TYPE_STRING()
                base_dir = ProgramParams.TRAINING_DIR()
                csv_file_path = f"{base_dir}/state_value_table_{day_type}.csv"
            
            with open(csv_file_path, mode="r") as file:
                reader = csv.DictReader(file)
                for row in reader:
                    start_time = Time.of_total_seconds(int(float(row["start_time"])))
                    interval = TimeSeries.get_instance().find_interval(start_time)
                    zone = Grid.get_instance().zones_dict[int(float(row["zone_id"]))]
                    state_value = float(row["state_value"])
                    self.value_grid[interval][zone] = state_value
        except Exception as e:
            # Log the error for debugging
            print(f"Error importing state value table from {csv_file_path if 'csv_file_path' in locals() else 'unknown file'}: {e}")
            pass

    def raze_state_value_table(self):
        with open("code/training_data/state_value_table.csv", "w") as file:
            writer = csv.writer(file)
            writer.writerow(["start_time", "end_time", "zone_id", "state_value"])
        # Also reset in-memory values to zero for all intervals/zones
        try:
            for interval in list(self.value_grid.keys()):
                for zone in list(self.value_grid[interval].keys()):
                    self.value_grid[interval][zone] = 0
        except Exception:
            # In case value_grid isn't initialized yet, it's safe to ignore
            pass