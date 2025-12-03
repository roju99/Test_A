from datetime import datetime, timedelta
import time
import pandas as pd
import os
import sys
from typing import Dict, List, Tuple
from logger import LOGGER
from program.program_params import Mode, ProgramParams
from static_data_generation.initial_driver_positions import initialize_driver_positions
from driver.drivers import Drivers
from order import Order
from state.state import State
from state.state_value_table import StateValueTable
from data_output.data_collector import DataCollector
from main import start_baseline_performance, start_q_learning

class ConditionalQLearning:
    """Handles different Q-learning conditioning strategies"""
    
    def __init__(self, strategy: str):
        self.strategy = strategy
        self.condition_keys = self._get_condition_keys()
    
    def _get_condition_keys(self) -> List[str]:
        """Get all possible condition keys for this strategy"""
        if self.strategy == "general":
            return ["general"]
        elif self.strategy == "weekday_weekend":
            return ["weekday", "weekend"]
        elif self.strategy == "time_of_day":
            return ["morning_rush", "midday", "evening_rush", "off_peak"]
        elif self.strategy == "combined":
            days = ["weekday", "weekend"]
            times = ["morning_rush", "midday", "evening_rush", "off_peak"]
            return [f"{day}_{time}" for day in days for time in times]
        else:
            raise ValueError(f"Unknown strategy: {self.strategy}")

        
    def get_condition_key(self, current_date: datetime = None) -> str:
        """Get the condition key for current state"""
        if self.strategy == "general":
            return "general"
        elif self.strategy == "weekday_weekend":
            return ProgramParams.DAY_TYPE_STRING()
        elif self.strategy == "time_of_day":
            # Fix: Determine bucket from the configured training window if present
            if ProgramParams.CURRENT_TRAINING_TIME_BUCKET:
                return ProgramParams.CURRENT_TRAINING_TIME_BUCKET
            # Otherwise derive from simulation current time (State/ProgramParams)
            return self.get_condition_key_for_time_of_day()
        elif self.strategy == "combined":
            day_type = ProgramParams.DAY_TYPE_STRING()
            time_period = ProgramParams.CURRENT_TRAINING_TIME_BUCKET or self.get_condition_key_for_time_of_day()
            return f"{day_type}_{time_period}"
    
    def get_condition_key_for_time_of_day(self, current_date: datetime = None) -> str:
        """Helper method to get time period"""
        if current_date:
            hour = current_date.hour
        else:
            try:
                current_time = ProgramParams.CURRENT_TIME
                if hasattr(current_time, 'hour'):
                    hour = current_time.hour
                elif hasattr(current_time, 'get_hour'):
                    hour = current_time.get_hour()
                else:
                    hour = 12
            except:
                hour = 12
        
        if 6 <= hour < 10:
            return "morning_rush"
        elif 10 <= hour < 16:
            return "midday"
        elif 16 <= hour < 20:
            return "evening_rush"
        else:
            return "off_peak"
    
    def get_state_table_filename(self, condition_key: str) -> str:
        """Get filename for state value table"""
        suffix = "_mini" if ProgramParams.QUICK_TEST_MODE else "_extended"
        base_dir = ProgramParams.TRAINING_DIR()
        return f"{base_dir}/state_value_table_{self.strategy}_{condition_key}{suffix}.csv"
    
    def check_trained_models(self) -> Dict[str, bool]:
        """Check which models are already trained"""
        trained = {}
        for key in self.condition_keys:
            filename = self.get_state_table_filename(key)
            trained[key] = os.path.exists(filename)
        return trained

# Global baseline cache so we only run baseline once per test date across all strategies
BASELINE_CACHE: dict[str, tuple[dict, float]] = {}


def reset_environment():
    """Reset all components for fresh testing"""
    Order.reset()
    State.reset()
    Drivers.raze_drivers()
    DataCollector.clear()
    initialize_driver_positions()


def train_strategy_models(strategy: str) -> bool:
    """Train all models for a specific strategy, per-condition with matching data and time windows.
    - weekday_weekend: train on matching day types only.
    - time_of_day: train each bucket using its time window across multiple days.
    - combined: train each (day_type, bucket) on matching dates and time windows.
    """

    conditional_ql = ConditionalQLearning(strategy)
    trained_models = conditional_ql.check_trained_models()

    if not ProgramParams.FORCE_RETRAIN and all(trained_models.values()):
        LOGGER.info(f"All models for strategy '{strategy}' already trained. Skipping...")
        return True

    LOGGER.info(f"Training strategy: {strategy}")
    # Route all outputs into a per-strategy subfolder
    prev_output_tag = ProgramParams.OUTPUT_TAG
    ProgramParams.OUTPUT_TAG = strategy
    LOGGER.info(f"Required models: {conditional_ql.condition_keys}")

    # Prepare training dates
    if ProgramParams.QUICK_TEST_MODE:
        all_dates = [datetime(2023, 7, 3), datetime(2023, 7, 8)]
    else:
        all_dates = [datetime(2023, 7, 1) + timedelta(days=i) for i in range(14)]

    # Helper: iterate dates filtered by predicate
    def dates_matching(pred):
        return [d for d in all_dates if pred(d)]

    # General: single model over all dates and full-day window
    if strategy == "general":
        # Reset any bucketting
        ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
        from interval.time_series import TimeSeries
        TimeSeries.reset()
        # Realign state table intervals to the new TimeSeries
        StateValueTable.reset()
        ProgramParams.AUTO_IMPORT_STATE_TABLE = False
        ProgramParams.EXECUTION_MODE = Mode.TABULAR
        StateValueTable.get_state_value_table().raze_state_value_table()
        for i, d in enumerate(all_dates):
            ProgramParams.SIMULATION_DATE = d
            LOGGER.info(f"[general] Training day {i+1}/{len(all_dates)}: {d.strftime('%Y-%m-%d')} ({'weekend' if d.weekday()>=5 else 'weekday'})")
            reset_environment()
            start_q_learning()
        filename = conditional_ql.get_state_table_filename("general")
        StateValueTable.get_state_value_table().export_state_value_table_to_csv(filename)
        LOGGER.info(f"Saved general model to {filename}")
        # Re-enable default behavior after training
        ProgramParams.AUTO_IMPORT_STATE_TABLE = True
        ProgramParams.EXECUTION_MODE = None
        # Restore tag and finish general training
        ProgramParams.OUTPUT_TAG = prev_output_tag
        return True

    # For other strategies, train per condition key
    for key in conditional_ql.condition_keys:
        # Skip if already trained and not forcing retrain
        if not ProgramParams.FORCE_RETRAIN and trained_models.get(key):
            LOGGER.info(f"Skipping training for {key}, model exists")
            continue

        # Configure filtering and time bucket
        ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
        if strategy == "weekday_weekend":
            target_day = key  # 'weekday' or 'weekend'
            pred = (lambda d: (d.weekday() >= 5) == (target_day == 'weekend'))
            use_dates = dates_matching(pred)
        elif strategy == "time_of_day":
            ProgramParams.CURRENT_TRAINING_TIME_BUCKET = key  # time bucket
            use_dates = all_dates  # use all dates
        elif strategy == "combined":
            day, bucket = key.split("_", 1)
            ProgramParams.CURRENT_TRAINING_TIME_BUCKET = bucket
            pred = (lambda d: (d.weekday() >= 5) == (day == 'weekend'))
            use_dates = dates_matching(pred)
        else:
            use_dates = all_dates

        # Reset time series to honor any CURRENT_TRAINING_TIME_BUCKET change
        from interval.time_series import TimeSeries
        TimeSeries.reset()
        # Realign state table intervals to the new TimeSeries
        StateValueTable.reset()

        # Train fresh table for this condition
        ProgramParams.AUTO_IMPORT_STATE_TABLE = False
        ProgramParams.EXECUTION_MODE = Mode.TABULAR
        StateValueTable.get_state_value_table().raze_state_value_table()
        for i, d in enumerate(use_dates):
            ProgramParams.SIMULATION_DATE = d
            LOGGER.info(f"[{strategy}:{key}] Training day {i+1}/{len(use_dates)}: {d.strftime('%Y-%m-%d')} ({'weekend' if d.weekday()>=5 else 'weekday'})")
            reset_environment()
            start_q_learning()

        filename = conditional_ql.get_state_table_filename(key)
        StateValueTable.get_state_value_table().export_state_value_table_to_csv(filename)
        LOGGER.info(f"Saved model for {key} to {filename}")
        ProgramParams.AUTO_IMPORT_STATE_TABLE = True
        ProgramParams.EXECUTION_MODE = None

    # Clear bucket setting after training
    ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
    from interval.time_series import TimeSeries
    TimeSeries.reset()
    StateValueTable.reset()
    ProgramParams.AUTO_IMPORT_STATE_TABLE = True

    # Restore original output tag
    ProgramParams.OUTPUT_TAG = prev_output_tag

    return True


def test_strategy_performance(strategy: str) -> Dict:
    """Test performance of a strategy on test dates.
    For time_of_day and combined, run separate sims per bucket with the corresponding model.
    Also, run baseline once per strategy/date (custom baseline) to save compute and reuse across models.
    """

    conditional_ql = ConditionalQLearning(strategy)
    # Route outputs for this strategy's tests under its folder
    prev_output_tag = ProgramParams.OUTPUT_TAG
    ProgramParams.OUTPUT_TAG = strategy

    # Test dates
    if ProgramParams.QUICK_TEST_MODE:
        test_dates = [datetime(2023, 7, 10), datetime(2023, 7, 15)]
    else:
        test_dates = [datetime(2023, 7, 15) + timedelta(days=i) for i in range(7)]

    results = []

    for test_date in test_dates:
        ProgramParams.SIMULATION_DATE = test_date
        day_type = ProgramParams.DAY_TYPE_STRING()
        date_str = test_date.strftime('%Y-%m-%d')

        LOGGER.info(f"Testing {strategy} on {date_str} ({day_type})")

        # Q-learning tests
        # Determine which condition keys to test
        if strategy == "general":
            keys_to_test = ["general"]
        else:
            keys_to_test = conditional_ql.condition_keys

        for ck in keys_to_test:
            # For weekday_weekend: only evaluate the matching day type on this date
            if strategy == "weekday_weekend":
                if (ck == 'weekday' and day_type != 'weekday') or (ck == 'weekend' and day_type != 'weekend'):
                    continue

            # Configure time bucket if applicable
            if strategy in ("time_of_day", "combined"):
                # Extract bucket for combined
                bucket = ck.split('_', 1)[1] if strategy == "combined" else ck
                ProgramParams.CURRENT_TRAINING_TIME_BUCKET = bucket
            else:
                ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None

            # Reset time series to honor bucket
            from interval.time_series import TimeSeries
            TimeSeries.reset()
            StateValueTable.reset()

            reset_environment()
            ProgramParams.EXECUTION_MODE = Mode.TABULAR
            StateValueTable.get_state_value_table().raze_state_value_table()

            # Load per-condition model
            model_filename = conditional_ql.get_state_table_filename(ck)
            try:
                StateValueTable.get_state_value_table().import_state_value_table_from_csv(model_filename)
                LOGGER.info(f"Loaded model: {model_filename}")
            except Exception as e:
                LOGGER.warning(f"Could not load model {model_filename}: {e}")
                qlearning_metrics = {'error': f'No model for {ck}'}
                qlearning_time = 0
            else:
                start_time = time.time()
                ProgramParams.AUTO_IMPORT_STATE_TABLE = False
                # Freeze learning updates during evaluation
                ProgramParams.POLICY_EVAL = True
                try:
                    start_q_learning()
                finally:
                    # Always restore flags
                    ProgramParams.POLICY_EVAL = False
                    ProgramParams.AUTO_IMPORT_STATE_TABLE = True
                qlearning_time = time.time() - start_time
                qn_label = f"{strategy}_{ck}_{date_str}"
                qlearning_metrics = collect_performance_metrics(qn_label)

            results.append({
                'date': test_date,
                'day_type': day_type,
                'condition_key': ck,
                'qlearning': qlearning_metrics,
                'qlearning_time': qlearning_time
            })

    # Clear bucket after tests
    ProgramParams.CURRENT_TRAINING_TIME_BUCKET = None
    from interval.time_series import TimeSeries
    TimeSeries.reset()
    StateValueTable.reset()
    # Restore original output tag
    ProgramParams.OUTPUT_TAG = prev_output_tag
    return {
        'strategy': strategy,
        'results': results
    }


def collect_performance_metrics(test_name: str) -> Dict:
    """Extract key performance metrics from the latest simulation"""
    day_type = ProgramParams.DAY_TYPE_STRING()
    date_str = ProgramParams.SIMULATION_DATE.strftime('%Y-%m-%d')
    
    try:
        # Read tripdata from the current output directory (potentially strategy-specific)
        out_dir = ProgramParams.OUTPUT_DIR()
        trip_file = f"{out_dir}/tripdata_{date_str}_{day_type}.csv"
        df = pd.read_csv(trip_file)
        
        if len(df) == 0:
            return {
                'total_trips': 0,
                'avg_time_reduction': 0,
                'total_time_savings': 0,
                'combi_route_ratio': 0,
                'avg_vehicle_time': 0
            }
        
        metrics = {
            'total_trips': len(df),
            'avg_time_reduction': df['time_reduction'].mean(),
            'total_time_savings': df['time_reduction'].sum() / 60,  # in minutes
            'combi_route_ratio': (df['combi_route'] == True).mean(),
            'avg_vehicle_time': df['vehicle_trip_time'].mean()
        }
        
        # Rename files to avoid conflicts. Write the renamed copy into the same directory for this run
        new_trip_file = f"{out_dir}/tripdata_{test_name}.csv"
        os.rename(trip_file, new_trip_file)
        
        return metrics
        
    except Exception as e:
        LOGGER.error(f"Error collecting metrics: {e}")
        return {'error': str(e)}


def calculate_overall_metrics(strategy_results: Dict) -> Dict:
    """Calculate overall metrics for a strategy"""
    results = strategy_results['results']
    
    # Aggregate baseline and Q-learning results
    valid_base = [r for r in results if isinstance(r.get('baseline'), dict) and 'error' not in r['baseline']]
    valid_ql = [r for r in results if isinstance(r.get('qlearning'), dict) and 'error' not in r['qlearning']]
    qlearning_trips = sum(r['qlearning']['total_trips'] for r in valid_ql)
    qlearning_avg_time = (sum(r['qlearning']['avg_time_reduction'] for r in valid_ql) / len(valid_ql)) if valid_ql else 0
    qlearning_combi = (sum(r['qlearning']['combi_route_ratio'] for r in valid_ql) / len(valid_ql)) if valid_ql else 0
    
    return {
        'strategy': strategy_results['strategy'],
        'qlearning_trips': qlearning_trips,
        'qlearning_avg_time': qlearning_avg_time,
        'qlearning_combi': qlearning_combi,
    }


def generate_comparison_report(all_results: List[Dict]):
    """Generate comprehensive comparison report"""
    
    print("\n" + "="*80)
    mode = "MINI TEST" if ProgramParams.QUICK_TEST_MODE else "FULL TRAINING"
    print(f"CONDITIONAL Q-LEARNING STRATEGY COMPARISON - {mode}")
    if ProgramParams.QUICK_TEST_MODE:
        print(f"Drivers: {ProgramParams.AMOUNT_OF_DRIVERS}, Order sample: {ProgramParams.ORDER_SAMPLE_RATE*100}%")
    print("="*80)
    
    # Calculate overall metrics for each strategy
    overall_metrics = [calculate_overall_metrics(result) for result in all_results]
    
    print("\nOVERALL PERFORMANCE COMPARISON:")
    print("-" * 90)
    print(f"{'Strategy':<15} {'Q-Learning Trips':<15}")
    print("-" * 90)
    
    for metrics in overall_metrics:
        if metrics['qlearning_trips'] > 0:  # Only show if we have valid Q-learning results
            print(f"{metrics['strategy']:<15} {metrics['qlearning_trips']:<15.0f}")

    print("\n" + "="*80)


def run_conditional_benchmark():
    """Main function to run the conditional Q-learning benchmark"""
    
    print(f"Starting Conditional Q-Learning Benchmark...")
    print(f"Strategies to compare: {ProgramParams.STRATEGY}")
    print(f"Mini test mode: {ProgramParams.QUICK_TEST_MODE}")

    all_results = []

    for strategy in ProgramParams.STRATEGY:
        print(f"\n{'='*60}")
        print(f"PROCESSING STRATEGY: {strategy.upper()}")
        print(f"{'='*60}")
        
        # Step 1: Train models for this strategy
        if train_strategy_models(strategy):
            print(f"✓ Training completed for {strategy}")
            
            # Step 2: Test performance
            performance_results = test_strategy_performance(strategy)
            if performance_results:
                all_results.append(performance_results)
                print(f"✓ Testing completed for {strategy}")
            else:
                print(f"✗ Testing failed for {strategy}")
        else:
            print(f"✗ Training failed for {strategy}")
    
    # Step 3: Generate comparison report
    if all_results:
        generate_comparison_report(all_results)
        print(f"\n🎉 Benchmark completed! Compared {len(all_results)} strategies.")
    else:
        print(f"\n❌ No results to compare. Check logs for errors.")


if __name__ == "__main__":
    """Run the conditional benchmark"""
    run_conditional_benchmark()