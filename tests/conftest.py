"""Pytest fixtures for BuildingPulse test suite."""

from typing import Generator
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import Building


@pytest.fixture(scope="session")
def test_engine() -> Engine:
    """Create an isolated, in-memory SQLite engine for the test session."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Provide an isolated database session per test with automatic rollback."""
    connection = test_engine.connect()
    transaction = connection.begin()
    testing_session_local = sessionmaker(
        autocommit=False, autoflush=False, bind=connection
    )
    session = testing_session_local()

    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture
def sample_building(db_session: Session) -> Building:
    """Fixture providing a persisted test Building entity."""
    building = Building(
        building_id="Test_Building_01",
        site_id="Site_Alpha",
        primaryspaceusage="Office",
        sqm=1250.5,
        sqft=13460.0,
        lat=37.7749,
        lng=-122.4194,
        timezone="America/Los_Angeles",
    )
    db_session.add(building)
    db_session.flush()
    return building
