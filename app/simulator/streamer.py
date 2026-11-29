"""Replay streaming engine delivering batched sensor readings with rate limiting and retries."""

from datetime import datetime
import time
from typing import Any, Callable, Dict, List, Optional

import httpx
import pandas as pd

from app.core.logging import get_logger

logger = get_logger(__name__)

# Type alias for batch transform callback (enabling fault injection in Phase 4)
BatchTransformCallback = Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]]


class ReplayStreamer:
    """Streaming controller for replaying telemetry to BuildingPulse ingestion endpoints."""

    def __init__(
        self,
        api_url: str = "http://localhost:8000/api/v1",
        batch_size: int = 100,
        speed: float = 3600.0,
        dry_run: bool = False,
        max_readings: Optional[int] = None,
        transform_callback: Optional[BatchTransformCallback] = None,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        """Initialize the replay streamer.

        Args:
            api_url: Base API URL or direct /readings endpoint.
            batch_size: Number of readings per HTTP POST payload.
            speed: Speed multiplier (simulated seconds per real second; 0 = immediate/no delay).
            dry_run: If True, log batches without transmitting HTTP requests.
            max_readings: Total reading count limit to send (CLI --limit).
            transform_callback: Optional hook to mutate batch records (for fault injection).
            max_retries: Number of retry attempts on network/server errors.
            backoff_factor: Multiplier for exponential backoff between retries.
            client: Optional pre-configured httpx.Client (useful for testing).
        """
        self.api_url = api_url.rstrip("/")
        if self.api_url.endswith("/readings"):
            self.endpoint = self.api_url
        else:
            self.endpoint = f"{self.api_url}/readings"

        self.batch_size = max(1, batch_size)
        self.speed = max(0.0, speed)
        self.dry_run = dry_run
        self.max_readings = max_readings
        self.transform_callback = transform_callback
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self._client = client

    def _clean_record(self, raw_record: Dict[str, Any]) -> Dict[str, Any]:
        """Convert NaN / float nulls to Python None for clean JSON serialization."""
        cleaned: Dict[str, Any] = {}
        for k, v in raw_record.items():
            if pd.isna(v):
                cleaned[k] = None
            else:
                cleaned[k] = v
        return cleaned

    def stream(self, df: pd.DataFrame) -> Dict[str, int]:
        """Stream the prepared readings DataFrame to the ingestion endpoint.

        Args:
            df: DataFrame containing ['building_id', 'timestamp', 'meter_value', 'air_temp'].

        Returns:
            Dict[str, int]: Aggregate streaming statistics.
        """
        stats = {
            "total_readings": 0,
            "batches_sent": 0,
            "inserted": 0,
            "skipped_duplicates": 0,
            "errors": 0,
        }

        if df.empty:
            logger.info("Replay dataset is empty. Nothing to stream.")
            return stats

        working_df = df
        if self.max_readings and self.max_readings > 0:
            working_df = working_df.iloc[: self.max_readings]
            logger.info("Applied limit: streaming first %d readings.", len(working_df))

        total_records = len(working_df)
        stats["total_readings"] = total_records
        logger.info(
            "Starting replay streaming: total=%d, batch_size=%d, speed=%.1fx, dry_run=%s",
            total_records,
            self.batch_size,
            self.speed,
            self.dry_run,
        )

        client = self._client or httpx.Client(timeout=30.0)
        previous_ts: Optional[datetime] = None

        try:
            for start_idx in range(0, total_records, self.batch_size):
                end_idx = min(start_idx + self.batch_size, total_records)
                chunk_df = working_df.iloc[start_idx:end_idx]

                raw_records = chunk_df.to_dict(orient="records")
                batch_records = [self._clean_record(r) for r in raw_records]

                # Optional transformation callback (Phase 4 fault injection hook)
                if self.transform_callback is not None:
                    batch_records = self.transform_callback(batch_records)

                # Simulated playback timing delay
                if self.speed > 0 and previous_ts is not None and batch_records:
                    current_ts = datetime.fromisoformat(batch_records[0]["timestamp"].replace("Z", "+00:00"))
                    delta_sim_seconds = max(0.0, (current_ts - previous_ts).total_seconds())
                    sleep_duration = delta_sim_seconds / self.speed
                    if sleep_duration > 0.001:
                        time.sleep(sleep_duration)

                if batch_records:
                    previous_ts = datetime.fromisoformat(batch_records[-1]["timestamp"].replace("Z", "+00:00"))

                # Ingest or Dry Run
                if self.dry_run:
                    stats["batches_sent"] += 1
                    stats["inserted"] += len(batch_records)
                    logger.info(
                        "[DRY-RUN] Processed batch %d (records %d-%d of %d) -> %s",
                        stats["batches_sent"],
                        start_idx + 1,
                        end_idx,
                        total_records,
                        batch_records[0]["timestamp"] if batch_records else "",
                    )
                else:
                    self._send_batch_with_retries(client, batch_records, stats)

            logger.info(
                "Replay streaming finished: batches=%d, inserted=%d, skipped=%d, errors=%d",
                stats["batches_sent"],
                stats["inserted"],
                stats["skipped_duplicates"],
                stats["errors"],
            )
            return stats
        finally:
            if self._client is None:
                client.close()

    def _send_batch_with_retries(
        self,
        client: httpx.Client,
        batch_records: List[Dict[str, Any]],
        stats: Dict[str, int],
    ) -> None:
        """Send a single batch to the ingestion API with retry backoff."""
        for attempt in range(1, self.max_retries + 1):
            try:
                response = client.post(self.endpoint, json=batch_records)
                if response.status_code == 201:
                    result = response.json()
                    stats["batches_sent"] += 1
                    stats["inserted"] += result.get("inserted", 0)
                    stats["skipped_duplicates"] += result.get("skipped_duplicates", 0)
                    return
                elif response.status_code >= 500:
                    logger.warning(
                        "API returned server error %d. Attempt %d/%d.",
                        response.status_code,
                        attempt,
                        self.max_retries,
                    )
                else:
                    logger.error(
                        "API returned client error %d: %s. Batch aborted.",
                        response.status_code,
                        response.text,
                    )
                    stats["errors"] += len(batch_records)
                    return
            except (httpx.RequestError, httpx.TimeoutException) as exc:
                logger.warning(
                    "Network error communicating with API at %s: %s. Attempt %d/%d.",
                    self.endpoint,
                    exc,
                    attempt,
                    self.max_retries,
                )

            if attempt < self.max_retries:
                delay = self.backoff_factor * (2 ** (attempt - 1))
                logger.info("Backing off for %.1f seconds before retry...", delay)
                time.sleep(delay)
            else:
                logger.error(
                    "Exceeded max retries (%d) for batch of %d records.",
                    self.max_retries,
                    len(batch_records),
                )
                stats["errors"] += len(batch_records)
