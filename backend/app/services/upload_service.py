"""File upload service."""

import asyncio
import hashlib
import io
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import UploadFile
from PIL import Image

from app.config import settings
from app.core.exceptions import ValidationError
from app.core.redis import RedisClient
from app.services.storage import (
    StorageBackend,
    infer_image_source_from_path,
    parse_cloud_uri,
)


class UploadService:
    """Service for handling file uploads."""

    ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    MAX_SIZE = settings.rate_limits.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def __init__(self, redis: RedisClient, storage_backend: StorageBackend):
        self.redis = redis
        self.storage_backend = storage_backend

    async def upload_image(self, file: UploadFile, user_id: Optional[str] = None) -> dict:
        """Upload and process an image."""
        # Validate content type
        if file.content_type not in self.ALLOWED_TYPES:
            raise ValidationError(
                f"Invalid file type. Allowed: {', '.join(self.ALLOWED_TYPES)}"
            )

        # Read content
        content = await file.read()

        # Validate size
        if len(content) > self.MAX_SIZE:
            raise ValidationError(
                f"File too large. Maximum size: {settings.rate_limits.MAX_UPLOAD_SIZE_MB}MB"
            )

        # Compute SHA-256 hash for deduplication and analysis cache
        file_hash = hashlib.sha256(content).hexdigest()

        # Get image dimensions
        try:
            image = Image.open(io.BytesIO(content))
            width, height = image.size
        except Exception as e:
            raise ValidationError(f"Invalid image file: {e}")

        # Generate unique ID and filenames
        upload_id = str(uuid.uuid4())
        ext = self._get_extension(file.content_type)
        filename = f"{upload_id}{ext}"
        thumbnail_filename = f"{upload_id}_thumb.jpg"

        # Save original via storage backend
        file_url = await self.storage_backend.save(content, filename, file.content_type)

        # Generate thumbnail and save via storage backend
        thumbnail_bytes = await self._generate_thumbnail_bytes(content)
        thumbnail_url = await self.storage_backend.save(
            thumbnail_bytes, thumbnail_filename, "image/jpeg"
        )

        image_source = infer_image_source_from_path(file_url)
        bucket, object_key = parse_cloud_uri(file_url)
        thumb_bucket, thumb_object_key = parse_cloud_uri(thumbnail_url)

        # Store upload metadata in Redis (expires if not used)
        expiry = settings.rate_limits.UPLOAD_EXPIRY_HOURS * 3600
        upload_data = {
            "id": upload_id,
            "url": file_url,
            "image_path": file_url,
            "image_source": image_source,
            "bucket": bucket or "",
            "object_key": object_key or "",
            "thumbnail_url": thumbnail_url,
            "thumbnail_path": thumbnail_url,
            "thumbnail_bucket": thumb_bucket or "",
            "thumbnail_object_key": thumb_object_key or "",
            "mime_type": file.content_type,
            "file_size": len(content),
            "width": width,
            "height": height,
            "original_filename": file.filename or "",
            "user_id": user_id or "anonymous",
            "file_hash": file_hash,
            "created_at": datetime.utcnow().isoformat(),
        }

        await self.redis.hset(f"upload:{upload_id}", mapping={
            k: str(v) for k, v in upload_data.items()
        })
        await self.redis.expire(f"upload:{upload_id}", expiry)

        # Trigger image analysis in background (don't await)
        # Check if analysis already exists for this hash
        existing_analysis = await self.redis.get(f"img_analysis:{file_hash}")
        if not existing_analysis:
            # Import here to avoid circular imports
            from app.ai.image_analysis import run_image_analysis
            asyncio.create_task(run_image_analysis(file_hash, file_url, self.redis))

        # Calculate expiry time
        expires_at = datetime.utcnow() + timedelta(seconds=expiry)

        return {
            "id": upload_id,
            "url": file_url,
            "image_path": file_url,
            "image_source": image_source,
            "thumbnail_url": thumbnail_url,
            "mime_type": file.content_type,
            "file_size": len(content),
            "dimensions": {"width": width, "height": height},
            "expires_at": expires_at,
        }

    async def get_upload(self, upload_id: str) -> Optional[dict]:
        """Get upload metadata."""
        data = await self.redis.hgetall(f"upload:{upload_id}")
        if not data:
            return None

        return {
            "id": data.get("id"),
            "url": data.get("url"),
            "image_path": data.get("image_path") or data.get("url"),
            "image_source": data.get("image_source") or "local",
            "bucket": data.get("bucket") or "",
            "object_key": data.get("object_key") or "",
            "thumbnail_url": data.get("thumbnail_url"),
            "mime_type": data.get("mime_type"),
            "file_size": int(data.get("file_size", 0)),
            "dimensions": {
                "width": int(data.get("width", 0)),
                "height": int(data.get("height", 0)),
            },
            "file_hash": data.get("file_hash"),
        }

    async def delete_upload(self, upload_id: str) -> bool:
        """Delete an upload."""
        data = await self.redis.hgetall(f"upload:{upload_id}")
        if not data:
            return False

        # Delete files via storage backend
        url = data.get("url", "")
        thumbnail_url = data.get("thumbnail_url", "")

        if url:
            await self.storage_backend.delete(url)

        if thumbnail_url:
            await self.storage_backend.delete(thumbnail_url)

        # Delete Redis entry
        await self.redis.delete(f"upload:{upload_id}")
        return True

    async def mark_upload_used(self, upload_id: str) -> None:
        """Mark an upload as used (attached to a message), removing expiry."""
        # Remove expiry so it doesn't get auto-deleted
        await self.redis.client.persist(f"upload:{upload_id}")

    async def _generate_thumbnail_bytes(
        self, content: bytes, size: tuple = (200, 200)
    ) -> bytes:
        """Generate a thumbnail from image content and return bytes."""
        image = Image.open(io.BytesIO(content))

        # Convert to RGB if necessary
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")

        # Generate thumbnail
        image.thumbnail(size, Image.Resampling.LANCZOS)

        # Return as bytes
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        return buffer.getvalue()

    def _get_extension(self, content_type: str) -> str:
        """Get file extension from content type."""
        extensions = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }
        return extensions.get(content_type, ".jpg")
