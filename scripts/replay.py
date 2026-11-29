"""CLI script to replay historical telemetry data to the BuildingPulse ingestion API."""

import argparse
from pathlib import Path
import sys
from typing import List, Optional

# Ensure repository root is on sys.path for direct CLI execution
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.logging import get_logger, setup_logging  # noqa: E402
from app.simulator.faults import FaultInjector  # noqa: E402
from app.simulator.loader import (  # noqa: E402
    get_available_building_columns,
    load_and_melt_electricity,
    load_building_site_map,
    load_weather_data,
    prepare_replay_frame,
    select_best_buildings,
)
from app.simulator.streamer import ReplayStreamer  # noqa: E402

setup_logging()
logger = get_logger("scripts.replay")


def reset_database(metadata_path: Path) -> None:
    """Drop and recreate all database tables and reload building metadata."""
    logger.info("Resetting database tables (--reset-db requested)...")
    from app.db.base import Base
    from app.db.session import engine, init_db
    from scripts.load_buildings import load_buildings_from_csv

    Base.metadata.drop_all(bind=engine)
    init_db(engine)
    logger.info("Database schema dropped and freshly recreated.")
    load_buildings_from_csv(metadata_path)
    logger.info("Building metadata successfully reloaded from %s.", metadata_path)


def main() -> int:
    """Parse command-line arguments and run telemetry replay simulation."""
    parser = argparse.ArgumentParser(
        description="BuildingPulse Telemetry Replay Simulator: Streams BDG2 sensor readings to API."
    )
    parser.add_argument(
        "--buildings",
        type=str,
        default=None,
        help="Comma-separated building IDs to replay (if omitted, high-density Office/Education buildings are selected).",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="Number of buildings to auto-select if --buildings is not provided (default: 5).",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="Start timestamp for simulation window, e.g. '2016-01-01' or '2016-01-01 00:00:00'.",
    )
    parser.add_argument(
        "--hours",
        type=int,
        default=None,
        help="Number of simulated hours to stream from start-date (e.g. 168 for one week; 2160 for 90 days).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum total readings to transmit across the replay session.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of readings per ingestion batch (default: 100).",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=3600.0,
        help="Replay speed multiplier (e.g. 3600 = 1 hour/sec; 0 = immediate/no delay; default: 3600).",
    )
    parser.add_argument(
        "--api-url",
        type=str,
        default="http://localhost:8000/api/v1",
        help="Base URL of the BuildingPulse ingestion API (default: http://localhost:8000/api/v1).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate and log reading batches without performing actual HTTP network calls.",
    )
    parser.add_argument(
        "--inject-faults",
        action="store_true",
        help="Inject synthetic faults (spike, stuck_sensor, drift, dropout) after 30-day baseline.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducible fault generation (default: 42).",
    )
    parser.add_argument(
        "--faults-per-building",
        type=int,
        default=3,
        help="Number of distinct faults to plan per building (default: 3).",
    )
    parser.add_argument(
        "--truth-out",
        type=Path,
        default=REPO_ROOT / "data" / "ground_truth.csv",
        help="Destination path for generated ground truth CSV (default: data/ground_truth.csv).",
    )
    parser.add_argument(
        "--reset-db",
        action="store_true",
        help="Drop and recreate database schema and reload buildings before streaming.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=REPO_ROOT / "data" / "raw",
        help="Directory containing metadata.csv, electricity.csv, and weather.csv (default: data/raw).",
    )

    args = parser.parse_args()

    metadata_path = args.data_dir / "metadata.csv"
    electricity_path = args.data_dir / "electricity.csv"
    weather_path = args.data_dir / "weather.csv"

    # Verify input datasets exist
    for path in (metadata_path, electricity_path, weather_path):
        if not path.exists():
            logger.error("Required dataset file not found: %s", path)
            return 1

    try:
        # Optional database reset
        if args.reset_db:
            reset_database(metadata_path)

        # Resolve target building IDs
        if args.buildings:
            selected_buildings = [b.strip() for b in args.buildings.split(",") if b.strip()]
            available_cols = get_available_building_columns(electricity_path)
            missing_cols = set(selected_buildings) - available_cols
            if missing_cols:
                logger.error(
                    "Specified buildings missing from electricity.csv: %s",
                    ", ".join(sorted(missing_cols)),
                )
                return 1
            logger.info("Using explicitly specified buildings (%d): %s", len(selected_buildings), selected_buildings)
        else:
            selected_buildings = select_best_buildings(
                metadata_path=metadata_path,
                electricity_path=electricity_path,
                count=args.count,
            )

        # Build site map for chosen buildings
        site_map = load_building_site_map(metadata_path, set(selected_buildings))
        site_ids = set(site_map.values())
        logger.info("Associated buildings with site(s): %s", ", ".join(sorted(site_ids)))

        # Load and transform telemetry
        electricity_df = load_and_melt_electricity(
            electricity_path=electricity_path,
            building_ids=selected_buildings,
            start_date=args.start_date,
            hours=args.hours,
        )

        weather_df = load_weather_data(
            weather_path=weather_path,
            site_ids=site_ids,
            start_date=args.start_date,
            hours=args.hours,
        )

        replay_df = prepare_replay_frame(
            electricity_df=electricity_df,
            weather_df=weather_df,
            site_map=site_map,
        )

        if replay_df.empty:
            logger.warning("No readings found matching specified parameters.")
            return 0

        # Configure fault injection if enabled
        transform_callback = None
        if args.inject_faults:
            injector = FaultInjector(
                seed=args.seed,
                faults_per_building=args.faults_per_building,
                baseline_days=30,
            )
            injector.plan_faults(replay_df)
            injector.save_ground_truth(args.truth_out)
            transform_callback = injector.transform_batch

        # Stream readings
        streamer = ReplayStreamer(
            api_url=args.api_url,
            batch_size=args.batch_size,
            speed=args.speed,
            dry_run=args.dry_run,
            max_readings=args.limit,
            transform_callback=transform_callback,
        )

        stats = streamer.stream(replay_df)
        logger.info("Replay execution completed successfully. Summary: %s", stats)
        return 0

    except Exception as exc:
        logger.exception("Replay execution failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
