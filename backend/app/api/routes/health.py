"""Health check endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis import redis_client

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    """Basic health check endpoint."""
    return {"status": "healthy", "service": "plantgenie-api"}


@router.get("/health/ready")
async def readiness_check(db: AsyncSession = Depends(get_db)):
    """
    Readiness check - verifies all dependencies are available.
    Used by Kubernetes/Docker for readiness probes.
    """
    checks = {
        "database": False,
        "redis": False,
    }
    errors = []

    # Check database connection
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception as e:
        errors.append(f"Database: {str(e)}")

    # Check Redis connection
    try:
        await redis_client.ping()
        checks["redis"] = True
    except Exception as e:
        errors.append(f"Redis: {str(e)}")

    all_healthy = all(checks.values())

    return {
        "status": "ready" if all_healthy else "not_ready",
        "checks": checks,
        "errors": errors if errors else None,
    }


@router.get("/health/live")
async def liveness_check():
    """
    Liveness check - verifies the service is running.
    Used by Kubernetes/Docker for liveness probes.
    """
    return {"status": "alive"}
