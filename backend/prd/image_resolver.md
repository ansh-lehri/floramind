# FloraMind Backend PRD — v2.4
## Image Path Resolver: URL → Local Filesystem Path for Intelligence Layer

> **Document Version:** 2.4
> **Applies On Top Of:** PRD v2.3 (implement v2.1–v2.3 first)
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Purpose

The intelligence layer's `extraction_node` and `image_analysis_node` open images
directly from the local filesystem using PIL:

```python
# extraction_node — _prepare_image_for_gemini()
with PILImage.open(image_path) as img: ...

# image_analysis_node — _generate_image_depth_map()
input_payload={"image": open(image_path, "rb")}
```

Both expect a **filesystem path** string — e.g. `/app/uploads/abc123.jpg`.

The backend stores images via configurable storage backends (local, S3, MySQL) and
tracks them only as URLs — e.g. `/uploads/abc123.jpg` or
`https://bucket.s3.amazonaws.com/abc123.jpg`. URLs are what live in Redis
(`upload:{id}` hash, `url` field) and in the `attachments.file_url` DB column.

**The gap:** URL → filesystem path translation does not exist. This PRD specifies
the `ImagePathResolver` service that closes that gap.

---

## Background: How Images Flow Today

### Upload time
1. User POSTs to `POST /api/v1/uploads`
2. `UploadService.upload_image()` reads bytes, computes SHA-256, saves via
   `StorageBackend.save()`, stores metadata in Redis at `upload:{upload_id}`
3. For **local storage**: `LocalStorageBackend.save()` writes bytes to
   `{LOCAL_STORAGE_PATH}/{filename}` and returns URL `/uploads/{filename}`
4. For **S3**: bytes go to AWS, URL is `https://{bucket}.s3.{region}.amazonaws.com/{filename}`
   or CDN URL if configured
5. For **MySQL**: bytes go to `file_blobs` table, URL is `/api/v1/blobs/{file_hash}`

### At AI pipeline time (context assembly)
`ContextAssembler.assemble()` reads `upload:{upload_id}` from Redis and puts the
**URL** into `current_attachments[n]["file_url"]`. No filesystem path is computed.

### What the intelligence layer needs
`ImageSchema(original_image=ImageRecord(image_id=..., image_path=<PATH>))` where
`<PATH>` is something `open(image_path, "rb")` and `PILImage.open(image_path)` can
open directly. For PIL, `BytesIO` also works — but the intelligence layer code uses
`open()` not `BytesIO`, so a real filesystem path is required.

---

## Design Decision: Default to Local, Pull if Remote

The architecture decision is:

> Images must always be present on the local server disk before being passed to
> the intelligence layer. If the storage backend is local, the file is already
> there. If the storage backend is S3 or MySQL, download to a local cache directory
> before returning the path.

This keeps the intelligence layer completely unaware of storage backends. It always
gets a local filesystem path. The resolver handles the backend difference.

**Default storage is always local disk** — `STORAGE_TYPE=local` is the default and
the primary deployment mode. S3 and MySQL paths are implemented but secondary.

---

## What Is NOT Changing

- `UploadService` — unchanged
- `StorageBackend` implementations — unchanged
- Redis `upload:{id}` hash structure — unchanged (resolver reads from it)
- `ContextAssembler` — **one small addition**: adds `local_image_path` to each
  attachment info dict after calling the resolver (see Change 3)
- Intelligence layer code — unchanged (it receives a path and uses it)

---

## Change 1 — `app/config.py` — Add Resolver Configuration

Add after the existing storage settings:

```python
# Image Path Resolver
IMAGE_CACHE_DIR: str = "./uploads/cache"
# Local directory where remote images (S3, MySQL) are downloaded to.
# For STORAGE_TYPE=local this is unused — images are already on disk.
# Must be writable by the server process.
# Relative paths are resolved from the working directory at startup.

IMAGE_CACHE_TTL_HOURS: int = 24
# Hours to keep remotely-fetched images in the local cache before they
# are eligible for eviction. Eviction is not automatic — a separate
# cleanup job (outside scope of this PRD) handles it.
```

No other changes to `config.py`.

---

## Change 2 — `app/services/image_path_resolver.py` — New File

```python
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
import os
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings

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
        # Strip the /uploads/ prefix to get just the filename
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

        The file_hash from the URL IS the cache filename — it uniquely identifies
        the file and is already the SHA-256 digest.
        """
        # Extract hash from URL: /api/v1/blobs/{hash}
        blob_hash = file_url.removeprefix("/api/v1/blobs/")
        if not blob_hash:
            logger.warning(
                "ImagePathResolver._resolve_mysql_blob: cannot extract hash from '%s'",
                file_url,
            )
            return None

        # Use the blob hash as the cache filename
        cache_path = self._cache_dir / f"{blob_hash}.jpg"

        # Return cached path if already downloaded
        if cache_path.exists():
            return str(cache_path)

        # Download from local server endpoint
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
        # Determine cache filename
        if file_hash:
            cache_filename = f"{file_hash}.jpg"
        else:
            # Fallback: hash the URL to get a stable filename
            url_hash = hashlib.sha256(file_url.encode()).hexdigest()
            cache_filename = f"url_{url_hash}.jpg"

        cache_path = self._cache_dir / cache_filename

        # Return cached path if already downloaded
        if cache_path.exists():
            return str(cache_path)

        return await self._download_to_cache(file_url, cache_path)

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

            # Write to temp file first
            temp_path.write_bytes(content)

            # Atomic rename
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
            # Clean up temp file if rename did not happen
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception:
                    pass

        return None
```

### Design Notes

**Local storage is the default and fast path.** `_resolve_local` is a pure
synchronous operation — no I/O, no network, no cache. It reconstructs the path
from the URL in O(1).

**Cache deduplication by file_hash.** For S3 and MySQL, the file_hash (SHA-256)
is always available from Redis metadata. Using it as the cache filename means the
same image uploaded twice by different users hits the same cache file — no
duplicate downloads.

**Atomic writes via temp file + rename.** If two concurrent pipeline runs resolve
the same remote image simultaneously, one write wins. The other reads the completed
file. No partial file is ever returned.

**Never raises.** The outermost `try/except Exception` in `resolve()` ensures any
unexpected failure returns `None`. The intelligence layer state translator treats
`None` as "skip this image" — it still runs, just without that image's schema.

**Path traversal protection.** `_resolve_local` rejects any filename containing
`/` after stripping the prefix. This prevents a malformed URL from escaping the
uploads directory.

**Resolver call** The resolver is always called after _attach_uploads() has persisted the Redis key and after the file is confirmed written to the storage backend. For local storage, the file has no expiry — it is on disk from upload time onwards. There is no race condition between TTL expiry and resolver access.

---

## Change 3 — `app/ai/context_assembler.py` — Add `local_image_path`

### 3.1 — Import

Add at the top of the imports block:

```python
from app.services.image_path_resolver import ImagePathResolver
```

### 3.2 — Instantiate resolver

Add at the top of `ContextAssembler.__init__()` or as a module-level singleton:

```python
# Add to ContextAssembler.__init__:
self._image_resolver = ImagePathResolver()
```

### 3.3 — Resolve path for each image attachment

In `assemble()`, inside the `for upload_id in attachment_upload_ids:` loop,
**after** `attachment_info` is built and `file_hash` is extracted, add:

```python
# Resolve local filesystem path for intelligence layer
local_image_path: Optional[str] = None
file_url = metadata.get("url", "")
if file_url and metadata.get("mime_type", "").startswith("image/"):
    local_image_path = await self._image_resolver.resolve(
        file_url=file_url,
        file_hash=file_hash,
    )
    if local_image_path is None:
        logger.warning(
            "ContextAssembler: could not resolve local path for upload '%s' "
            "(url='%s') — intelligence layer will skip this image",
            upload_id,
            file_url[:80],
        )

attachment_info["local_image_path"] = local_image_path
```

### 3.4 — Resulting `attachment_info` structure

After this change, each item in `current_attachments` has this shape:

```python
{
    "upload_id": str,
    "file_url": str,           # original URL (unchanged)
    "thumbnail_url": str,
    "mime_type": str,
    "file_hash": str,
    "dimensions": {"width": int, "height": int},
    "analysis": dict | None,
    "local_image_path": str | None,   # ← NEW: absolute path or None
}
```

`local_image_path` is `None` when:
- The storage backend is not local and the download failed
- The file does not exist at the expected local path
- Any unexpected error occurred during resolution

The state translator (implemented in a later PRD) reads `local_image_path` from
each attachment to build `ImageRecord(image_path=local_image_path)` for the
intelligence layer.

---

## Change 4 — Ensure Cache Directory Exists at Startup

In `app/main.py`, inside the `lifespan` function, after the uploads directory
creation block, add:

```python
# Create image cache directory for remote storage backends
from pathlib import Path as _Path
cache_path = _Path(settings.IMAGE_CACHE_DIR)
cache_path.mkdir(parents=True, exist_ok=True)
logger.info(f"Image cache directory: {cache_path.absolute()}")
```

This ensures the cache directory exists before any resolver calls occur, regardless
of whether any remote images are resolved. For `STORAGE_TYPE=local` this directory
is unused but harmless to create.

---

## Verification Checklist

### Unit tests for `ImagePathResolver`

```
_resolve_local:
- [ ] /uploads/abc.jpg → {LOCAL_STORAGE_PATH}/abc.jpg (file exists)
- [ ] /uploads/abc.jpg → None (file does not exist on disk)
- [ ] /uploads/../etc/passwd → None (path traversal rejected)
- [ ] /uploads/ (empty filename) → None
- [ ] Returns absolute path string (not relative)

_resolve_remote / _resolve_mysql_blob:
- [ ] URL already in cache → returns cache path without HTTP call
- [ ] URL not in cache → downloads, writes to cache, returns path
- [ ] HTTP 404 → returns None, no cache file left behind
- [ ] HTTP timeout → returns None, no temp file left behind
- [ ] Two concurrent calls for same URL → both return the path, file written once
- [ ] file_hash provided → cache filename is {file_hash}.jpg
- [ ] file_hash None → cache filename is url_{url_hash}.jpg

resolve() (top-level):
- [ ] empty file_url → None (no exception)
- [ ] /uploads/... → delegates to _resolve_local
- [ ] /api/v1/blobs/... → delegates to _resolve_mysql_blob
- [ ] https://... → delegates to _resolve_remote
- [ ] unrecognised scheme → None, logs warning
- [ ] any internal exception → None (never raises)
```

### Integration test

```
- [ ] Upload image with STORAGE_TYPE=local
      → resolver returns path under LOCAL_STORAGE_PATH
      → PIL.Image.open(path) succeeds

- [ ] Upload image with STORAGE_TYPE=local, resolver called twice for same upload
      → same path returned both times (no duplicate I/O)

- [ ] Mock remote URL that returns 200 with JPEG bytes
      → file written to IMAGE_CACHE_DIR
      → resolver returns that path
      → PIL.Image.open(path) succeeds

- [ ] Mock remote URL that returns 404
      → resolver returns None
      → no file left in IMAGE_CACHE_DIR
```

### Configuration test

```
- [ ] IMAGE_CACHE_DIR defaults to "./uploads/cache"
- [ ] IMAGE_CACHE_TTL_HOURS defaults to 24
- [ ] Resolver uses resolved (absolute) path for LOCAL_STORAGE_PATH
```

---

## Implementation Order

```
Step 1 — app/config.py
  Add IMAGE_CACHE_DIR and IMAGE_CACHE_TTL_HOURS settings.

Step 2 — app/services/image_path_resolver.py
  Create file exactly as specified.
  Run unit tests for _resolve_local (no I/O needed, mock filesystem).

Step 3 — app/main.py
  Add cache directory creation to lifespan startup block.

Step 4 — app/ai/context_assembler.py
  Import ImagePathResolver, instantiate in __init__, add resolve call
  inside the attachment loop, add local_image_path to attachment_info.
  Verify: assembling a state for a local-storage upload produces
          current_attachments[0]["local_image_path"] pointing to a real file.
```

---

## Hard Constraints

- Do not modify `StorageBackend` or any of its implementations
- Do not modify `UploadService`
- Do not modify the Redis `upload:{id}` hash structure
- `resolve()` must never raise — always return `None` on failure
- `_resolve_local` must be synchronous (no async, no I/O beyond `Path.exists()`)
- Temp file must be cleaned up on any download failure
- `local_image_path` in `attachment_info` must be `None` (not absent) when
  resolution fails — state translator checks for the key's presence
- Path traversal protection is mandatory in `_resolve_local`
- The resolver must work correctly when `STORAGE_TYPE=local` with no network
  access (the remote download path must never be triggered for local URLs)

---

*FloraMind Backend PRD v2.4 — Image Path Resolver for Intelligence Layer Integration*