"""Upload routes."""

from fastapi import APIRouter, File, UploadFile

from app.api.deps import CurrentUserOptional, UploadServiceDep
from app.core.exceptions import NotFoundError
from app.schemas.upload import UploadResponse

router = APIRouter()


@router.post("", response_model=UploadResponse, status_code=201)
async def upload_file(
    user_ctx: CurrentUserOptional,
    upload_service: UploadServiceDep,
    file: UploadFile = File(...),
):
    """Upload a file (image)."""
    user_id = user_ctx.user_id if not user_ctx.is_anonymous else None
    result = await upload_service.upload_image(file, user_id)

    return UploadResponse(
        id=result["id"],
        url=result["url"],
        thumbnail_url=result.get("thumbnail_url"),
        mime_type=result["mime_type"],
        file_size=result["file_size"],
        dimensions=result.get("dimensions"),
        expires_at=result.get("expires_at"),
    )


@router.get("/{upload_id}", response_model=UploadResponse)
async def get_upload(
    upload_id: str,
    user_ctx: CurrentUserOptional,
    upload_service: UploadServiceDep,
):
    """Get upload status/metadata."""
    result = await upload_service.get_upload(upload_id)
    if not result:
        raise NotFoundError("Upload not found or expired")

    return UploadResponse(
        id=result["id"],
        url=result["url"],
        thumbnail_url=result.get("thumbnail_url"),
        mime_type=result["mime_type"],
        file_size=result["file_size"],
        dimensions=result.get("dimensions"),
    )


@router.delete("/{upload_id}", status_code=204)
async def delete_upload(
    upload_id: str,
    user_ctx: CurrentUserOptional,
    upload_service: UploadServiceDep,
):
    """Delete an upload."""
    deleted = await upload_service.delete_upload(upload_id)
    if not deleted:
        raise NotFoundError("Upload not found or expired")
