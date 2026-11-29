# Changelog

All notable changes to the BuildingPulse project will be documented in this file.

## [0.4.0] - Phase 4: Fault Injection with Ground Truth

### Added
- **`app/simulator/faults.py`**:
  Implements `FaultType`, `SeverityLabel`, stateful `Fault`, and `FaultInjector` supporting reproducible fault generation (spike, stuck_sensor, drift, dropout), baseline protection, non-overlapping scheduling, and ground-truth CSV export.
- **`app/simulator/__init__.py`**:
  Exported `Fault`, `FaultInjector`, `FaultType`, and `SeverityLabel`.
- **`scripts/replay.py`**:
  Added CLI arguments `--inject-faults`, `--seed`, `--faults-per-building`, `--truth-out`, and `--reset-db` with schema reset logic and batch transformation integration.
- **`tests/test_faults.py`**:
  Unit and integration tests verifying fault reproducibility, baseline preservation, non-overlap, cross-batch state continuity, and ground truth schema compliance.

## [0.3.0] - Phase 3: Telemetry Replay Simulator

### Added
- **`requirements.txt`**:
  Added `pandas>=2.2.0` for time-series extraction, melting, and weather joins.
- **`app/simulator/__init__.py`**:
  Package index exporting simulation loaders (`load_and_melt_electricity`, `load_weather_data`, `prepare_replay_frame`, `select_best_buildings`) and `ReplayStreamer`.
- **`app/simulator/loader.py`**:
  Implements memory-efficient extraction with `usecols`, data-driven building selection based on non-zero density, melting to long format with NaN dropping, and weather joins.
- **`app/simulator/streamer.py`**:
  Replay streaming engine with speed multiplier pacing, exponential backoff retries, batch transform hook for Phase 4 fault injection, and dry-run mode.
- **`scripts/replay.py`**:
  CLI driver supporting `--buildings`, `--count`, `--start-date`, `--hours`, `--limit`, `--batch-size`, `--speed`, and `--dry-run`.
- **`tests/test_simulator.py`**:
  Test suite validating column discovery, building quality ranking, melting, weather alignment, speed pacing, transform callbacks, retries, and CLI execution.

## [0.2.0] - Phase 2: Ingestion API, Building Endpoints & Telemetry Loaders

### Added
- **`app/schemas/__init__.py`**:
  Package index exporting Pydantic request and response schemas for buildings, readings, and health checks.
- **`app/schemas/building.py`**:
  Defines `BuildingBase`, `BuildingCreate`, and `BuildingResponse` with field validation for geographic coordinates and floor areas.
- **`app/schemas/reading.py`**:
  Defines `ReadingCreate`, `ReadingResponse`, and `ReadingBatchResponse` for single telemetry records and batch metrics.
- **`app/schemas/health.py`**:
  Defines `HealthResponse` schema returning service status, database connectivity flag, and semantic version.
- **`app/api/deps.py`**:
  Implements FastAPI dependency injection (`SessionDep`) for transactional SQLAlchemy sessions.
- **`app/api/v1/__init__.py`**:
  Package marker for v1 REST API routing modules.
- **`app/api/v1/health.py`**:
  Implements `GET /health` checking database liveness via `SELECT 1`, returning 200 OK or 503 Service Unavailable.
- **`app/api/v1/buildings.py`**:
  Implements `GET /buildings` (with pagination and `site_id` filter), `GET /buildings/{id}`, and `GET /buildings/{id}/readings` with start/end time range filters.
- **`app/api/v1/readings.py`**:
  Implements polymorphic `POST /readings` supporting single ingestion (strict 409 on duplicate, 404 on missing building) and batch ingestion (deduplicating and reporting counts).
- **`app/api/v1/router.py`**:
  Aggregates health, building, and reading sub-routers into a unified v1 router.
- **`app/main.py`**:
  FastAPI application instance with lifespan management, CORS middleware, and API route registrations.
- **`scripts/load_buildings.py`**:
  CLI utility to parse and ingest real BDG2 `metadata.csv` records into the database with batch commits and structured logging.
- **`tests/test_api_health.py`**:
  Pytest suite covering healthy database checks and degraded database 503 responses.
- **`tests/test_api_buildings.py`**:
  Pytest suite validating building listing, pagination, site filtering, single retrieval, 404 errors, and time-filtered readings queries.
- **`tests/test_api_readings.py`**:
  Pytest suite validating single reading creation, duplicate conflicts (409), unknown building rejection, batch ingestion with deduplication, and empty batches.
- **`tests/test_load_buildings.py`**:
  Pytest suite verifying CSV string/float parsing helpers, batch loading, and idempotency.

### Changed
- **`tests/conftest.py`**:
  Added FastAPI `TestClient` fixture with dependency override pointing to isolated in-memory test database sessions.

---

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
