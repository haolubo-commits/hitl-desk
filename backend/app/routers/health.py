"""Liveness and readiness probes for container orchestrators."""

from datetime import datetime, timezone

from fastapi import APIRouter

from app import __version__
from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health", summary="Service liveness probe")
async def health_check() -> dict[str, object]:
    """Return service health metadata without touching external dependencies."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": __version__,
        "environment": settings.environment,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/ready", summary="Service readiness probe")
async def readiness_check() -> dict[str, object]:
    """Return configuration readiness (DB ping wired on Day 2)."""
    settings = get_settings()
    return {
        "status": "ready",
        "enforce_separation_of_duties": settings.enforce_separation_of_duties,
        "auto_expire_enabled": settings.auto_expire_enabled,
        "webhook_max_attempts": settings.webhook_max_attempts,
    }
