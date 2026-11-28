"""Database initialization script to create tables and verify connectivity."""

from pathlib import Path
import sys

# Ensure repository root is on sys.path for direct CLI execution
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.logging import get_logger, setup_logging  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine, init_db  # noqa: E402

# Ensure all models are imported so their metadata is registered with Base
import app.db.models  # noqa: F401, E402

setup_logging()
logger = get_logger("scripts.init_db")


def main() -> int:
    """Run database table initialization and verify engine connectivity."""
    logger.info("Starting BuildingPulse database initialization...")
    logger.info("Target database URL: %s", engine.url)

    try:
        init_db(engine)
        registered_tables = list(Base.metadata.tables.keys())
        logger.info(
            "Database initialized successfully. Registered tables (%d): %s",
            len(registered_tables),
            ", ".join(registered_tables),
        )
        return 0
    except Exception as exc:
        logger.exception("Failed to initialize database: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
