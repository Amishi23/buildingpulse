"""Database engine, session factory, and connection lifecycle."""

from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.logging import get_logger
from app.db.base import Base

logger = get_logger(__name__)

# Determine if connecting to SQLite
is_sqlite = settings.DATABASE_URL.startswith("sqlite")
connect_args = settings.SQLITE_CONNECT_ARGS if is_sqlite else {}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)


# Enforce foreign keys for SQLite
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # type: ignore[no-untyped-def]
    """Enable SQLite foreign key constraints and WAL journal mode."""
    if is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db(target_engine: Engine = engine) -> None:
    """Create all database tables defined in the metadata.

    Args:
        target_engine: SQLAlchemy Engine instance to execute DDL against.
    """
    logger.info("Initializing database tables...")
    Base.metadata.create_all(bind=target_engine)
    logger.info("Database tables successfully initialized.")


def get_db() -> Generator[Session, None, None]:
    """Provide a transactional database session for request scopes.

    Yields:
        Session: Active SQLAlchemy session.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
