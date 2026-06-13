"""
CaloriAI — Health Check Endpoint
===================================
GET /api/v1/health — Liveness probe.
Simple check: is the application running?
No database, Redis, or Celery to check.
"""

from datetime import datetime, timezone

from fastapi import APIRouter

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.analysis import HealthCheckResponse, ServiceHealth

logger = get_logger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])

APP_VERSION = "1.0.0"


@router.get(
    "",
    response_model=HealthCheckResponse,
    summary="Application health check",
    description="Returns the health status of the CaloriAI service.",
)
async def health_check() -> HealthCheckResponse:
    """Simple liveness check — returns 200 if the application is running."""

    services = [
        ServiceHealth(
            name="calori_ai",
            status="healthy",
            detail="Service is running.",
        ),
    ]

    return HealthCheckResponse(
        status="healthy",
        version=APP_VERSION,
        environment=settings.APP_ENV,
        services=services,
        timestamp=datetime.now(tz=timezone.utc),
    )
