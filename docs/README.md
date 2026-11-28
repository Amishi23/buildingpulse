# BuildingPulse Documentation

Welcome to the internal engineering documentation for **BuildingPulse**.

## Project Modules
- `app/api`: FastAPI route handlers, request validation, and OpenAPI documentation.
- `app/db`: Database models, declarative schema, and session management.
- `app/detection`: Automated anomaly and fault detection logic (spikes, drifts, base load anomalies).
- `app/cases`: Service case state machine, triage rules, and case history auditing.
- `app/simulator`: Building telemetry and anomaly simulation stream.
- `scripts`: Administrative and automation CLI utilities.
- `tests`: Pytest test suite covering domain entities, detection pipelines, and API endpoints.
