"""Aggregated API v1 router."""

from fastapi import APIRouter

from app.api.v1.buildings import router as buildings_router
from app.api.v1.health import router as health_router
from app.api.v1.readings import router as readings_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(buildings_router)
api_router.include_router(readings_router)
