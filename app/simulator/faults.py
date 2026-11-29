"""Synthetic fault injection engine with ground-truth generation and stateful batch streaming."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from app.core.logging import get_logger

logger = get_logger(__name__)


class FaultType(str, Enum):
    """Categorization of detectable building sensor/meter faults."""

    SPIKE = "spike"
    STUCK_SENSOR = "stuck_sensor"
    DRIFT = "drift"
    DROPOUT = "dropout"


class SeverityLabel(str, Enum):
    """Subjective detectability classification for fault evaluation."""

    SUBTLE = "subtle"
    OBVIOUS = "obvious"


@dataclass
class Fault:
    """Stateful representation of a planned fault injection interval."""

    building_id: str
    fault_type: str
    start_time: datetime
    end_time: datetime
    magnitude: float
    severity_label: str
    seed: int
    affected_readings: int = 0
    # State retained across batch boundaries (e.g. for stuck_sensor flatlines)
    _frozen_value: Optional[float] = None

    def is_active(self, ts: datetime) -> bool:
        """Check if timestamp falls within the fault's active interval."""
        return self.start_time <= ts <= self.end_time

    def apply(self, reading: Dict[str, Any], ts: datetime) -> Optional[Dict[str, Any]]:
        """Apply the fault to a single reading record.

        Args:
            reading: Dictionary representing the reading record.
            ts: Datetime of the reading.

        Returns:
            Optional[Dict[str, Any]]: Mutated reading record, or None if dropped (dropout).
        """
        raw_val = reading.get("meter_value")
        if raw_val is None:
            return reading

        mutated = reading.copy()

        if self.fault_type == FaultType.DROPOUT.value:
            # Dropout: row is omitted entirely from the stream
            return None

        elif self.fault_type == FaultType.SPIKE.value:
            # Sudden proportional jump
            mutated["meter_value"] = round(float(raw_val) * self.magnitude, 4)
            return mutated

        elif self.fault_type == FaultType.STUCK_SENSOR.value:
            # Freeze sensor value at first encountered reading, persisted across batches
            if self._frozen_value is None:
                self._frozen_value = float(raw_val)
            mutated["meter_value"] = self._frozen_value
            return mutated

        elif self.fault_type == FaultType.DRIFT.value:
            # Linear increase up to self.magnitude over fault duration
            total_duration = (self.end_time - self.start_time).total_seconds()
            elapsed = (ts - self.start_time).total_seconds()
            progress = max(0.0, min(1.0, elapsed / total_duration)) if total_duration > 0 else 1.0
            drift_factor = 1.0 + (self.magnitude * progress)
            mutated["meter_value"] = round(float(raw_val) * drift_factor, 4)
            return mutated

        return mutated


class FaultInjector:
    """Orchestrates reproducible fault planning, ground-truth logging, and stream mutation."""

    def __init__(
        self,
        seed: int = 42,
        faults_per_building: int = 3,
        baseline_days: int = 30,
    ) -> None:
        """Initialize the fault injector.

        Args:
            seed: Pseudo-random generator seed for strict reproducibility.
            faults_per_building: Target number of distinct faults to plan per building.
            baseline_days: Number of initial days preserved completely clean.
        """
        self.seed = seed
        self.faults_per_building = max(1, faults_per_building)
        self.baseline_days = max(0, baseline_days)
        self.rng = random.Random(seed)
        self.planned_faults: List[Fault] = []
        self._faults_by_building: Dict[str, List[Fault]] = {}

    def plan_faults(self, df: pd.DataFrame) -> List[Fault]:
        """Generate non-overlapping, parameterized faults after the clean baseline period.

        Args:
            df: Replay DataFrame with ['building_id', 'timestamp', 'meter_value'].

        Returns:
            List[Fault]: Chronologically planned faults.
        """
        if df.empty:
            logger.warning("Cannot plan faults: input DataFrame is empty.")
            return []

        logger.info(
            "Planning synthetic faults (seed=%d, faults_per_building=%d, baseline_days=%d)...",
            self.seed,
            self.faults_per_building,
            self.baseline_days,
        )

        # Parse timestamps into datetime series for analysis
        df_parsed = df.copy()
        if not pd.api.types.is_datetime64_any_dtype(df_parsed["timestamp"]):
            df_parsed["dt"] = pd.to_datetime(df_parsed["timestamp"])
        else:
            df_parsed["dt"] = df_parsed["timestamp"]

        # Ensure timezone-aware UTC
        if df_parsed["dt"].dt.tz is None:
            df_parsed["dt"] = df_parsed["dt"].dt.tz_localize(timezone.utc)
        else:
            df_parsed["dt"] = df_parsed["dt"].dt.tz_convert(timezone.utc)

        self.planned_faults = []
        self._faults_by_building = {}
        fault_types = [FaultType.SPIKE, FaultType.STUCK_SENSOR, FaultType.DRIFT, FaultType.DROPOUT]

        grouped = df_parsed.groupby("building_id")
        for b_id, group in grouped:
            min_ts: datetime = group["dt"].min()
            max_ts: datetime = group["dt"].max()
            baseline_end = min_ts + timedelta(days=self.baseline_days)

            available_duration = (max_ts - baseline_end).total_seconds()
            if available_duration < 86400:  # Need at least 1 day after baseline
                logger.warning(
                    "Building '%s' has insufficient data after %d-day baseline to inject faults.",
                    b_id,
                    self.baseline_days,
                )
                continue

            building_faults: List[Fault] = []
            building_timestamps: List[datetime] = group["dt"].tolist()

            # Schedule faults sequentially with guaranteed spacing
            current_cursor = baseline_end + timedelta(hours=self.rng.randint(6, 24))
            for _ in range(self.faults_per_building):
                if current_cursor >= max_ts - timedelta(days=1):
                    break

                f_type = self.rng.choice(fault_types)
                is_subtle = self.rng.random() < 0.5
                severity = SeverityLabel.SUBTLE if is_subtle else SeverityLabel.OBVIOUS

                fault_spec = self._create_fault_spec(
                    f_type=f_type,
                    severity=severity,
                    cursor=current_cursor,
                    max_ts=max_ts,
                    building_id=str(b_id),
                )
                if not fault_spec:
                    break

                # Count affected readings in dataset
                start_t, end_t, magnitude = fault_spec
                affected = sum(1 for t in building_timestamps if start_t <= t <= end_t)

                fault_obj = Fault(
                    building_id=str(b_id),
                    fault_type=f_type.value,
                    start_time=start_t,
                    end_time=end_t,
                    magnitude=magnitude,
                    severity_label=severity.value,
                    seed=self.seed,
                    affected_readings=affected,
                )
                building_faults.append(fault_obj)

                # Buffer spacing of 12-48 hours before next fault
                buffer_hours = self.rng.randint(12, 48)
                current_cursor = end_t + timedelta(hours=buffer_hours)

            self.planned_faults.extend(building_faults)
            self._faults_by_building[str(b_id)] = building_faults

        logger.info("Successfully planned %d faults across %d buildings.", len(self.planned_faults), len(self._faults_by_building))
        return self.planned_faults

    def _create_fault_spec(
        self,
        f_type: FaultType,
        severity: SeverityLabel,
        cursor: datetime,
        max_ts: datetime,
        building_id: str,
    ) -> Optional[Tuple[datetime, datetime, float]]:
        """Generate timing and magnitude parameters for a specific fault type."""
        start_time = cursor

        if f_type == FaultType.SPIKE:
            duration_hours = self.rng.randint(2, 6)
            end_time = start_time + timedelta(hours=duration_hours)
            if end_time > max_ts:
                return None
            magnitude = (
                round(self.rng.uniform(1.5, 2.0), 2)
                if severity == SeverityLabel.SUBTLE
                else round(self.rng.uniform(2.5, 4.0), 2)
            )
            return (start_time, end_time, magnitude)

        elif f_type == FaultType.STUCK_SENSOR:
            duration_hours = self.rng.randint(12, 48)
            end_time = start_time + timedelta(hours=duration_hours)
            if end_time > max_ts:
                return None
            magnitude = 1.0 if severity == SeverityLabel.SUBTLE else 0.0
            return (start_time, end_time, magnitude)

        elif f_type == FaultType.DRIFT:
            duration_days = self.rng.randint(5, 10)
            end_time = start_time + timedelta(days=duration_days)
            if end_time > max_ts:
                return None
            magnitude = (
                round(self.rng.uniform(0.10, 0.20), 2)
                if severity == SeverityLabel.SUBTLE
                else round(self.rng.uniform(0.25, 0.40), 2)
            )
            return (start_time, end_time, magnitude)

        elif f_type == FaultType.DROPOUT:
            duration_hours = (
                self.rng.randint(6, 10)
                if severity == SeverityLabel.SUBTLE
                else self.rng.randint(16, 24)
            )
            end_time = start_time + timedelta(hours=duration_hours)
            if end_time > max_ts:
                return None
            magnitude = 0.0
            return (start_time, end_time, magnitude)

        return None

    def save_ground_truth(self, out_path: Path) -> Path:
        """Export planned faults to ground-truth CSV with summary logging.

        Args:
            out_path: Path where ground_truth.csv will be written.

        Returns:
            Path: Resolved output CSV path.
        """
        out_path.parent.mkdir(parents=True, exist_ok=True)

        rows = []
        for f in self.planned_faults:
            rows.append(
                {
                    "building_id": f.building_id,
                    "fault_type": f.fault_type,
                    "start_time": f.start_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "end_time": f.end_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "magnitude": f.magnitude,
                    "severity_label": f.severity_label,
                    "seed": f.seed,
                    "affected_readings": f.affected_readings,
                }
            )

        truth_df = pd.DataFrame(rows)
        truth_df.to_csv(out_path, index=False)
        logger.info("Saved ground truth CSV (%d records) to: %s", len(truth_df), out_path)

        # Log formatted summary table
        self._log_summary_table(truth_df)
        return out_path

    def _log_summary_table(self, truth_df: pd.DataFrame) -> None:
        """Log a structured summary of planned faults by type and severity."""
        if truth_df.empty:
            logger.info("Ground truth summary: 0 faults planned.")
            return

        summary = (
            truth_df.groupby(["fault_type", "severity_label"])
            .agg(
                count=("building_id", "count"),
                total_affected=("affected_readings", "sum"),
            )
            .reset_index()
        )

        logger.info("================ GROUND TRUTH FAULT SUMMARY ================")
        logger.info(f"{'Fault Type':<16} | {'Severity':<10} | {'Count':<6} | {'Affected Rows':<14}")
        logger.info("------------------------------------------------------------")
        for _, row in summary.iterrows():
            logger.info(
                f"{row['fault_type']:<16} | {row['severity_label']:<10} | {row['count']:<6} | {row['total_affected']:<14}"
            )
        logger.info("============================================================")

    def transform_batch(self, batch_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Transform batch readings, applying active faults independently of batch boundaries.

        Args:
            batch_records: List of serialized reading dictionaries.

        Returns:
            List[Dict[str, Any]]: Mutated batch records with dropouts omitted.
        """
        transformed: List[Dict[str, Any]] = []

        for record in batch_records:
            b_id = record.get("building_id")
            ts_str = record.get("timestamp")
            if not b_id or not ts_str:
                transformed.append(record)
                continue

            # Parse ISO timestamp to timezone-aware UTC datetime
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))

            # Check if any fault is active for this building at timestamp ts
            building_faults = self._faults_by_building.get(b_id, [])
            active_fault = next((f for f in building_faults if f.is_active(ts)), None)

            if active_fault is not None:
                mutated_record = active_fault.apply(record, ts)
                if mutated_record is not None:
                    transformed.append(mutated_record)
                # If mutated_record is None, row dropped (FaultType.DROPOUT)
            else:
                transformed.append(record)

        return transformed
