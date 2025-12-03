from __future__ import annotations
from interval.grid_interval import GridInterval
from interval.time import Time
from utils import IdProvider
from program.program_params import Mode, ProgramParams

ID_PROVIDER = IdProvider()

class TimeSeries:
    _time_series = None

    def get_instance() -> TimeSeries:
        if TimeSeries._time_series == None:
            # If a specific bucket window is requested, use that.
            if ProgramParams.CURRENT_TRAINING_TIME_BUCKET:
                start, end = ProgramParams.TIME_BUCKET_RANGE(ProgramParams.CURRENT_TRAINING_TIME_BUCKET)
                TimeSeries._time_series = TimeSeries(start, end, ProgramParams.STATE_VALUE_TABLE_UPDATE_RATE)
            else:
                # Use 8:00 AM to 7:00 PM (11 hours) for faster training in quick mode
                if ProgramParams.QUICK_TEST_MODE:
                    TimeSeries._time_series = TimeSeries(Time(12, 0, 0), Time(13, 0, 0), ProgramParams.STATE_VALUE_TABLE_UPDATE_RATE)
                else:
                    TimeSeries._time_series = TimeSeries(Time(0, 0, 0), Time(23, 59, 59), ProgramParams.STATE_VALUE_TABLE_UPDATE_RATE)
        return TimeSeries._time_series

    @staticmethod
    def reset():
        """Reset singleton to allow reconfiguration of the time window (bucketed training/testing)."""
        TimeSeries._time_series = None
        # Also reset StateValueTable so its interval keys realign with the new TimeSeries
        try:
            from state.state_value_table import StateValueTable  # local import to avoid circular deps at import time
            StateValueTable.reset()
        except Exception:
            # Best-effort; safe to continue if state module isn't loaded yet
            pass

    def __init__(self, start: Time, end: Time, intervalLengthInSeconds: int) -> None:
        self.start_time = start
        self.end_time = end
        self.intervals: list[GridInterval] = []

    # start, end, interval length are all in second
        counter = 0
        start_seconds = start.to_total_seconds()
        end_seconds = end.to_total_seconds()
        
        for current_seconds in range(start_seconds, end_seconds + 1, intervalLengthInSeconds):
            interval_start = Time.of_total_seconds(current_seconds)
            interval_end = Time.of_total_seconds(current_seconds + intervalLengthInSeconds - 1)
            interval = GridInterval(counter, interval_start, interval_end)
            self.intervals.append(interval)
            counter += 1

    def find_interval(self, time: Time) -> GridInterval:
        # Handle times before the start of the time series
        if time.is_before(self.start_time):
            return self.intervals[0]  # Return first interval
            
        # Handle times after the end of the time series
        if self.end_time.is_before(time):
            return self.intervals[-1]  # Return last interval
        
        low = 0
        high = len(self.intervals) - 1
        mid = 0

        interval = None
        while low <= high:
            mid = (high + low) // 2

            if self.intervals[mid].start.is_before(time):
                if self.intervals[mid].end.is_after(time):
                    interval = self.intervals[mid]
                    break
                else:
                    low = mid + 1
            elif self.intervals[mid].end.is_before(time):
                low = mid + 1
            else:
                high = mid - 1

        if interval == None:
            # If we still can't find it, return the closest interval
            # This should rarely happen with the bounds checks above
            if time.is_before(self.intervals[0].start):
                return self.intervals[0]
            else:
                return self.intervals[-1]

        return interval
    
    def get_next_interval(self, current_interval: GridInterval) -> GridInterval:
        if len(self.intervals) == current_interval.index + 1:
            return None
        return self.intervals[current_interval.index + 1]