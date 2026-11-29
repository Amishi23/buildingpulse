"""Tests for synthetic fault injection and ground-truth generation."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
import pandas as pd
import pytest

from app.simulator.faults import Fault, FaultInjector, FaultType, SeverityLabel


@pytest.fixture
def multi_month_readings_df() -> pd.DataFrame:
    """Generate 60 days of hourly readings for two buildings."""
    start = datetime(2016, 1, 1, 0, 0, tzinfo=timezone.utc)
    records: List[Dict[str, Any]] = []

    for day in range(60):
        for hour in range(24):
            ts = start + timedelta(days=day, hours=hour)
            ts_str = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
            for b_id in ["Building_Alpha", "Building_Beta"]:
                records.append(
                    {
                        "building_id": b_id,
                        "timestamp": ts_str,
                        "meter_value": 50.0 + (hour % 5),
                        "air_temp": 15.0 + (day % 10),
                    }
                )

    return pd.DataFrame(records)


def test_fault_reproducibility(multi_month_readings_df: pd.DataFrame) -> None:
    """Verify identical random seeds generate identical planned faults, and different seeds differ."""
    inj1 = FaultInjector(seed=42, faults_per_building=3, baseline_days=30)
    faults1 = inj1.plan_faults(multi_month_readings_df)

    inj2 = FaultInjector(seed=42, faults_per_building=3, baseline_days=30)
    faults2 = inj2.plan_faults(multi_month_readings_df)

    assert len(faults1) == len(faults2)
    for f1, f2 in zip(faults1, faults2):
        assert f1.building_id == f2.building_id
        assert f1.fault_type == f2.fault_type
        assert f1.start_time == f2.start_time
        assert f1.end_time == f2.end_time
        assert f1.magnitude == f2.magnitude
        assert f1.severity_label == f2.severity_label

    inj3 = FaultInjector(seed=999, faults_per_building=3, baseline_days=30)
    faults3 = inj3.plan_faults(multi_month_readings_df)
    # Check that at least some start times or fault types differ
    start_times_1 = [f.start_time for f in faults1]
    start_times_3 = [f.start_time for f in faults3]
    assert start_times_1 != start_times_3


def test_clean_baseline_period_respected(multi_month_readings_df: pd.DataFrame) -> None:
    """Verify no faults are scheduled within the first 30 days of data."""
    injector = FaultInjector(seed=42, faults_per_building=4, baseline_days=30)
    faults = injector.plan_faults(multi_month_readings_df)

    start_date = datetime(2016, 1, 1, 0, 0, tzinfo=timezone.utc)
    baseline_cutoff = start_date + timedelta(days=30)

    assert len(faults) > 0
    for fault in faults:
        assert fault.start_time >= baseline_cutoff, (
            f"Fault {fault.fault_type} for {fault.building_id} started at {fault.start_time}, "
            f"before baseline cutoff {baseline_cutoff}!"
        )


def test_no_overlapping_faults_per_building(multi_month_readings_df: pd.DataFrame) -> None:
    """Verify that faults on the same building never overlap in time."""
    injector = FaultInjector(seed=123, faults_per_building=4, baseline_days=30)
    faults = injector.plan_faults(multi_month_readings_df)

    by_building: Dict[str, List[Fault]] = {}
    for f in faults:
        by_building.setdefault(f.building_id, []).append(f)

    for b_id, b_faults in by_building.items():
        # Sort by start_time
        b_faults_sorted = sorted(b_faults, key=lambda f: f.start_time)
        for i in range(len(b_faults_sorted) - 1):
            curr_end = b_faults_sorted[i].end_time
            next_start = b_faults_sorted[i + 1].start_time
            assert next_start > curr_end, (
                f"Overlap detected in {b_id}: fault ending {curr_end} overlaps with next starting {next_start}"
            )


def test_dropout_removes_rows(multi_month_readings_df: pd.DataFrame) -> None:
    """Verify that during a dropout fault, records are omitted from the transformed stream."""
    start_t = datetime(2016, 2, 5, 0, 0, tzinfo=timezone.utc)
    end_t = datetime(2016, 2, 5, 6, 0, tzinfo=timezone.utc)

    dropout_fault = Fault(
        building_id="Building_Alpha",
        fault_type=FaultType.DROPOUT.value,
        start_time=start_t,
        end_time=end_t,
        magnitude=0.0,
        severity_label="obvious",
        seed=42,
    )

    injector = FaultInjector(seed=42)
    injector._faults_by_building = {"Building_Alpha": [dropout_fault]}

    records = [
        {"building_id": "Building_Alpha", "timestamp": "2016-02-05T01:00:00Z", "meter_value": 45.0},
        {"building_id": "Building_Alpha", "timestamp": "2016-02-05T02:00:00Z", "meter_value": 46.0},
        {"building_id": "Building_Beta", "timestamp": "2016-02-05T01:00:00Z", "meter_value": 50.0},
        {"building_id": "Building_Alpha", "timestamp": "2016-02-05T10:00:00Z", "meter_value": 48.0},
    ]

    transformed = injector.transform_batch(records)
    # The two Building_Alpha readings at 01:00 and 02:00 should be dropped
    assert len(transformed) == 2
    assert transformed[0]["building_id"] == "Building_Beta"
    assert transformed[1]["building_id"] == "Building_Alpha"
    assert transformed[1]["timestamp"] == "2016-02-05T10:00:00Z"


def test_fault_spanning_multiple_batches_equals_unbatched() -> None:
    """Verify that stateful faults spanning 3 batches produce identical results to an unbatched stream."""
    start_t = datetime(2016, 2, 1, 0, 0, tzinfo=timezone.utc)
    end_t = datetime(2016, 2, 1, 10, 0, tzinfo=timezone.utc)

    # Test with stuck_sensor (relies on frozen state across batches)
    stuck_fault = Fault(
        building_id="Building_Alpha",
        fault_type=FaultType.STUCK_SENSOR.value,
        start_time=start_t,
        end_time=end_t,
        magnitude=0.0,
        severity_label="obvious",
        seed=42,
    )

    injector_unbatched = FaultInjector(seed=42)
    injector_unbatched._faults_by_building = {"Building_Alpha": [stuck_fault]}

    injector_batched = FaultInjector(seed=42)
    # Fresh fault with independent state
    stuck_fault_batched = Fault(
        building_id="Building_Alpha",
        fault_type=FaultType.STUCK_SENSOR.value,
        start_time=start_t,
        end_time=end_t,
        magnitude=0.0,
        severity_label="obvious",
        seed=42,
    )
    injector_batched._faults_by_building = {"Building_Alpha": [stuck_fault_batched]}

    all_readings = [
        {
            "building_id": "Building_Alpha",
            "timestamp": (start_t + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "meter_value": 40.0 + (h * 2.5),
            "air_temp": 12.0,
        }
        for h in range(12)
    ]

    # Process all at once (unbatched)
    unbatched_result = injector_unbatched.transform_batch(all_readings)

    # Split into 3 batches of 4 readings each
    batch1 = all_readings[0:4]
    batch2 = all_readings[4:8]
    batch3 = all_readings[8:12]

    res1 = injector_batched.transform_batch(batch1)
    res2 = injector_batched.transform_batch(batch2)
    res3 = injector_batched.transform_batch(batch3)

    batched_result = res1 + res2 + res3

    assert len(unbatched_result) == len(batched_result)
    for r_unb, r_bat in zip(unbatched_result, batched_result):
        assert r_unb["timestamp"] == r_bat["timestamp"]
        assert r_unb["meter_value"] == r_bat["meter_value"]

    # Verify that the frozen value was maintained across all batches during the fault
    # The first reading was at 00:00 with value 40.0
    for item in batched_result[:11]:  # hours 0 through 10
        assert item["meter_value"] == 40.0
    # Hour 11 is outside the fault window, so it reverts to natural value: 40.0 + 11*2.5 = 67.5
    assert batched_result[11]["meter_value"] == 67.5


def test_spike_and_drift_transformations() -> None:
    """Verify spike jumps and linear drift adjustments."""
    t0 = datetime(2016, 2, 1, 0, 0, tzinfo=timezone.utc)
    t_end = datetime(2016, 2, 1, 4, 0, tzinfo=timezone.utc)

    spike_fault = Fault(
        building_id="Building_Alpha",
        fault_type=FaultType.SPIKE.value,
        start_time=t0,
        end_time=t_end,
        magnitude=3.0,
        severity_label="obvious",
        seed=1,
    )

    drift_fault = Fault(
        building_id="Building_Beta",
        fault_type=FaultType.DRIFT.value,
        start_time=t0,
        end_time=t_end,
        magnitude=0.40,  # +40% at end
        severity_label="obvious",
        seed=1,
    )

    injector = FaultInjector(seed=1)
    injector._faults_by_building = {
        "Building_Alpha": [spike_fault],
        "Building_Beta": [drift_fault],
    }

    batch = [
        {"building_id": "Building_Alpha", "timestamp": "2016-02-01T01:00:00Z", "meter_value": 20.0},
        # Halfway through drift window: +20%
        {"building_id": "Building_Beta", "timestamp": "2016-02-01T02:00:00Z", "meter_value": 100.0},
        # End of drift window: +40%
        {"building_id": "Building_Beta", "timestamp": "2016-02-01T04:00:00Z", "meter_value": 100.0},
    ]

    res = injector.transform_batch(batch)
    assert res[0]["meter_value"] == 60.0  # 20.0 * 3.0
    assert res[1]["meter_value"] == 120.0  # 100.0 * (1 + 0.40 * 0.5)
    assert res[2]["meter_value"] == 140.0  # 100.0 * (1 + 0.40 * 1.0)


def test_ground_truth_csv_export(multi_month_readings_df: pd.DataFrame, tmp_path: Path) -> None:
    """Verify ground-truth CSV format, affected_readings column, and file persistence."""
    injector = FaultInjector(seed=42, faults_per_building=2, baseline_days=30)
    faults = injector.plan_faults(multi_month_readings_df)
    out_file = tmp_path / "ground_truth.csv"

    injector.save_ground_truth(out_file)
    assert out_file.exists()

    truth_df = pd.read_csv(out_file)
    expected_cols = [
        "building_id",
        "fault_type",
        "start_time",
        "end_time",
        "magnitude",
        "severity_label",
        "seed",
        "affected_readings",
    ]
    assert list(truth_df.columns) == expected_cols
    assert len(truth_df) == len(faults)
    assert (truth_df["affected_readings"] > 0).all()
    assert set(truth_df["severity_label"].unique()).issubset({"subtle", "obvious"})
