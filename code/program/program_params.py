from datetime import datetime
from enum import Enum
from interval.time import Time

class Mode(Enum):
    TABULAR = "Tabular"
    DEEP_NEURAL_NETWORKS = "Deep Neural Networks"
    # Just solve the optimization problem without knowing state values
    BASELINE_PERFORMANCE = "Baseline Performance"

class DataSet(Enum):
    YELLOW_CAB = "yellow_cab"
    FOR_HIRE = "for_hire"

class ProgramParams:

    @staticmethod
    def IS_WEEKEND() -> bool:
        """Returns True if current simulation date is weekend (Saturday=5, Sunday=6)"""
        return ProgramParams.SIMULATION_DATE.weekday() >= 5
    
    @staticmethod
    def DAY_TYPE_STRING() -> str:
        """Returns 'weekend' or 'weekday' based on current simulation date"""
        return "weekend" if ProgramParams.IS_WEEKEND() else "weekday"
    
    @staticmethod
    def TIME_PERIOD_STRING() -> str:
        """Returns time period based on current simulation time"""
        current_time = Time.of_total_minutes(480)  # Default to 8 AM if no current time available
        # In actual usage, this would get the current simulation time
        hour = current_time.hour
        
        if 6 <= hour < 10:
            return "morning_rush"
        elif 10 <= hour < 15:
            return "midday"
        elif 15 <= hour < 19:
            return "evening_rush"
        else:
            return "off_peak"
    
    @staticmethod
    def COMBINED_CONDITION_STRING() -> str:
        """Returns combined weekday/weekend + time period condition"""
        return f"{ProgramParams.DAY_TYPE_STRING()}_{ProgramParams.TIME_PERIOD_STRING()}"
    
    STRATEGY = ["general", "weekday_weekend"] #, "time_of_day", "combined"

    SIMULATION_DATE = datetime(2023, 9, 1)

    DATA_SET = DataSet.FOR_HIRE

    # If algorithm should do relocation: "True"
    FEATURE_RELOCATION_ENABLED = True

    FEATURE_ADD_IDLING_COST_TO_TARGET = True

    IDLING_COST = 5

    # Small positive reward added to any served order to encourage throughput
    SERVICE_REWARD = 2

    QUICK_TEST_MODE = False  # Set to False for full simulation
    ORDER_SAMPLE_RATE = 0.1 if QUICK_TEST_MODE else 1.0
    AMOUNT_OF_DRIVERS = 100 if QUICK_TEST_MODE else 2000  # Increased from 10 to 15 for testing
    FORCE_RETRAIN = True
    LEARNING_RATE = 0.01  # im Paper Feng et al. 2022 ist es 0.005

    MAXIMUM_STATE_VALUE = 1000

    MINIMUM_STATE_VALUE = -1000

    # Time it takes for customers to enter or leave the public transport system in seconds
    PUBLIC_TRANSPORT_ENTRY_EXIT_TIME = 120   

    # Radius for relocation in meters
    RELOCATION_RADIUS = 10000

    # Pick-up distance threshold (how far away driver consider new orders) in meter
    # Equal to 5 minutes
    PICK_UP_DISTANCE_THRESHOLD = 1900  # bei Feng et al. 950 Meter

    # Duration how long orders can be matched with drivers in seconds
    ORDER_EXPIRY_DURATION = 120

    # How much direct trips should be discounted in the optimization
    # Set to 1.0 to remove bias against direct trips (protect throughput)
    DIRECT_TRIP_DISCOUNT_FACTOR = 1.0

    ######################################################################################################
    ############### Deep Reinforcement Learning ###############

    # Number of iterations until the weights of main net are copied to target net
    MAIN_AND_TARGET_NET_SYNC_ITERATIONS = 60

    # Hyperparameter that says how the online policy learning should be 
    # influenced by offline policy learning
    OMEGA = 0.2

    ######################################################################################################
    ############### Variable ###############

    #"True" do not work
    FEATURE_ORDERS_AS_WIN = False

    # Time the driver need to idle until he can relocate
    MAX_IDLING_TIME = 120

    EXECUTION_MODE = None

    # Controls whether start_q_learning auto-imports a default state-value table
    # from code/training_data/state_value_table_{day_type}.csv. Turn this off when
    # benchmarks preload per-condition models or when training from scratch.
    AUTO_IMPORT_STATE_TABLE = False

    # If True, freeze learning updates (policy evaluation only). The simulation still
    # runs and chooses actions based on the current state-value table, but no table
    # updates are applied. Set this in benchmarks/tests to evaluate a fixed policy.
    POLICY_EVAL = False


    L1 = 0

    # Maximum difference between route without vehicles time and route with vehicles time in seconds
    L2 = 1800

    def DISCOUNT_FACTOR(duration_in_seconds: int) -> float:
        DISCOUNT_RATE = 0.95  # im Paper Feng et al. 2022 ist es 0.95
        LS = 60
        return DISCOUNT_RATE ** (duration_in_seconds / LS)
    
    def DISCOUNT_FACTOR_RELOCATION(duration_in_seconds: int) -> float:
        DISCOUNT_RATE = 0.95 
        LS = 60
        return DISCOUNT_RATE ** (duration_in_seconds / LS)
    

    STATE_VALUE_TABLE_UPDATE_RATE = 1800
    
    ##########################################################################################################
    ############### Inilization of the static_data ###############
    # Hierfür muss die Datei graph_für_OEPNV_Netz.py geändert werden
    # zusätzlich zu den Parametern, wird WALKING_SPEED (Zeile 146) für graph_für_OEPNV_Netz.py verwendet
    STATION_DURATION = 80  # Fahrzeit für eine Station
    TRANSFER_SAME_STATION = 300  # Setzen Sie hier den Wert für Umsteige_selbe_Station
    MAX_WALKING_DURATION = 600


#########################
    # Busnetzwerk: Parameter:
    BUS_LAST_MILE_RADIUS_M = 3000  # in Metern -> wird in orders.py benötigt
    # Streaming / IO batching (Parquet / CSV)
    PARQUET_WRITE_BATCH: int = 5000
    FORCE_FSYNC_EVERY: int = 5

    # Metric parameters (Bus shortest-paths)
    RADIUS_KM: float = 30.0 #-> wird in shortest_paths_bus.py benötigt
    BUS_SPEED_KMH: float = 18.0
    TRANSFER_PENALTY_SEC: int = 3 * 60
    # Walking speed in m/s (used for transfer weight calc)
    # Note: there is also ProgramParams.WALKING_SPEED used elsewhere; keep consistent
    WALK_SPEED_MPS: float = 1.0
    TRANSFER_RADIUS_M: int = 500
    MIN_RIDE_SEC: float = 0.1

    # Debug / development limiter: if set to int, only first N sources are processed
    MAX_SOURCES = None

    Max_Laufdistanz_for_Bus = 1000



    
    ######################################################################################################
    ############### Conditional training helpers ###############
    # When set (one of: 'morning_rush', 'midday', 'evening_rush', 'off_peak'),
    # the TimeSeries will be initialized to that bucket's time window for training/testing.
    CURRENT_TRAINING_TIME_BUCKET: str | None = None

    @staticmethod
    def TIME_BUCKET_RANGE(bucket: str) -> tuple[Time, Time]:
        """Map a time-of-day bucket to a contiguous training window.
        Note: 'off_peak' spans multiple disjoint ranges in reality; we use evening/late window 20:00-23:59.
        """
        bucket = bucket.lower()
        if bucket == "morning_rush":
            return Time(6, 0, 0), Time(9, 59, 59)
        if bucket == "midday":
            return Time(10, 0, 0), Time(15, 59, 59)
        if bucket == "evening_rush":
            return Time(16, 0, 0), Time(19, 59, 59)
        # off-peak: approximate with late evening/night contiguous window
        return Time(20, 0, 0), Time(23, 59, 59)

    ######################################################################################################
    ############### FIX ###############
    # File paths to orders
    def ORDERS_FILE_PATH() :
        return f"code/data/{ProgramParams.DATA_SET.value}/orders_{ProgramParams.SIMULATION_DATE.strftime('%Y-%m-%d')}.csv"

    def TIME_SERIES_BREAKPOINTS() -> list[int]:
        wd = ProgramParams.SIMULATION_DATE.weekday()
        wd_to_bkps = {
            0: [0, 150, 300, 450, 1050, 1350],
            1: [0, 150, 300, 450, 1050, 1350],
            2: [0, 150, 300, 450, 1050, 1350],
            3: [0, 150, 300, 450, 1050, 1350],
            4: [0, 150, 300, 450, 1050, 1350],
            5: [0, 150, 300, 450, 750, 1050],
            6: [0, 150, 300, 450, 600, 1350],
        }
        return wd_to_bkps[wd]
    
    # Time it takes until the simulation updates in seconds
    SIMULATION_UPDATE_RATE = 60 #FIX

        # Medium waiting time
    def PUBLIC_TRANSPORT_WAITING_TIME(time: Time):
        rush_hours_morning = Time(6, 30, 0)
        middays = Time(9, 30, 0)
        rush_hours_afternoon = Time(15, 30, 0)
        evenings = Time(20, 0, 0)

        if time.is_before(rush_hours_morning):
            return 600  # late nights waiting duration
        if time.is_before(middays):
            return 150  # rush hours morning waiting duration
        if time.is_before(rush_hours_afternoon):
            return 300  # middays waiting duration
        if time.is_before(evenings):
            return 150  # rush hours afternoon waiting duration
        return 450  # evenings waiting duration
        # Quelle: https://www.introducingnewyork.com/subway
        # https://www.humiliationstudies.org/documents/NYsubwaymap.pdf
    
    
    # Static vehicle speed in m/s -> assume these small busses driving in Berlin
    VEHICLE_SPEED = 6.33  # FIX, wie im Paper Feng et al. 2022

    # Static walking speed in m/s
    WALKING_SPEED = 1  # FIX, wie im Paper Feng et al. 2022

    ######################################################################################################
    ############### Output organization ###############
    # When set, all DataCollector exports and benchmark metric files will be written under
    # code/data_output/<OUTPUT_TAG>/ instead of the root data_output folder.
    OUTPUT_TAG: str | None = None

    @staticmethod
    def OUTPUT_DIR() -> str:
        base = "code/data_output"
        if ProgramParams.OUTPUT_TAG and str(ProgramParams.OUTPUT_TAG).strip():
            return f"{base}/{ProgramParams.OUTPUT_TAG}"
        return base

    @staticmethod
    def TRAINING_DIR() -> str:
        base = "code/training_data"
        if ProgramParams.OUTPUT_TAG and str(ProgramParams.OUTPUT_TAG).strip():
            return f"{base}/{ProgramParams.OUTPUT_TAG}"
        return base
