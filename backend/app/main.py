"""PlantGenie Backend - Main FastAPI Application."""

import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__
from app.api.middleware import RequestLoggingMiddleware, error_handler
from app.api.routes import api_router
from app.api.routes.websocket import router as ws_router
from app.config import settings
from app.core.database import close_db, init_db
from app.core.redis import redis_client
from app.schemas.common import HealthResponse
from app.services.agent_event_bridge import close_all_agent_event_bridge_managers

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup
    logger.info(f"Starting {settings.APP_NAME} v{__version__}")
    logger.info(f"Environment: {settings.APP_ENV}")

    # Initialize Redis
    await redis_client.connect()
    logger.info("Redis connected")

    # Initialize database (create tables in development)
    if settings.is_development:
        await init_db()
        logger.info("Database initialized")

    # Create uploads directory
    uploads_path = Path(settings.LOCAL_STORAGE_PATH)
    uploads_path.mkdir(parents=True, exist_ok=True)
    logger.info(f"Uploads directory: {uploads_path.absolute()}")

    # Create image cache directory for remote storage backends
    cache_path = Path(settings.IMAGE_CACHE_DIR)
    cache_path.mkdir(parents=True, exist_ok=True)
    logger.info(f"Image cache directory: {cache_path.absolute()}")

    if not settings.AI_MOCK_MODE:
        from app.ai.intelligence_runtime import init_intelligence_runtime
        await init_intelligence_runtime()
        logger.info("Intelligence runtime initialized")

    yield

    # Shutdown
    logger.info("Shutting down...")
    await close_all_agent_event_bridge_managers()
    if not settings.AI_MOCK_MODE:
        from app.ai.intelligence_runtime import close_intelligence_runtime
        await close_intelligence_runtime()
    await redis_client.disconnect()
    await close_db()
    logger.info("Cleanup complete")


# Create FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered plant recommendation and aesthetic placement platform",
    version=__version__,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan,
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add session middleware for OAuth state/nonce handling
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.oauth_session_secret,
    same_site=settings.AUTH_COOKIE_SAMESITE,
    https_only=settings.AUTH_COOKIE_SECURE,
)

# Add request logging middleware
app.add_middleware(RequestLoggingMiddleware)

# Add security headers middleware
@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


# Register error handlers
error_handler(app)

# Include API routes
app.include_router(api_router, prefix="/api/v1")

# Register blob serving route only when using MySQL storage
if settings.STORAGE_TYPE == "mysql":
    from app.api.routes.blobs import router as blobs_router
    app.include_router(blobs_router, prefix="/api/v1/blobs", tags=["Storage"])

# Include WebSocket routes
app.include_router(ws_router)

# Mount static files for uploads
uploads_path = Path(settings.LOCAL_STORAGE_PATH)
if uploads_path.exists():
    app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")


@app.get("/", include_in_schema=False)
async def root():
    """Root endpoint."""
    return {
        "name": settings.APP_NAME,
        "version": __version__,
        "docs": "/docs" if settings.DEBUG else None,
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        version=__version__,
        timestamp=datetime.utcnow(),
    )


@app.get("/ready", tags=["Health"])
async def readiness_check():
    """Readiness check endpoint."""
    # Check Redis
    try:
        await redis_client.client.ping()
    except Exception as e:
        return {"status": "unhealthy", "redis": str(e)}

    return {"status": "ready"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
    )
