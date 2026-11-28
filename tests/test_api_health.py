"""Tests for the /health endpoint."""

from unittest.mock import MagicMock
from fastapi import status
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app


def test_health_check_healthy(client: TestClient) -> None:
    """Verify /health returns 200 OK and connected status when database is operational."""
    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"
    assert "version" in data


def test_health_check_v1_path(client: TestClient) -> None:
    """Verify /api/v1/health is also accessible and operational."""
    response = client.get("/api/v1/health")
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "healthy"


def test_health_check_unhealthy(client: TestClient) -> None:
    """Verify /health returns 503 Service Unavailable when the database query fails."""
    mock_session = MagicMock()
    mock_session.execute.side_effect = Exception("Database connection failure")

    def override_get_broken_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_broken_db
    try:
        response = client.get("/health")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == "unhealthy"
        assert data["database"] == "disconnected"
    finally:
        app.dependency_overrides.clear()
