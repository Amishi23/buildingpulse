"""Tests for the /readings ingestion endpoint."""

from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Building, Reading


def test_ingest_single_reading_success(
    client: TestClient, sample_building: Building
) -> None:
    """Verify posting a single valid reading creates the record and returns 201."""
    payload = {
        "building_id": sample_building.building_id,
        "timestamp": "2026-03-01T10:00:00Z",
        "meter_value": 45.2,
        "air_temp": 21.0,
    }
    response = client.post("/readings", json=payload)
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["building_id"] == sample_building.building_id
    assert data["meter_value"] == 45.2
    assert data["air_temp"] == 21.0
    assert "id" in data


def test_ingest_single_reading_unknown_building(client: TestClient) -> None:
    """Verify posting a single reading for non-existent building returns 404."""
    payload = {
        "building_id": "Ghost_Building_999",
        "timestamp": "2026-03-01T10:00:00Z",
        "meter_value": 100.0,
    }
    response = client.post("/readings", json=payload)
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "not found" in response.json()["detail"].lower()


def test_ingest_single_reading_duplicate_conflict(
    client: TestClient, sample_building: Building
) -> None:
    """Verify posting a duplicate reading returns 409 Conflict."""
    payload = {
        "building_id": sample_building.building_id,
        "timestamp": "2026-03-01T10:00:00Z",
        "meter_value": 45.2,
    }
    res1 = client.post("/readings", json=payload)
    assert res1.status_code == status.HTTP_201_CREATED

    # Attempt duplicate
    res2 = client.post("/readings", json=payload)
    assert res2.status_code == status.HTTP_409_CONFLICT
    assert "already exists" in res2.json()["detail"].lower()


def test_ingest_batch_readings_success(
    client: TestClient, sample_building: Building
) -> None:
    """Verify posting a list of readings succeeds and reports counts."""
    batch = [
        {
            "building_id": sample_building.building_id,
            "timestamp": f"2026-03-01T{h:02d}:00:00Z",
            "meter_value": float(h * 10),
            "air_temp": 15.0 + h,
        }
        for h in range(5)
    ]
    response = client.post("/readings", json=batch)
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["total"] == 5
    assert data["inserted"] == 5
    assert data["skipped_duplicates"] == 0


def test_ingest_batch_skips_internal_and_db_duplicates(
    client: TestClient, sample_building: Building
) -> None:
    """Verify batch ingest skips duplicates already in DB and repeated in the payload."""
    # First ingest one reading
    initial = {
        "building_id": sample_building.building_id,
        "timestamp": "2026-03-01T00:00:00Z",
        "meter_value": 10.0,
    }
    res_init = client.post("/readings", json=initial)
    assert res_init.status_code == status.HTTP_201_CREATED

    # Batch with:
    # 1. 2026-03-01T00:00:00Z (duplicate of existing in DB)
    # 2. 2026-03-01T01:00:00Z (new)
    # 3. 2026-03-01T01:00:00Z (duplicate within batch)
    # 4. 2026-03-01T02:00:00Z (new)
    batch = [
        {
            "building_id": sample_building.building_id,
            "timestamp": "2026-03-01T00:00:00Z",
            "meter_value": 10.0,
        },
        {
            "building_id": sample_building.building_id,
            "timestamp": "2026-03-01T01:00:00Z",
            "meter_value": 20.0,
        },
        {
            "building_id": sample_building.building_id,
            "timestamp": "2026-03-01T01:00:00Z",
            "meter_value": 25.0,
        },
        {
            "building_id": sample_building.building_id,
            "timestamp": "2026-03-01T02:00:00Z",
            "meter_value": 30.0,
        },
    ]
    response = client.post("/readings", json=batch)
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["total"] == 4
    assert data["inserted"] == 2
    assert data["skipped_duplicates"] == 2


def test_ingest_batch_unknown_building_rejected(
    client: TestClient, sample_building: Building
) -> None:
    """Verify batch with unknown building_id is rejected with 422."""
    batch = [
        {
            "building_id": sample_building.building_id,
            "timestamp": "2026-03-01T10:00:00Z",
            "meter_value": 15.0,
        },
        {
            "building_id": "Ghost_Building_X",
            "timestamp": "2026-03-01T11:00:00Z",
            "meter_value": 20.0,
        },
    ]
    response = client.post("/readings", json=batch)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert "unknown building_id" in response.json()["detail"].lower()


def test_ingest_empty_batch(client: TestClient) -> None:
    """Verify submitting an empty batch returns zero counts gracefully."""
    response = client.post("/readings", json=[])
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["total"] == 0
    assert data["inserted"] == 0
    assert data["skipped_duplicates"] == 0
