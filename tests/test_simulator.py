"""Unit and integration tests for the telemetry replay simulator."""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch
import httpx
import pandas as pd
import pytest

from app.simulator.loader import (
    get_available_building_columns,
    get_candidate_buildings,
    load_and_melt_electricity,
    load_building_site_map,
    load_weather_data,
    prepare_replay_frame,
    select_best_buildings,
)
from app.simulator.streamer import ReplayStreamer
from scripts.replay import main as replay_main


@pytest.fixture
def sample_dataset_files(tmp_path: Path) -> Dict[str, Path]:
    """Create synthetic metadata, electricity, and weather CSV files for testing."""
    metadata_csv = tmp_path / "metadata.csv"
    metadata_csv.write_text(
        "building_id,site_id,primaryspaceusage,sqm,sqft,lat,lng,timezone\n"
        "Office_A,Site_1,Office,1000,10764,37.7,-122.4,America/Los_Angeles\n"
        "Edu_B,Site_1,Education,2000,21528,37.7,-122.4,America/Los_Angeles\n"
        "Retail_C,Site_2,Retail,500,5382,40.7,-74.0,America/New_York\n"
        "Office_D,Site_2,Office,1500,16146,40.7,-74.0,America/New_York\n",
        encoding="utf-8",
    )

    electricity_csv = tmp_path / "electricity.csv"
    electricity_csv.write_text(
        "timestamp,Office_A,Edu_B,Retail_C,Office_D\n"
        "2016-01-01 00:00:00,10.5,50.0,5.0,0.0\n"
        "2016-01-01 01:00:00,11.0,52.0,6.0,\n"  # Office_D missing (blank)
        "2016-01-01 02:00:00,12.0,,7.0,0.0\n"   # Edu_B missing (blank)
        "2016-01-01 03:00:00,12.5,55.0,8.0,0.0\n"
        "2016-01-01 04:00:00,13.0,56.0,9.0,1.5\n",
        encoding="utf-8",
    )

    weather_csv = tmp_path / "weather.csv"
    weather_csv.write_text(
        "timestamp,site_id,airTemperature\n"
        "2016-01-01 00:00:00,Site_1,15.2\n"
        "2016-01-01 01:00:00,Site_1,14.8\n"
        "2016-01-01 02:00:00,Site_1,14.5\n"
        "2016-01-01 03:00:00,Site_1,14.1\n"
        "2016-01-01 04:00:00,Site_1,13.9\n"
        "2016-01-01 00:00:00,Site_2,20.0\n",
        encoding="utf-8",
    )

    return {
        "metadata": metadata_csv,
        "electricity": electricity_csv,
        "weather": weather_csv,
    }


def test_get_available_building_columns(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify available building columns are extracted without loading rows."""
    cols = get_available_building_columns(sample_dataset_files["electricity"])
    assert cols == {"Office_A", "Edu_B", "Retail_C", "Office_D"}


def test_get_candidate_buildings(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify only Office and Education buildings are identified as candidates."""
    candidates = get_candidate_buildings(sample_dataset_files["metadata"])
    assert "Office_A" in candidates
    assert "Edu_B" in candidates
    assert "Office_D" in candidates
    assert "Retail_C" not in candidates  # Retail is excluded


def test_select_best_buildings(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify data-driven selection ranks buildings by highest proportion of non-zero readings."""
    selected = select_best_buildings(
        metadata_path=sample_dataset_files["metadata"],
        electricity_path=sample_dataset_files["electricity"],
        count=2,
        sample_rows=10,
    )
    # Office_A has 5/5 valid readings (100%), Edu_B has 4/5 (80%), Office_D has only 1/5 non-zero (20%)
    assert selected == ["Office_A", "Edu_B"]


def test_select_best_buildings_no_match(tmp_path: Path) -> None:
    """Verify ValueError is raised if no eligible buildings are found."""
    meta = tmp_path / "meta_empty.csv"
    meta.write_text("building_id,site_id,primaryspaceusage\n", encoding="utf-8")
    elec = tmp_path / "elec_empty.csv"
    elec.write_text("timestamp\n", encoding="utf-8")
    with pytest.raises(ValueError):
        select_best_buildings(meta, elec)


def test_load_and_melt_electricity(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify wide format melts to long format, drops NaN, and preserves valid 0.0 readings."""
    df_long = load_and_melt_electricity(
        electricity_path=sample_dataset_files["electricity"],
        building_ids=["Office_A", "Office_D"],
        start_date="2016-01-01 00:00:00",
        hours=3,
    )
    # Window covers hours 00, 01, 02 (3 hours)
    # Office_A has readings for all 3 hours (10.5, 11.0, 12.0)
    # Office_D has 0.0 at 00, blank (dropped) at 01, 0.0 at 02
    assert len(df_long) == 5  # 3 from Office_A + 2 from Office_D
    assert set(df_long["building_id"].unique()) == {"Office_A", "Office_D"}
    # Ensure NaN was not converted to 0
    assert not df_long["meter_value"].isna().any()


def test_load_weather_data(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify weather data is filtered by site and time window."""
    weather_df = load_weather_data(
        weather_path=sample_dataset_files["weather"],
        site_ids={"Site_1"},
        start_date="2016-01-01 00:00:00",
        hours=2,
    )
    assert len(weather_df) == 2
    assert (weather_df["site_id"] == "Site_1").all()
    assert list(weather_df["air_temp"]) == [15.2, 14.8]


def test_prepare_replay_frame(sample_dataset_files: Dict[str, Path]) -> None:
    """Verify joined DataFrame output is clean, chronologically sorted, and formatted."""
    elec_df = load_and_melt_electricity(
        electricity_path=sample_dataset_files["electricity"],
        building_ids=["Office_A"],
    )
    weather_df = load_weather_data(
        weather_path=sample_dataset_files["weather"],
        site_ids={"Site_1"},
    )
    site_map = {"Office_A": "Site_1"}

    result_df = prepare_replay_frame(elec_df, weather_df, site_map)
    assert isinstance(result_df, pd.DataFrame)
    assert list(result_df.columns) == ["building_id", "timestamp", "meter_value", "air_temp"]
    assert len(result_df) == 5
    # Verify ISO timestamp formatting
    assert result_df["timestamp"].iloc[0] == "2016-01-01T00:00:00Z"
    assert result_df["air_temp"].iloc[0] == 15.2


def test_prepare_replay_frame_empty() -> None:
    """Verify empty input returns empty DataFrame with correct columns."""
    empty_df = prepare_replay_frame(pd.DataFrame(), pd.DataFrame(), {})
    assert empty_df.empty
    assert list(empty_df.columns) == ["building_id", "timestamp", "meter_value", "air_temp"]


def test_replay_streamer_dry_run() -> None:
    """Verify dry-run mode processes batches and applies max reading limits without HTTP calls."""
    data = [
        {
            "building_id": "Office_A",
            "timestamp": f"2016-01-01T{h:02d}:00:00Z",
            "meter_value": 10.0 + h,
            "air_temp": 15.0,
        }
        for h in range(10)
    ]
    df = pd.DataFrame(data)

    streamer = ReplayStreamer(
        api_url="http://localhost:8000/api/v1/readings",
        batch_size=3,
        speed=0.0,
        dry_run=True,
        max_readings=7,
    )

    stats = streamer.stream(df)
    assert stats["total_readings"] == 7
    assert stats["batches_sent"] == 3  # ceil(7 / 3) = 3 batches (3, 3, 1)
    assert stats["inserted"] == 7
    assert stats["errors"] == 0


def test_replay_streamer_empty_df() -> None:
    """Verify streamer gracefully handles an empty DataFrame."""
    streamer = ReplayStreamer(dry_run=True)
    stats = streamer.stream(pd.DataFrame())
    assert stats["total_readings"] == 0
    assert stats["batches_sent"] == 0


def test_replay_streamer_speed_pacing() -> None:
    """Verify speed pacing calculates delay between simulated timestamps."""
    data = [
        {"building_id": "Office_A", "timestamp": "2016-01-01T00:00:00Z", "meter_value": 10.0, "air_temp": 15.0},
        {"building_id": "Office_A", "timestamp": "2016-01-01T01:00:00Z", "meter_value": 12.0, "air_temp": 15.0},
    ]
    df = pd.DataFrame(data)

    streamer = ReplayStreamer(
        batch_size=1,
        speed=360000.0,  # very high speed so sleep is tiny fraction of ms
        dry_run=True,
    )
    stats = streamer.stream(df)
    assert stats["batches_sent"] == 2


def test_replay_streamer_transform_callback() -> None:
    """Verify transform callback hook enables modifying batch records (fault injection)."""
    data = [
        {"building_id": "Office_A", "timestamp": "2016-01-01T00:00:00Z", "meter_value": 10.0, "air_temp": 15.0},
        {"building_id": "Office_A", "timestamp": "2016-01-01T01:00:00Z", "meter_value": 12.0, "air_temp": 15.0},
    ]
    df = pd.DataFrame(data)

    def inject_spike(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for r in records:
            r["meter_value"] = r["meter_value"] * 10.0  # simulate massive spike
        return records

    captured_batches: List[List[Dict[str, Any]]] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        import json
        payload = json.loads(request.content.decode())
        captured_batches.append(payload)
        return httpx.Response(201, json={"inserted": len(payload), "skipped_duplicates": 0, "total": len(payload)})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))

    streamer = ReplayStreamer(
        api_url="http://mock-api/api/v1",
        batch_size=2,
        speed=0.0,
        dry_run=False,
        transform_callback=inject_spike,
        client=mock_client,
    )

    stats = streamer.stream(df)
    assert stats["inserted"] == 2
    assert len(captured_batches) == 1
    assert captured_batches[0][0]["meter_value"] == 100.0
    assert captured_batches[0][1]["meter_value"] == 120.0


def test_replay_streamer_retries_on_transient_error() -> None:
    """Verify streamer retries on server 500 error and recovers."""
    data = [{"building_id": "Office_A", "timestamp": "2016-01-01T00:00:00Z", "meter_value": 10.0, "air_temp": 15.0}]
    df = pd.DataFrame(data)

    attempts = {"count": 0}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(500, text="Internal Server Error")
        return httpx.Response(201, json={"inserted": 1, "skipped_duplicates": 0, "total": 1})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))

    streamer = ReplayStreamer(
        api_url="http://mock-api",
        speed=0.0,
        max_retries=3,
        backoff_factor=0.01,
        client=mock_client,
    )

    stats = streamer.stream(df)
    assert attempts["count"] == 2
    assert stats["inserted"] == 1
    assert stats["errors"] == 0


def test_replay_streamer_client_error_aborts_batch() -> None:
    """Verify client 400 error logs error and increments error count."""
    data = [{"building_id": "Office_A", "timestamp": "2016-01-01T00:00:00Z", "meter_value": 10.0, "air_temp": 15.0}]
    df = pd.DataFrame(data)

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="Bad Request")

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))

    streamer = ReplayStreamer(
        api_url="http://mock-api",
        speed=0.0,
        max_retries=1,
        client=mock_client,
    )

    stats = streamer.stream(df)
    assert stats["errors"] == 1
    assert stats["inserted"] == 0


def test_replay_streamer_network_error_exhaustion() -> None:
    """Verify network error retries until exhaustion and logs failure."""
    data = [{"building_id": "Office_A", "timestamp": "2016-01-01T00:00:00Z", "meter_value": 10.0, "air_temp": 15.0}]
    df = pd.DataFrame(data)

    def mock_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_handler))

    streamer = ReplayStreamer(
        api_url="http://mock-api",
        speed=0.0,
        max_retries=2,
        backoff_factor=0.01,
        client=mock_client,
    )

    stats = streamer.stream(df)
    assert stats["errors"] == 1
    assert stats["inserted"] == 0


def test_scripts_replay_cli(sample_dataset_files: Dict[str, Path]) -> None:
    """Test full CLI replay script in dry-run mode with synthetic data directory."""
    test_args = [
        "scripts/replay.py",
        "--data-dir", str(sample_dataset_files["metadata"].parent),
        "--count", "2",
        "--start-date", "2016-01-01",
        "--hours", "2",
        "--batch-size", "2",
        "--speed", "0",
        "--dry-run",
    ]
    with patch("sys.argv", test_args):
        exit_code = replay_main()
        assert exit_code == 0
