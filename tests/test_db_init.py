"""Tests for database initialization logic and session providers."""

from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db, init_db
from scripts.init_db import main as init_db_script_main


def test_init_db_creates_all_tables() -> None:
    """Test that init_db generates all expected domain tables on a fresh engine."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    expected_tables = {
        "buildings",
        "readings",
        "alerts",
        "service_cases",
        "case_history",
    }
    assert expected_tables.issubset(table_names)


def test_scripts_init_db_main() -> None:
    """Test that the standalone init_db script executes successfully and returns 0."""
    exit_code = init_db_script_main()
    assert exit_code == 0


def test_get_db_session_lifecycle() -> None:
    """Test the get_db generator yields an open session and cleans up."""
    gen = get_db()
    session = next(gen)
    assert session is not None
    assert session.is_active

    # Closing generator cleans up session
    try:
        next(gen)
    except StopIteration:
        pass
