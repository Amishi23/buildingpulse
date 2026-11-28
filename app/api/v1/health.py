"""Health check endpoint verifying application and database connectivity."""

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])
logger = get_logger(__name__)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service Health Check",
    description="Validates application responsiveness and database connectivity.",
)
def get_health(db: SessionDep, response: Response) -> HealthResponse:
    """Verify application health and database connection."""
    try:
        db.execute(text("SELECT 1"))
        logger.debug("Database health check passed.")
        return HealthResponse(
            status="healthy",
            database="connected",
            version=settings.VERSION,
        )
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(
            status="unhealthy",
            database="disconnected",
            version=settings.VERSION,
        )
