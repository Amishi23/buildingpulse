# BuildingPulse

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/release/python-3120/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0+-red.svg)](https://www.sqlalchemy.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**BuildingPulse** is a cloud-native fault detection and service case management platform designed for commercial buildings. Built as a portfolio project showcasing modern **Software & Cloud Engineering** practices (monitoring cloud building services, triaging service cases, automated fault detection, and resilient API architecture).

---

## Architecture & Technology Stack

- **Runtime & Language**: Python 3.12
- **Web API**: FastAPI with Pydantic v2 validation
- **Data Layer & ORM**: SQLAlchemy 2.0 (SQLite for local dev/testing, PostgreSQL for containerized cloud deployment)
- **Dataset**: Real-world commercial building telemetry from the Building Data Genome 2 (BDG2) dataset (`electricity.csv`, `weather.csv`, `metadata.csv`)
- **Testing**: pytest, pytest-cov, HTTPX
- **Observability**: Prometheus metrics, structured Python logging (no print statements)
- **Deployment & Cloud**: Docker, GitHub Actions CI/CD, Azure Container Apps

---

## Project Structure

```text
buildingpulse/
├── app/
│   ├── api/          # FastAPI route handlers and API versioning
│   ├── cases/        # Service case triage, state machines, and lifecycle management
│   ├── core/         # Settings, configuration, and logging infrastructure
│   ├── db/           # SQLAlchemy models, declarative Base, and session factories
│   ├── detection/    # Anomaly and fault detection algorithms
│   └── simulator/    # Telemetry streaming and fault simulation engines
├── data/
│   └── raw/          # BDG2 raw CSV datasets (electricity, weather, metadata)
├── docs/             # Technical documentation and architecture specifications
├── scripts/          # CLI utilities (db initialization, ingestion, migration)
├── tests/            # Automated pytest unit, integration, and regression tests
├── CHANGELOG.md      # Detailed file-by-file modification history
├── requirements.txt  # Pinned project dependencies
└── README.md
```

---

## Getting Started

### 1. Prerequisites
- Python 3.12+
- Virtual environment (`.venv`)

### 2. Environment Setup
```powershell
# Activate existing virtual environment
.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

### 3. Initialize Database
Initialize the SQLite schema (or target PostgreSQL instance specified via `DATABASE_URL`):
```powershell
python scripts/init_db.py
```

### 4. Run Test Suite
```powershell
pytest -v tests/
```