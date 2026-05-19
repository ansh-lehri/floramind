"""Image Path Resolver — translates storage URLs to local filesystem paths.

The intelligence layer opens images directly from the filesystem. This service
takes the URL stored in Redis/DB and returns a path that is guaranteed to be
readable on the local server disk.

For local storage: returns the path directly from the URL.
For S3/CDN/MySQL: downloads to a local cache directory and returns the cache path.

Never raises — returns None on any failure so callers can skip the image.
"""

import hashlib
import logging
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings
from app.services.storage import parse_cloud_uri

logger = logging.getLogger(__name__)


class ImagePathResolver:
    """
    Resolves image storage URLs to local filesystem paths.

    Usage:
        resolver = ImagePathResolver()
        path = await resolver.resolve(file_url, file_hash)
        if path:
            # pass path to intelligence layer
    """

    def __init__(self):
        self._local_storage_path = Path(settings.LOCAL_STORAGE_PATH).resolve()
        self._cache_dir = Path(settings.IMAGE_CACHE_DIR).resolve()

    async def resolve(
        self,
        file_url: str,
        file_hash: Optional[str] = None,
    ) -> Optional[str]:
        """
        Resolve a file URL to a local filesystem path.

        Args:
            file_url: The URL stored in Redis/DB. One of:
                - "/uploads/{filename}"          (local storage)
                - "https://...s3.../{filename}"  (S3)
                - "/api/v1/blobs/{hash}"         (MySQL)
            file_hash: SHA-256 hex digest of the file. Used as cache filename
                for remotely-fetched files. Optional but strongly recommended
                for S3/MySQL paths to avoid filename collisions.

        Returns:
            Absolute path string if the file is accessible locally, None on
            any failure. The path is guaranteed to exist and be readable when
            returned.
        """
        if not file_url:
            logger.warning("ImagePathResolver.resolve: empty file_url")
            return None

        try:
            # Local storage: URL is /uploads/{filename}
            if file_url.startswith("/uploads/"):
                return self._resolve_local(file_url)

            # MySQL blob: URL is /api/v1/blobs/{hash}
            if file_url.startswith("/api/v1/blobs/"):
                return await self._resolve_mysql_blob(file_url, file_hash)

            # S3 or CDN: URL starts with https:// or http://
            if file_url.startswith("http://") or file_url.startswith("https://"):
                return await self._resolve_remote(file_url, file_hash)
            if file_url.startswith("s3://"):
                return await self._resolve_s3_uri(file_url, file_hash)
            if file_url.startswith("gs://"):
                return await self._resolve_gcs_uri(file_url, file_hash)

            logger.warning(
                "ImagePathResolver.resolve: unrecognised URL format '%s'",
                file_url[:80],
            )
            return None

        except Exception:
            logger.exception(
                "ImagePathResolver.resolve: unexpected error for URL '%s'",
                file_url[:80],
            )
            return None

    def _resolve_local(self, file_url: str) -> Optional[str]:
        """
        Resolve a local storage URL (/uploads/{filename}) to filesystem path.

        The URL /uploads/{filename} maps to {LOCAL_STORAGE_PATH}/{filename}.
        FastAPI's StaticFiles mount makes these two equivalent for HTTP clients;
        the resolver does the same mapping for filesystem access.

        Example:
            file_url = "/uploads/abc123.jpg"
            LOCAL_STORAGE_PATH = "./uploads"
            → returns "/abs/path/to/uploads/abc123.jpg"
        """
        filename = file_url.removeprefix("/uploads/")
        if not filename or "/" in filename:
            # Reject empty filenames or path traversal attempts
            logger.warning(
                "ImagePathResolver._resolve_local: invalid filename from URL '%s'",
                file_url,
            )
            return None

        absolute_path = self._local_storage_path / filename

        if not absolute_path.exists():
            logger.warning(
                "ImagePathResolver._resolve_local: file not found at '%s'",
                absolute_path,
            )
            return None

        if not absolute_path.is_file():
            logger.warning(
                "ImagePathResolver._resolve_local: path is not a file '%s'",
                absolute_path,
            )
            return None

        return str(absolute_path)

    async def _resolve_mysql_blob(
        self,
        file_url: str,
        file_hash: Optional[str],
    ) -> Optional[str]:
        """
        Resolve a MySQL blob URL (/api/v1/blobs/{hash}) to a local cache path.

        MySQL blobs are served by the backend itself at /api/v1/blobs/{hash}.
        We download from the local server's own endpoint.
        """
        blob_hash = file_url.removeprefix("/api/v1/blobs/")
        if not blob_hash:
            logger.warning(
                "ImagePathResolver._resolve_mysql_blob: cannot extract hash from '%s'",
                file_url,
            )
            return None

        cache_path = self._cache_dir / f"{blob_hash}.jpg"

        if cache_path.exists():
            return str(cache_path)

        local_url = f"http://127.0.0.1:8000{file_url}"
        return await self._download_to_cache(local_url, cache_path)

    async def _resolve_remote(
        self,
        file_url: str,
        file_hash: Optional[str],
    ) -> Optional[str]:
        """
        Resolve an S3 or CDN URL to a local cache path.

        Downloads the file to IMAGE_CACHE_DIR using the file_hash as filename
        (for deduplication). If file_hash is not available, derives a cache
        filename from the URL itself.
        """
        if file_hash:
            cache_filename = f"{file_hash}.jpg"
        else:
            url_hash = hashlib.sha256(file_url.encode()).hexdigest()
            cache_filename = f"url_{url_hash}.jpg"

        cache_path = self._cache_dir / cache_filename

        if cache_path.exists():
            return str(cache_path)

        return await self._download_to_cache(file_url, cache_path)

    async def _resolve_s3_uri(
        self,
        file_url: str,
        file_hash: Optional[str],
    ) -> Optional[str]:
        import asyncio
        import boto3

        bucket, key = parse_cloud_uri(file_url)
        if not bucket or not key:
            return None
        cache_filename = f"{file_hash or hashlib.sha256(file_url.encode()).hexdigest()}.jpg"
        cache_path = self._cache_dir / cache_filename
        if cache_path.exists():
            return str(cache_path)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        temp_path = cache_path.with_suffix(".tmp")

        def _download():
            s3 = boto3.client(
                "s3",
                aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                region_name=settings.AWS_REGION,
            )
            s3.download_file(bucket, key, str(temp_path))

        try:
            await asyncio.get_event_loop().run_in_executor(None, _download)
            temp_path.rename(cache_path)
            return str(cache_path)
        except Exception:
            logger.exception("ImagePathResolver._resolve_s3_uri failed for '%s'", file_url[:80])
            return None
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    async def _resolve_gcs_uri(
        self,
        file_url: str,
        file_hash: Optional[str],
    ) -> Optional[str]:
        import asyncio
        from google.cloud import storage

        bucket, key = parse_cloud_uri(file_url)
        if not bucket or not key:
            return None
        cache_filename = f"{file_hash or hashlib.sha256(file_url.encode()).hexdigest()}.jpg"
        cache_path = self._cache_dir / cache_filename
        if cache_path.exists():
            return str(cache_path)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        temp_path = cache_path.with_suffix(".tmp")

        def _download():
            client = storage.Client(project=settings.GCP_PROJECT_ID or None)
            blob = client.bucket(bucket).blob(key)
            blob.download_to_filename(str(temp_path))

        try:
            await asyncio.get_event_loop().run_in_executor(None, _download)
            temp_path.rename(cache_path)
            return str(cache_path)
        except Exception:
            logger.exception("ImagePathResolver._resolve_gcs_uri failed for '%s'", file_url[:80])
            return None
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    async def _download_to_cache(
        self,
        url: str,
        cache_path: Path,
    ) -> Optional[str]:
        """
        Download a file from URL and save to cache_path.

        Creates cache directory if it does not exist.
        Writes to a temp file first then renames atomically to avoid
        partial files being picked up by concurrent resolver calls.

        Returns the cache path string on success, None on failure.
        """
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            logger.exception(
                "ImagePathResolver._download_to_cache: "
                "failed to create cache dir '%s'",
                self._cache_dir,
            )
            return None

        temp_path = cache_path.with_suffix(".tmp")

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(url)
                response.raise_for_status()
                content = response.content

            temp_path.write_bytes(content)
            temp_path.rename(cache_path)

            logger.info(
                "ImagePathResolver: downloaded '%s' → '%s' (%d bytes)",
                url[:80],
                cache_path,
                len(content),
            )
            return str(cache_path)

        except httpx.HTTPStatusError as exc:
            logger.warning(
                "ImagePathResolver._download_to_cache: HTTP %d for '%s'",
                exc.response.status_code,
                url[:80],
            )
        except httpx.TimeoutException:
            logger.warning(
                "ImagePathResolver._download_to_cache: timeout for '%s'",
                url[:80],
            )
        except Exception:
            logger.exception(
                "ImagePathResolver._download_to_cache: failed for '%s'",
                url[:80],
            )
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception:
                    pass

        return None
