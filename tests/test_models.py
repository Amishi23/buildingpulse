"""Unit tests for SQLAlchemy models in app.db.models."""

from datetime import datetime, timezone
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Alert,
    AlertSeverity,
    AlertStatus,
    Building,
    CaseHistory,
    CaseStatus,
    Reading,
    ServiceCase,
)


def test_building_creation_and_repr(db_session: Session) -> None:
    """Test creating and persisting a Building entity."""
    building = Building(
        building_id="Panther_lodging_Dean",
        site_id="Panther",
        primaryspaceusage="Lodging/residential",
        sqm=508.8,
        sqft=5477.0,
        lat=28.517688,
        lng=-81.379038,
        timezone="America/New_York",
    )
    db_session.add(building)
    db_session.commit()

    saved = db_session.get(Building, "Panther_lodging_Dean")
    assert saved is not None
    assert saved.site_id == "Panther"
    assert saved.sqm == 508.8
    assert "Panther_lodging_Dean" in repr(saved)


def test_reading_creation_and_constraints(db_session: Session, sample_building: Building) -> None:
    """Test Reading entity creation and unique constraint on (building_id, timestamp)."""
    ts = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    reading = Reading(
        building_id=sample_building.building_id,
        timestamp=ts,
        meter_value=42.5,
        air_temp=19.4,
    )
    db_session.add(reading)
    db_session.commit()

    saved_reading = db_session.get(Reading, reading.id)
    assert saved_reading is not None
    assert saved_reading.meter_value == 42.5
    assert saved_reading.air_temp == 19.4
    assert saved_reading.building.building_id == sample_building.building_id
    assert "Reading" in repr(saved_reading)

    # Test UniqueConstraint violation for duplicate (building_id, timestamp)
    duplicate_reading = Reading(
        building_id=sample_building.building_id,
        timestamp=ts,
        meter_value=99.0,
        air_temp=20.0,
    )
    db_session.add(duplicate_reading)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_alert_lifecycle(db_session: Session, sample_building: Building) -> None:
    """Test creating alerts linked to a building."""
    alert = Alert(
        building_id=sample_building.building_id,
        rule_name="after_hours_spike",
        severity=AlertSeverity.HIGH.value,
        description="Electricity consumption exceeded threshold during unoccupied hours.",
        status=AlertStatus.ACTIVE.value,
    )
    db_session.add(alert)
    db_session.commit()

    saved_alert = db_session.get(Alert, alert.id)
    assert saved_alert is not None
    assert saved_alert.rule_name == "after_hours_spike"
    assert saved_alert.severity == "high"
    assert saved_alert.status == "active"
    assert saved_alert.timestamp is not None
    assert saved_alert.service_case_id is None
    assert "after_hours_spike" in repr(saved_alert)


def test_service_case_and_case_history(db_session: Session, sample_building: Building) -> None:
    """Test ServiceCase lifecycle and associated audit CaseHistory records."""
    service_case = ServiceCase(
        building_id=sample_building.building_id,
        type="power_spike",
        severity=AlertSeverity.HIGH.value,
        status=CaseStatus.OPEN.value,
        title="Unusual nocturnal surge",
        description="Spike detected at 2:00 AM on chiller circuit.",
    )
    db_session.add(service_case)
    db_session.commit()

    assert service_case.id is not None
    assert service_case.status == "open"
    assert service_case.created_at is not None
    assert service_case.updated_at is not None
    assert "power_spike" in repr(service_case)

    # Link an alert to this service case
    alert = Alert(
        building_id=sample_building.building_id,
        rule_name="night_spike",
        severity=AlertSeverity.HIGH.value,
        description="Spike alert",
        service_case_id=service_case.id,
    )
    db_session.add(alert)
    db_session.commit()

    assert len(service_case.alerts) == 1
    assert service_case.alerts[0].id == alert.id

    # Append case history
    history = CaseHistory(
        case_id=service_case.id,
        previous_status=CaseStatus.OPEN.value,
        new_status=CaseStatus.TRIAGED.value,
        action="triage_assigned",
        note="Assigned to HVAC engineering team.",
    )
    service_case.status = CaseStatus.TRIAGED.value
    db_session.add(history)
    db_session.commit()

    saved_case = db_session.get(ServiceCase, service_case.id)
    assert saved_case is not None
    assert saved_case.status == "triaged"
    assert len(saved_case.case_history) == 1
    assert saved_case.case_history[0].action == "triage_assigned"
    assert "CaseHistory" in repr(saved_case.case_history[0])


def test_cascade_delete_behavior(db_session: Session) -> None:
    """Test that cascading deletes clean up child readings, alerts, and service cases."""
    building = Building(building_id="Temp_Building_02", site_id="Site_Beta")
    db_session.add(building)
    db_session.commit()

    reading = Reading(
        building_id=building.building_id,
        timestamp=datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc),
        meter_value=10.0,
    )
    service_case = ServiceCase(
        building_id=building.building_id,
        type="meter_anomaly",
        severity=AlertSeverity.LOW.value,
    )
    db_session.add_all([reading, service_case])
    db_session.commit()

    history = CaseHistory(
        case_id=service_case.id,
        previous_status=None,
        new_status=CaseStatus.OPEN.value,
        action="case_created",
    )
    db_session.add(history)
    db_session.commit()

    case_id = service_case.id
    reading_id = reading.id

    # Delete building
    db_session.delete(building)
    db_session.commit()

    assert db_session.get(Building, "Temp_Building_02") is None
    assert db_session.get(Reading, reading_id) is None
    assert db_session.get(ServiceCase, case_id) is None
    assert db_session.get(CaseHistory, history.id) is None
