"""Data extraction, quality scoring, and preparation logic for telemetry replay."""

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd

from app.core.logging import get_logger

logger = get_logger(__name__)


def get_available_building_columns(electricity_path: Path) -> Set[str]:
    """Retrieve column names from electricity.csv header without loading data rows."""
    with open(electricity_path, mode="r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        header = next(reader)
        # Exclude timestamp column
        return set(header[1:])


def get_candidate_buildings(metadata_path: Path) -> Dict[str, Dict[str, str]]:
    """Find Office and Education buildings from metadata.csv.

    Returns:
        Dict[str, Dict[str, str]]: Map of building_id to metadata attributes (site_id, usage).
    """
    candidates: Dict[str, Dict[str, str]] = {}
    with open(metadata_path, mode="r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            b_id = row.get("building_id", "").strip()
            usage = row.get("primaryspaceusage", "").strip()
            site = row.get("site_id", "").strip()
            if b_id and usage in ("Office", "Education"):
                candidates[b_id] = {
                    "site_id": site,
                    "primaryspaceusage": usage,
                }
    return candidates


def select_best_buildings(
    metadata_path: Path,
    electricity_path: Path,
    count: int = 5,
    sample_rows: int = 2000,
) -> List[str]:
    """Select Office/Education buildings with the lowest proportion of NaN and zero readings.

    Args:
        metadata_path: Path to metadata.csv.
        electricity_path: Path to electricity.csv.
        count: Number of top buildings to select.
        sample_rows: Number of initial rows to evaluate for data density.

    Returns:
        List[str]: List of top-scoring building identifiers.
    """
    logger.info("Discovering candidate Office and Education buildings...")
    candidates = get_candidate_buildings(metadata_path)
    available_cols = get_available_building_columns(electricity_path)

    # Eligible buildings present in both metadata and electricity headers
    eligible_ids = sorted(list(set(candidates.keys()) & available_cols))
    if not eligible_ids:
        logger.error("No eligible Office/Education buildings found in both metadata and electricity datasets.")
        raise ValueError("No matching Office/Education buildings available in electricity.csv")

    logger.info(
        "Evaluating data quality across %d candidate buildings over sample of %d rows...",
        len(eligible_ids),
        sample_rows,
    )

    # Read sample rows using usecols for candidates
    sample_cols = ["timestamp"] + eligible_ids
    sample_df = pd.read_csv(electricity_path, usecols=sample_cols, nrows=sample_rows)

    scores: List[Tuple[str, float, str, str]] = []
    total_evaluated = len(sample_df)

    for b_id in eligible_ids:
        series = pd.to_numeric(sample_df[b_id], errors="coerce")
        # Count non-null and greater than 0
        valid_count = int(((series.notna()) & (series > 0)).sum())
        valid_ratio = valid_count / total_evaluated if total_evaluated > 0 else 0.0

        meta = candidates[b_id]
        scores.append((b_id, valid_ratio, meta["primaryspaceusage"], meta["site_id"]))

    # Sort descending by valid reading ratio
    scores.sort(key=lambda item: item[1], reverse=True)
    selected = scores[:count]

    logger.info("Selected %d highest-quality buildings based on non-zero density:", len(selected))
    for b_id, ratio, usage, site in selected:
        logger.info(
            "  -> Building '%s' (type: %s, site: %s, valid data: %.1f%% non-zero)",
            b_id,
            usage,
            site,
            ratio * 100.0,
        )

    return [item[0] for item in selected]


def load_building_site_map(metadata_path: Path, building_ids: Set[str]) -> Dict[str, str]:
    """Extract site_id mapping for specified buildings from metadata.csv."""
    site_map: Dict[str, str] = {}
    with open(metadata_path, mode="r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for row in reader:
            b_id = row.get("building_id", "").strip()
            if b_id in building_ids:
                site_map[b_id] = row.get("site_id", "").strip()
    return site_map


def load_and_melt_electricity(
    electricity_path: Path,
    building_ids: List[str],
    start_date: Optional[str] = None,
    hours: Optional[int] = None,
) -> pd.DataFrame:
    """Read specific building columns from wide electricity.csv, filter by time, and melt to long format.

    Args:
        electricity_path: Path to electricity.csv.
        building_ids: List of building IDs to load.
        start_date: Optional ISO start timestamp (inclusive).
        hours: Optional duration in hours from start_date.

    Returns:
        pd.DataFrame: Long-form DataFrame with columns ['timestamp', 'building_id', 'meter_value'].
    """
    logger.info("Loading electricity data for %d buildings with usecols...", len(building_ids))
    usecols = ["timestamp"] + building_ids
    df = pd.read_csv(electricity_path, usecols=usecols)

    # Standardize timestamp to datetime
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    if start_date:
        start_dt = pd.to_datetime(start_date)
        df = df[df["timestamp"] >= start_dt]
        logger.info("Filtered start timestamp >= %s (remaining rows: %d)", start_dt, len(df))

        if hours and hours > 0:
            end_dt = start_dt + pd.Timedelta(hours=hours)
            df = df[df["timestamp"] < end_dt]
            logger.info("Filtered end timestamp < %s (remaining rows: %d)", end_dt, len(df))

    # Melt from wide to long format
    df_long = df.melt(
        id_vars=["timestamp"],
        value_vars=building_ids,
        var_name="building_id",
        value_name="meter_value",
    )

    # Convert meter_value to numeric and drop NaN (never convert NaN to 0)
    df_long["meter_value"] = pd.to_numeric(df_long["meter_value"], errors="coerce")
    initial_len = len(df_long)
    df_long = df_long.dropna(subset=["meter_value"])
    dropped_nans = initial_len - len(df_long)
    if dropped_nans > 0:
        logger.info("Dropped %d NaN / invalid meter readings (never zero-filled).", dropped_nans)

    return df_long


def load_weather_data(
    weather_path: Path,
    site_ids: Set[str],
    start_date: Optional[str] = None,
    hours: Optional[int] = None,
) -> pd.DataFrame:
    """Load outdoor air temperature from weather.csv filtered for specific sites.

    Args:
        weather_path: Path to weather.csv.
        site_ids: Target sites to retain.
        start_date: Optional start timestamp.
        hours: Optional duration in hours.

    Returns:
        pd.DataFrame: Weather DataFrame with columns ['timestamp', 'site_id', 'air_temp'].
    """
    logger.info("Loading weather data for sites: %s...", ", ".join(sorted(site_ids)))
    usecols = ["timestamp", "site_id", "airTemperature"]
    df = pd.read_csv(weather_path, usecols=usecols)

    df = df[df["site_id"].isin(site_ids)].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    if start_date:
        start_dt = pd.to_datetime(start_date)
        df = df[df["timestamp"] >= start_dt]
        if hours and hours > 0:
            end_dt = start_dt + pd.Timedelta(hours=hours)
            df = df[df["timestamp"] < end_dt]

    df["air_temp"] = pd.to_numeric(df["airTemperature"], errors="coerce")
    return df[["timestamp", "site_id", "air_temp"]]


def prepare_replay_frame(
    electricity_df: pd.DataFrame,
    weather_df: pd.DataFrame,
    site_map: Dict[str, str],
) -> pd.DataFrame:
    """Join electricity telemetry with ambient weather temperature by site and timestamp.

    Args:
        electricity_df: Long-form electricity DataFrame with ['timestamp', 'building_id', 'meter_value'].
        weather_df: Weather DataFrame with ['timestamp', 'site_id', 'air_temp'].
        site_map: Dictionary mapping building_id to site_id.

    Returns:
        pd.DataFrame: Clean, plain DataFrame with columns:
                      ['building_id', 'timestamp', 'meter_value', 'air_temp'].
    """
    if electricity_df.empty:
        return pd.DataFrame(columns=["building_id", "timestamp", "meter_value", "air_temp"])

    merged = electricity_df.copy()
    merged["site_id"] = merged["building_id"].map(site_map)

    # Left join weather on site_id and timestamp
    merged = pd.merge(
        merged,
        weather_df,
        on=["site_id", "timestamp"],
        how="left",
    )

    # Sort chronologically by timestamp, then building_id
    merged = merged.sort_values(by=["timestamp", "building_id"]).reset_index(drop=True)

    # Format timestamp to ISO 8601 string
    merged["timestamp"] = merged["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    output_df = merged[["building_id", "timestamp", "meter_value", "air_temp"]].copy()
    logger.info("Prepared replay dataset containing %d readings.", len(output_df))
    return output_df
