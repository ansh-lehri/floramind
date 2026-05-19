"""API routes."""

from fastapi import APIRouter

from app.api.routes import auth, conversations, messages, plants, uploads, websocket

api_router = APIRouter()

# Include all route modules
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(conversations.router, prefix="/conversations", tags=["Conversations"])
api_router.include_router(messages.router, prefix="/messages", tags=["Messages"])
api_router.include_router(plants.router, prefix="/plants", tags=["Plants"])
api_router.include_router(uploads.router, prefix="/uploads", tags=["Uploads"])
