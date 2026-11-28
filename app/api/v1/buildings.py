"""Building management and telemetry querying endpoints."""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.logging import get_logger
from app.db.models import Building, Reading
from app.schemas.building import BuildingResponse
from app.schemas.reading import ReadingResponse

router = APIRouter(prefix="/buildings", tags=["Buildings"])
logger = get_logger(__name__)


@router.get(
    "",
    response_model=List[BuildingResponse],
    summary="List Buildings",
    description="Retrieve a paginated list of buildings, optionally filtered by site_id.",
)
def list_buildings(
    db: SessionDep,
    site_id: Optional[str] = Query(None, description="Filter by site identifier"),
    limit: int = Query(default=100, ge=1, le=1000, description="Maximum number of buildings to return"),
    offset: int = Query(default=0, ge=0, description="Offset index for pagination"),
) -> List[Building]:
    """List buildings matching filter criteria."""
    query = select(Building)
    if site_id:
        query = query.where(Building.site_id == site_id)

    query = query.order_by(Building.building_id).offset(offset).limit(limit)
    buildings = list(db.scalars(query).all())
    logger.debug("Retrieved %d buildings (site_id=%s, limit=%d, offset=%d)", len(buildings), site_id, limit, offset)
    return buildings


@router.get(
    "/{building_id}",
    response_model=BuildingResponse,
    summary="Get Building by ID",
    description="Retrieve detailed metadata for a specific building.",
)
def get_building(
    building_id: str,
    db: SessionDep,
) -> Building:
    """Retrieve a single building record by building_id."""
    building = db.get(Building, building_id)
    if not building:
        logger.warning("Building '%s' requested but not found.", building_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Building '{building_id}' not found.",
        )
    return building


@router.get(
    "/{building_id}/readings",
    response_model=List[ReadingResponse],
    summary="Get Building Readings",
    description="Retrieve time-series meter and temperature readings with optional time window and pagination.",
)
def get_building_readings(
    building_id: str,
    db: SessionDep,
    start: Optional[datetime] = Query(None, description="Start timestamp filter (inclusive)"),
    end: Optional[datetime] = Query(None, description="End timestamp filter (inclusive)"),
    limit: int = Query(default=100, ge=1, le=1000, description="Maximum number of readings to return"),
    offset: int = Query(default=0, ge=0, description="Offset index for pagination"),
) -> List[Reading]:
    """Retrieve readings for a given building filtered by timestamp range."""
    # Check that building exists first
    building = db.get(Building, building_id)
    if not building:
        logger.warning("Readings requested for non-existent building '%s'.", building_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Building '{building_id}' not found.",
        )

    query = select(Reading).where(Reading.building_id == building_id)
    if start:
        query = query.where(Reading.timestamp >= start)
    if end:
        query = query.where(Reading.timestamp <= end)

    query = query.order_by(Reading.timestamp.asc()).offset(offset).limit(limit)
    readings = list(db.scalars(query).all())
    logger.debug(
        "Retrieved %d readings for building '%s' (start=%s, end=%s, limit=%d, offset=%d)",
        len(readings),
        building_id,
        start,
        end,
        limit,
        offset,
    )
    return readings
