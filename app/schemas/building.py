"""Pydantic schemas for building metadata."""

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class BuildingBase(BaseModel):
    """Base building model containing common metadata attributes."""

    building_id: str = Field(..., description="Unique building identifier, e.g. Panther_lodging_Dean")
    site_id: Optional[str] = Field(None, description="Site or campus identifier")
    primaryspaceusage: Optional[str] = Field(None, description="Primary space classification")
    sqm: Optional[float] = Field(None, ge=0, description="Building floor area in square meters")
    sqft: Optional[float] = Field(None, ge=0, description="Building floor area in square feet")
    lat: Optional[float] = Field(None, ge=-90.0, le=90.0, description="Latitude coordinate")
    lng: Optional[float] = Field(None, ge=-180.0, le=180.0, description="Longitude coordinate")
    timezone: Optional[str] = Field(None, description="Timezone name")


class BuildingCreate(BuildingBase):
    """Schema for creating a building record."""
    pass


class BuildingResponse(BuildingBase):
    """Schema for returning building metadata in API responses."""

    model_config = ConfigDict(from_attributes=True)
