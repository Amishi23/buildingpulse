"""SQLAlchemy models for BuildingPulse domain entities."""

from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class CaseStatus(str, Enum):
    """Lifecycle status values for a service case."""

    OPEN = "open"
    TRIAGED = "triaged"
    RESOLVED = "resolved"


class AlertSeverity(str, Enum):
    """Severity ratings for anomalies and alerts."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(str, Enum):
    """Lifecycle status for generated alerts."""

    ACTIVE = "active"
    RESOLVED = "resolved"


class Building(Base):
    """Commercial building metadata model based on the BDG2 dataset."""

    __tablename__ = "buildings"

    building_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    site_id: Mapped[Optional[str]] = mapped_column(String(100), index=True, nullable=True)
    primaryspaceusage: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sqm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sqft: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lng: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    timezone: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Relationships
    readings: Mapped[List["Reading"]] = relationship(
        "Reading", back_populates="building", cascade="all, delete-orphan"
    )
    alerts: Mapped[List["Alert"]] = relationship(
        "Alert", back_populates="building", cascade="all, delete-orphan"
    )
    service_cases: Mapped[List["ServiceCase"]] = relationship(
        "ServiceCase", back_populates="building", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Building building_id={self.building_id} site_id={self.site_id}>"


class Reading(Base):
    """Time-series sensor readings combining electricity consumption and outdoor temperature."""

    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False, index=True
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    meter_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    air_temp: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Relationships
    building: Mapped["Building"] = relationship("Building", back_populates="readings")

    __table_args__ = (
        UniqueConstraint("building_id", "timestamp", name="uq_building_timestamp"),
        Index("ix_reading_building_timestamp", "building_id", "timestamp"),
    )

    def __repr__(self) -> str:
        return (
            f"<Reading id={self.id} building_id={self.building_id} "
            f"timestamp={self.timestamp} meter_value={self.meter_value}>"
        )


class Alert(Base):
    """Anomaly detection alert triggered by automated detection algorithms."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False, index=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(20), default=AlertSeverity.MEDIUM.value, nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=AlertStatus.ACTIVE.value, nullable=False
    )
    service_case_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("service_cases.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Relationships
    building: Mapped["Building"] = relationship("Building", back_populates="alerts")
    service_case: Mapped[Optional["ServiceCase"]] = relationship("ServiceCase", back_populates="alerts")

    def __repr__(self) -> str:
        return (
            f"<Alert id={self.id} building_id={self.building_id} "
            f"rule={self.rule_name} severity={self.severity} status={self.status}>"
        )


class ServiceCase(Base):
    """Operational service case aggregating faults/alerts for triage and maintenance."""

    __tablename__ = "service_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(20), default=AlertSeverity.MEDIUM.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default=CaseStatus.OPEN.value, nullable=False, index=True
    )
    title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    building: Mapped["Building"] = relationship("Building", back_populates="service_cases")
    alerts: Mapped[List["Alert"]] = relationship("Alert", back_populates="service_case")
    case_history: Mapped[List["CaseHistory"]] = relationship(
        "CaseHistory", back_populates="service_case", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<ServiceCase id={self.id} building_id={self.building_id} "
            f"type={self.type} severity={self.severity} status={self.status}>"
        )


class CaseHistory(Base):
    """Audit log tracking state transitions and actions on a service case."""

    __tablename__ = "case_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("service_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    # Relationships
    service_case: Mapped["ServiceCase"] = relationship("ServiceCase", back_populates="case_history")

    def __repr__(self) -> str:
        return (
            f"<CaseHistory id={self.id} case_id={self.case_id} "
            f"action={self.action} status={self.previous_status}->{self.new_status}>"
        )
