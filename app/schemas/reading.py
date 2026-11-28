"""Pydantic schemas for time-series sensor readings."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class ReadingBase(BaseModel):
    """Base schema for sensor reading telemetry."""

    building_id: str = Field(..., description="Target building identifier")
    timestamp: datetime = Field(..., description="Timestamp of the reading (ISO 8601)")
    meter_value: Optional[float] = Field(None, description="Electricity meter reading (kWh/kW)")
    air_temp: Optional[float] = Field(None, description="Outdoor ambient air temperature (°C)")


class ReadingCreate(ReadingBase):
    """Schema for submitting a single reading."""
    pass


class ReadingResponse(ReadingBase):
    """Schema for serialized reading output."""

    id: int = Field(..., description="Unique reading sequence ID")

    model_config = ConfigDict(from_attributes=True)


class ReadingBatchResponse(BaseModel):
    """Summary metrics returned after ingesting a batch of readings."""

    inserted: int = Field(..., description="Number of readings successfully inserted")
    skipped_duplicates: int = Field(..., description="Number of duplicate readings skipped")
    total: int = Field(..., description="Total readings submitted in the batch")
