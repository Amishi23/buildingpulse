"""CLI script to ingest building metadata from data/raw/metadata.csv into the database."""

import argparse
import csv
from pathlib import Path
import sys
from typing import Any, Dict, Optional

# Ensure repository root is on sys.path for direct CLI execution
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.logging import get_logger, setup_logging  # noqa: E402
from app.db.models import Building  # noqa: E402
from app.db.session import SessionLocal, engine, init_db  # noqa: E402

setup_logging()
logger = get_logger("scripts.load_buildings")


def parse_float(val: Optional[str]) -> Optional[float]:
    """Safely convert string to float or return None if empty/invalid."""
    if not val:
        return None
    val_clean = val.strip()
    if not val_clean:
        return None
    try:
        return float(val_clean)
    except (ValueError, TypeError):
        return None


def parse_str(val: Optional[str]) -> Optional[str]:
    """Return trimmed string or None if empty."""
    if not val:
        return None
    val_clean = val.strip()
    return val_clean if val_clean else None


def load_buildings_from_csv(
    csv_path: Path,
    limit: Optional[int] = None,
    batch_size: int = 500,
) -> Dict[str, int]:
    """Ingest building metadata from CSV into the database.

    Args:
        csv_path: Absolute or relative Path to metadata.csv.
        limit: Optional maximum number of rows to process.
        batch_size: Number of records to merge before committing transaction.

    Returns:
        Dict[str, int]: Ingestion statistics (processed, loaded, skipped).
    """
    if not csv_path.exists():
        logger.error("Metadata CSV file not found at path: %s", csv_path)
        raise FileNotFoundError(f"File not found: {csv_path}")

    # Ensure tables exist
    init_db(engine)

    stats = {"processed": 0, "loaded": 0, "skipped": 0}
    session = SessionLocal()

    logger.info("Starting building metadata load from %s (batch_size=%d)...", csv_path, batch_size)

    try:
        with open(csv_path, mode="r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                stats["processed"] += 1
                building_id = parse_str(row.get("building_id"))
                if not building_id:
                    stats["skipped"] += 1
                    continue

                building = Building(
                    building_id=building_id,
                    site_id=parse_str(row.get("site_id")),
                    primaryspaceusage=parse_str(row.get("primaryspaceusage")),
                    sqm=parse_float(row.get("sqm")),
                    sqft=parse_float(row.get("sqft")),
                    lat=parse_float(row.get("lat")),
                    lng=parse_float(row.get("lng")),
                    timezone=parse_str(row.get("timezone")),
                )
                session.merge(building)
                stats["loaded"] += 1

                if stats["loaded"] % batch_size == 0:
                    session.commit()
                    logger.info("Committed %d buildings...", stats["loaded"])

                if limit and stats["loaded"] >= limit:
                    logger.info("Reached row limit of %d. Stopping load.", limit)
                    break

            session.commit()
            logger.info(
                "Completed building ingestion. Total processed: %d, Loaded: %d, Skipped: %d",
                stats["processed"],
                stats["loaded"],
                stats["skipped"],
            )
            return stats
    except Exception as exc:
        session.rollback()
        logger.exception("Error while loading buildings: %s", exc)
        raise
    finally:
        session.close()


def main() -> int:
    """CLI entrypoint for loading building metadata."""
    parser = argparse.ArgumentParser(description="Load BDG2 metadata.csv into BuildingPulse database.")
    parser.add_argument(
        "--csv-path",
        type=Path,
        default=REPO_ROOT / "data" / "raw" / "metadata.csv",
        help="Path to metadata.csv file",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of buildings to load (useful for test runs)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Batch size for database commits",
    )
    args = parser.parse_args()

    try:
        load_buildings_from_csv(args.csv_path, limit=args.limit, batch_size=args.batch_size)
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
