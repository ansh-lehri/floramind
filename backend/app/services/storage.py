"""Storage backend abstraction for FloraMind file uploads.

Three backends: local filesystem, AWS S3, MySQL LONGBLOB.
Selected at startup based on STORAGE_TYPE config.
All backends share the same interface so the upload service is backend-agnostic.
"""

import base64
import hashlib
import logging
import os
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

import aiofiles
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)


class StorageBackend(ABC):
    """Abstract interface for file storage."""

    @abstractmethod
    async def save(
        self,
        content: bytes,
        filename: str,
        content_type: str,
    ) -> str:
        """
        Save file content and return its publicly accessible URL.

        Args:
            content: Raw file bytes.
            filename: Desired filename (with extension).
            content_type: MIME type of the file.

        Returns:
            Publicly accessible URL string.
        """

    @abstractmethod
    async def delete(self, url: str) -> None:
        """Delete a file by its URL. Silently ignores missing files."""


class LocalStorageBackend(StorageBackend):
    """Saves files to the local filesystem. Served by FastAPI StaticFiles."""

    def __init__(self):
        self.storage_path = Path(settings.LOCAL_STORAGE_PATH)
        self.storage_path.mkdir(parents=True, exist_ok=True)

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        file_path = self.storage_path / filename
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
        return f"/uploads/{filename}"

    async def delete(self, url: str) -> None:
        filename = url.split("/")[-1]
        file_path = self.storage_path / filename
        if file_path.exists():
            file_path.unlink()


class S3StorageBackend(StorageBackend):
    """Saves files to AWS S3. Uses boto3 via run_in_executor for async compat."""

    def __init__(self):
        import concurrent.futures
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError

        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        self._s3 = boto3.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
        )
        self._bucket = settings.AWS_BUCKET_NAME
        self._cdn_url = settings.CDN_URL.rstrip("/") if settings.CDN_URL else None

    def _build_url(self, key: str) -> str:
        # Use canonical URI for source-aware downstream handling.
        return f"s3://{self._bucket}/{key}"

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        import asyncio
        loop = asyncio.get_event_loop()

        def _upload():
            self._s3.put_object(
                Bucket=self._bucket,
                Key=filename,
                Body=content,
                ContentType=content_type,
            )

        await loop.run_in_executor(self._executor, _upload)
        return self._build_url(filename)

    async def delete(self, url: str) -> None:
        import asyncio
        from botocore.exceptions import BotoCoreError, ClientError

        key = _extract_object_key(url)
        if not key:
            return
        loop = asyncio.get_event_loop()

        def _delete():
            try:
                self._s3.delete_object(Bucket=self._bucket, Key=key)
            except (BotoCoreError, ClientError) as e:
                logger.warning(f"S3 delete failed for key {key}: {e}")

        await loop.run_in_executor(self._executor, _delete)


class GCSStorageBackend(StorageBackend):
    """Saves files to Google Cloud Storage via google-cloud-storage."""

    def __init__(self):
        import concurrent.futures
        from google.cloud import storage

        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        self._bucket = settings.GCP_BUCKET_NAME
        if not self._bucket:
            raise ValueError("GCP_BUCKET_NAME is required when STORAGE_TYPE=gcp")

        # Optional inline credentials for environments where file mounting is hard.
        if settings.GCP_CREDENTIALS_JSON and not settings.GCP_CREDENTIALS_FILE:
            credentials_json = base64.b64decode(settings.GCP_CREDENTIALS_JSON).decode("utf-8")
            temp_path = Path(settings.IMAGE_CACHE_DIR) / "gcp_credentials.json"
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_text(credentials_json, encoding="utf-8")
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(temp_path)
        elif settings.GCP_CREDENTIALS_FILE:
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = settings.GCP_CREDENTIALS_FILE

        self._client = storage.Client(project=settings.GCP_PROJECT_ID or None)
        self._bucket_ref = self._client.bucket(self._bucket)

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        import asyncio

        loop = asyncio.get_event_loop()

        def _upload():
            blob = self._bucket_ref.blob(filename)
            blob.upload_from_string(content, content_type=content_type)

        await loop.run_in_executor(self._executor, _upload)
        return f"gs://{self._bucket}/{filename}"

    async def delete(self, url: str) -> None:
        import asyncio

        key = _extract_object_key(url)
        if not key:
            return
        loop = asyncio.get_event_loop()

        def _delete():
            try:
                blob = self._bucket_ref.blob(key)
                blob.delete()
            except Exception as e:
                logger.warning(f"GCS delete failed for key {key}: {e}")

        await loop.run_in_executor(self._executor, _delete)


class MySQLStorageBackend(StorageBackend):
    """Saves file bytes as LONGBLOB in the file_blobs table.

    Deduplicates by file hash — if a file with the same hash already exists,
    returns its URL without inserting a duplicate row.

    Files are served by GET /api/v1/blobs/{hash}.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        from sqlalchemy import select
        from app.models.file_blob import FileBlob

        file_hash = hashlib.sha256(content).hexdigest()

        # Check for existing file with same hash (deduplication)
        result = await self.db.execute(
            select(FileBlob).where(FileBlob.file_hash == file_hash)
        )
        existing = result.scalar_one_or_none()
        if existing:
            return f"/api/v1/blobs/{file_hash}"

        blob = FileBlob(
            id=str(uuid.uuid4()),
            file_hash=file_hash,
            content_type=content_type,
            data=content,
        )
        self.db.add(blob)
        await self.db.flush()
        return f"/api/v1/blobs/{file_hash}"

    async def delete(self, url: str) -> None:
        from sqlalchemy import delete as sql_delete
        from app.models.file_blob import FileBlob

        file_hash = url.split("/")[-1]
        await self.db.execute(
            sql_delete(FileBlob).where(FileBlob.file_hash == file_hash)
        )


def get_storage_backend(db: AsyncSession = None) -> StorageBackend:
    """
    Factory function. Returns the configured storage backend.

    Args:
        db: Required only when STORAGE_TYPE=mysql.
    """
    storage_type = settings.STORAGE_TYPE.lower()

    if storage_type in ("s3", "aws"):
        return S3StorageBackend()
    elif storage_type == "gcp":
        return GCSStorageBackend()
    elif storage_type == "mysql":
        if db is None:
            raise ValueError("MySQLStorageBackend requires a db session")
        return MySQLStorageBackend(db)
    else:
        return LocalStorageBackend()


def infer_image_source_from_path(image_path: str) -> str:
    """Infer image source from canonical URI/path."""
    if image_path.startswith("s3://"):
        return "aws"
    if image_path.startswith("gs://"):
        return "gcp"
    return "local"


def parse_cloud_uri(image_path: str) -> tuple[str | None, str | None]:
    """
    Parse s3://bucket/key or gs://bucket/key into (bucket, key).
    Returns (None, None) for local/unrecognized paths.
    """
    if image_path.startswith("s3://") or image_path.startswith("gs://"):
        rest = image_path.split("://", 1)[1]
        if "/" not in rest:
            return rest, ""
        bucket, key = rest.split("/", 1)
        return bucket, key
    return None, None


def _extract_object_key(url: str) -> str | None:
    if url.startswith("s3://") or url.startswith("gs://"):
        _, key = parse_cloud_uri(url)
        return key
    if url.startswith("http://") or url.startswith("https://"):
        return url.split("/")[-1]
    if url.startswith("/uploads/"):
        return url.removeprefix("/uploads/")
    return None
