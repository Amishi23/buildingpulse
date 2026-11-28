# Changelog

All notable changes to the BuildingPulse project will be documented in this file.

## [0.1.0] - Phase 1: Project Structure, Database Models & Initialization

### Added
- **`requirements.txt`**:
  Defines application and test dependencies targeting Python 3.12 (FastAPI, SQLAlchemy 2.0, Pydantic v2, pytest, httpx, prometheus-client). Ensures reproducible virtual environment builds.
- **`.gitignore`**:
  Updated to ignore local SQLite database files (`*.db`, `buildingpulse.db`) and journals while maintaining `.venv/` and `data/raw/` rules. Prevents local data artifacts from polluting git history.
- **`README.md`**:
  Project documentation presenting BuildingPulse architecture, technology stack, directory structure, and setup instructions. Aligned with Software & Cloud Engineering internship portfolio standards.
- **`app/__init__.py`**:
  Package root marker for the BuildingPulse application. Exposes application version information.
- **`app/core/__init__.py`**:
  Package marker for core configuration and application-wide shared facilities. Houses system-level configurations.
- **`app/core/config.py`**:
  Application configuration powered by `pydantic-settings` to parse environment variables and provide typed defaults. Configures SQLite development path with PostgreSQL cloud override capabilities.
- **`app/core/logging.py`**:
  Centralized structured logging setup utilizing Python's standard `logging` module. Enforces consistent log levels and formatters across modules without `print()` statements.
- **`app/db/__init__.py`**:
  Database module entry point exposing declarative `Base`, session factories, and ORM domain entities. Provides a clean public interface for persistence imports.
- **`app/db/base.py`**:
  Declares SQLAlchemy 2.0 `DeclarativeBase` subclass `Base`. Serves as the central metadata registry for all relational database tables.
- **`app/db/models.py`**:
  Defines SQLAlchemy ORM entities: `Building`, `Reading`, `Alert`, `ServiceCase`, and `CaseHistory`. Maps time-series telemetry and triage state machines with foreign keys and cascade rules.
- **`app/db/session.py`**:
  Manages the SQLAlchemy `Engine`, SQLite connection listeners for foreign key enforcement, and `sessionmaker`. Implements `init_db()` and `get_db()` generator for FastAPI dependency injection.
- **`app/api/__init__.py`**:
  Package marker for FastAPI routing modules and API version endpoints. Sets up the web service layer.
- **`app/detection/__init__.py`**:
  Package marker for automated fault and anomaly detection engines. Organizes analytical algorithms across telemetry streams.
- **`app/cases/__init__.py`**:
  Package marker for service case workflow management and state transition rules. Contains business logic for dispatch and resolution.
- **`app/simulator/__init__.py`**:
  Package marker for the building telemetry data playback and fault injection simulator. Prepares the streaming simulator environment.
- **`scripts/__init__.py`**:
  Package marker for operational CLI scripts and maintenance tasks. Houses administrative tools.
- **`scripts/init_db.py`**:
  Standalone CLI script that initializes database tables and verifies connectivity using Python `logging`. Supports both direct execution and module-based invocation.
- **`docs/README.md`**:
  Internal documentation stub providing an architectural map of modules across API, detection, database, and triage domains.
- **`tests/__init__.py`**:
  Package marker configuring the test suite for pytest test discovery.
- **`tests/conftest.py`**:
  Defines pytest fixtures including an in-memory SQLite database (`sqlite:///:memory:`) and isolated transactional database sessions with automatic rollback.
- **`tests/test_models.py`**:
  Comprehensive test suite verifying CRUD operations, relational links, unique constraints, and cascade delete behaviors across all SQLAlchemy models.
- **`tests/test_db_init.py`**:
  Unit tests verifying that `init_db` creates all expected tables, `scripts.init_db.main()` exits cleanly, and `get_db` manages session lifecycles properly.
