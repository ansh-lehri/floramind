"""Route to serve file blobs from MySQL storage.

Only registered when STORAGE_TYPE=mysql (see app/main.py).
No authentication required — URLs are content-addressed (opaque SHA-256 hashes).
"""

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import DBSession
from app.core.exceptions import NotFoundError
from app.models.file_blob import FileBlob

router = APIRouter()


@router.get("/{file_hash}")
async def get_blob(file_hash: str, db: DBSession) -> Response:
    """
    Serve a raw file by its SHA-256 hash.

    Path parameter must be exactly 64 hex characters.
    Returns 404 if the hash is not found in file_blobs.
    """
    result = await db.execute(
        select(FileBlob).where(FileBlob.file_hash == file_hash)
    )
    blob = result.scalar_one_or_none()

    if not blob:
        raise NotFoundError("File not found")

    return Response(
        content=blob.data,
        media_type=blob.content_type,
    )
