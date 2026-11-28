"""Tests for scripts/load_buildings.py."""

from pathlib import Path
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Building
from scripts.load_buildings import (
    load_buildings_from_csv,
    parse_float,
    parse_str,
)


def test_parsing_helpers() -> None:
    """Test parse_float and parse_str helper functions."""
    assert parse_float("123.45") == 123.45
    assert parse_float("  0.0  ") == 0.0
    assert parse_float("") is None
    assert parse_float("   ") is None
    assert parse_float(None) is None
    assert parse_float("invalid_number") is None

    assert parse_str("  Hello  ") == "Hello"
    assert parse_str("") is None
    assert parse_str("   ") is None
    assert parse_str(None) is None


def test_load_buildings_from_csv_temp_file(tmp_path: Path, db_session: Session) -> None:
    """Test loading buildings from a synthetic CSV into the database."""
    test_csv = tmp_path / "test_metadata.csv"
    test_csv.write_text(
        "building_id,site_id,primaryspaceusage,sqm,sqft,lat,lng,timezone\n"
        "B_Alpha,Site_1,Office,500.0,5382.0,37.77,-122.41,America/Los_Angeles\n"
        "B_Beta,Site_1,Retail,250.0,2691.0,,,America/Los_Angeles\n"
        ",Site_2,Education,,,,,America/New_York\n",  # missing building_id
        encoding="utf-8",
    )

    stats = load_buildings_from_csv(test_csv, batch_size=2)
    assert stats["processed"] == 3
    assert stats["loaded"] == 2
    assert stats["skipped"] == 1

    # Verify idempotence on second run
    stats_repeat = load_buildings_from_csv(test_csv, batch_size=2)
    assert stats_repeat["loaded"] == 2


def test_load_buildings_file_not_found(tmp_path: Path) -> None:
    """Test that attempting to load a missing CSV file raises FileNotFoundError."""
    missing = tmp_path / "does_not_exist.csv"
    with pytest.raises(FileNotFoundError):
        load_buildings_from_csv(missing)
