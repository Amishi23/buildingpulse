"""Tests for the /buildings endpoints."""

from datetime import datetime, timezone
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Building, Reading


def test_list_buildings_empty(client: TestClient) -> None:
    """Verify /buildings returns an empty list when no buildings are registered."""
    response = client.get("/buildings")
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == []


def test_list_buildings_with_data_and_filter(
    client: TestClient, db_session: Session
) -> None:
    """Verify /buildings lists buildings and correctly filters by site_id."""
    b1 = Building(building_id="B1", site_id="Campus_A", sqm=100.0)
    b2 = Building(building_id="B2", site_id="Campus_A", sqm=200.0)
    b3 = Building(building_id="B3", site_id="Campus_B", sqm=300.0)
    db_session.add_all([b1, b2, b3])
    db_session.commit()

    # List all
    res_all = client.get("/buildings")
    assert res_all.status_code == status.HTTP_200_OK
    assert len(res_all.json()) == 3

    # Filter by site_id
    res_filtered = client.get("/buildings?site_id=Campus_A")
    assert res_filtered.status_code == status.HTTP_200_OK
    data = res_filtered.json()
    assert len(data) == 2
    assert {b["building_id"] for b in data} == {"B1", "B2"}

    # Pagination: limit and offset
    res_page = client.get("/buildings?limit=2&offset=1")
    assert res_page.status_code == status.HTTP_200_OK
    page_data = res_page.json()
    assert len(page_data) == 2
    assert page_data[0]["building_id"] == "B2"
    assert page_data[1]["building_id"] == "B3"


def test_get_building_by_id_success(
    client: TestClient, sample_building: Building
) -> None:
    """Verify /buildings/{id} retrieves the correct building details."""
    response = client.get(f"/buildings/{sample_building.building_id}")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["building_id"] == sample_building.building_id
    assert data["site_id"] == sample_building.site_id
    assert data["sqm"] == sample_building.sqm


def test_get_building_by_id_not_found(client: TestClient) -> None:
    """Verify /buildings/{id} returns 404 for unknown building_id."""
    response = client.get("/buildings/non_existent_building_xyz")
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert "not found" in response.json()["detail"].lower()


def test_get_building_readings_not_found(client: TestClient) -> None:
    """Verify /buildings/{id}/readings returns 404 if building does not exist."""
    response = client.get("/buildings/unknown_building/readings")
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_get_building_readings_with_filters(
    client: TestClient, sample_building: Building, db_session: Session
) -> None:
    """Verify /buildings/{id}/readings with time filters and pagination."""
    # Seed 3 readings at different timestamps
    r1 = Reading(
        building_id=sample_building.building_id,
        timestamp=datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc),
        meter_value=50.0,
        air_temp=15.0,
    )
    r2 = Reading(
        building_id=sample_building.building_id,
        timestamp=datetime(2026, 1, 1, 11, 0, tzinfo=timezone.utc),
        meter_value=60.0,
        air_temp=16.5,
    )
    r3 = Reading(
        building_id=sample_building.building_id,
        timestamp=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc),
        meter_value=70.0,
        air_temp=18.0,
    )
    db_session.add_all([r1, r2, r3])
    db_session.commit()

    # Query all readings for building
    res = client.get(f"/buildings/{sample_building.building_id}/readings")
    assert res.status_code == status.HTTP_200_OK
    assert len(res.json()) == 3

    # Filter with start and end
    res_range = client.get(
        f"/buildings/{sample_building.building_id}/readings"
        "?start=2026-01-01T10:30:00Z&end=2026-01-01T11:30:00Z"
    )
    assert res_range.status_code == status.HTTP_200_OK
    range_data = res_range.json()
    assert len(range_data) == 1
    assert range_data[0]["meter_value"] == 60.0

    # Pagination: limit and offset
    res_paged = client.get(
        f"/buildings/{sample_building.building_id}/readings?limit=1&offset=1"
    )
    assert res_paged.status_code == status.HTTP_200_OK
    paged_data = res_paged.json()
    assert len(paged_data) == 1
    assert paged_data[0]["meter_value"] == 60.0
