"""Telemetry ingestion API endpoints."""

from datetime import datetime, timezone
from typing import List, Union
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.logging import get_logger
from app.db.models import Building, Reading
from app.schemas.reading import ReadingBatchResponse, ReadingCreate, ReadingResponse

router = APIRouter(prefix="/readings", tags=["Readings"])
logger = get_logger(__name__)


def normalize_datetime(dt: datetime) -> datetime:
    """Normalize datetime to naive UTC representation for robust multi-engine comparisons.

    Args:
        dt: Input datetime, either timezone-aware or naive.

    Returns:
        datetime: Normalized naive UTC datetime.
    """
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@router.post(
    "",
    response_model=Union[ReadingResponse, ReadingBatchResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest Reading(s)",
    description=(
        "Ingests a single reading or a batch of readings. "
        "Single readings with duplicate (building_id, timestamp) return 409 Conflict. "
        "Batch readings skip duplicates and return summary counts. "
        "Unknown building IDs are rejected with 404 (single) or 422 (batch)."
    ),
)
def ingest_readings(
    payload: Union[ReadingCreate, List[ReadingCreate]],
    db: SessionDep,
) -> Union[ReadingResponse, ReadingBatchResponse]:
    """Ingest single or batch time-series sensor readings."""
    if isinstance(payload, list):
        return _handle_batch_ingest(payload, db)
    return _handle_single_ingest(payload, db)


def _handle_single_ingest(reading_in: ReadingCreate, db: SessionDep) -> ReadingResponse:
    """Process a single reading insertion with strict 409 duplicate rejection."""
    # Verify building exists
    building = db.get(Building, reading_in.building_id)
    if not building:
        logger.warning("Ingest failed: building '%s' does not exist.", reading_in.building_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Building '{reading_in.building_id}' not found.",
        )

    # Check for duplicate
    existing = db.scalar(
        select(Reading).where(
            Reading.building_id == reading_in.building_id,
            Reading.timestamp == reading_in.timestamp,
        )
    )
    if existing:
        logger.warning(
            "Ingest duplicate: building '%s' at timestamp '%s'.",
            reading_in.building_id,
            reading_in.timestamp,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Reading for building '{reading_in.building_id}' at timestamp "
                f"'{reading_in.timestamp}' already exists."
            ),
        )

    new_reading = Reading(
        building_id=reading_in.building_id,
        timestamp=reading_in.timestamp,
        meter_value=reading_in.meter_value,
        air_temp=reading_in.air_temp,
    )
    db.add(new_reading)
    db.commit()
    db.refresh(new_reading)

    logger.debug("Successfully ingested single reading id=%d for building '%s'.", new_reading.id, new_reading.building_id)
    return ReadingResponse.model_validate(new_reading)


def _handle_batch_ingest(batch: List[ReadingCreate], db: SessionDep) -> ReadingBatchResponse:
    """Process a batch of readings, skipping duplicates and reporting counts."""
    total = len(batch)
    if total == 0:
        return ReadingBatchResponse(inserted=0, skipped_duplicates=0, total=0)

    # Validate that all building_ids exist
    batch_building_ids = {item.building_id for item in batch}
    existing_building_ids = set(
        db.scalars(
            select(Building.building_id).where(Building.building_id.in_(batch_building_ids))
        ).all()
    )
    missing_buildings = batch_building_ids - existing_building_ids
    if missing_buildings:
        missing_list = ", ".join(sorted(missing_buildings))
        logger.warning("Batch ingest rejected due to unknown building IDs: %s", missing_list)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown building_id(s) in batch: {missing_list}.",
        )

    # Query existing (building_id, timestamp) pairs from DB for these buildings and timestamps
    timestamps = [item.timestamp for item in batch]
    existing_records = db.execute(
        select(Reading.building_id, Reading.timestamp).where(
            Reading.building_id.in_(batch_building_ids),
            Reading.timestamp.in_(timestamps),
        )
    ).all()
    existing_pairs = {(b_id, normalize_datetime(ts)) for b_id, ts in existing_records}

    seen_in_batch = set()
    to_insert: List[Reading] = []
    skipped = 0

    for item in batch:
        norm_ts = normalize_datetime(item.timestamp)
        pair = (item.building_id, norm_ts)
        if pair in existing_pairs or pair in seen_in_batch:
            skipped += 1
            continue

        seen_in_batch.add(pair)
        to_insert.append(
            Reading(
                building_id=item.building_id,
                timestamp=item.timestamp,
                meter_value=item.meter_value,
                air_temp=item.air_temp,
            )
        )

    if to_insert:
        db.add_all(to_insert)
        db.commit()

    logger.info(
        "Batch ingest completed: inserted=%d, skipped=%d, total=%d",
        len(to_insert),
        skipped,
        total,
    )
    return ReadingBatchResponse(
        inserted=len(to_insert),
        skipped_duplicates=skipped,
        total=total,
    )
