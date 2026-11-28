"""Pydantic schemas for health and system status endpoints."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """System health check response."""

    status: str = Field(..., description="Service health status ('healthy' or 'unhealthy')")
    database: str = Field(..., description="Database connection status ('connected' or 'disconnected')")
    version: str = Field(..., description="Application version")
