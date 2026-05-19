"""Message routes."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, MessageServiceDep
from app.schemas.message import (
    AttachmentResponse,
    MessageEventResponse,
    MessageEventsResponse,
    MessageMetadata,
    MessageResponse,
    PlacementDetails,
    RecommendationResponse,
)

router = APIRouter()


@router.get("/{message_id}", response_model=MessageResponse)
async def get_message(
    message_id: str,
    user: CurrentUser,
    message_service: MessageServiceDep,
):
    """Get a single message with full details."""
    message = await message_service.get_by_id(message_id)

    # Build response
    attachments = [
        AttachmentResponse(
            id=a.id,
            type=a.file_type,
            url=a.file_url,
            thumbnail_url=a.thumbnail_url,
            file_size=a.file_size,
            dimensions=a.dimensions,
            analysis=a.analysis,
        )
        for a in message.attachments
    ]

    recommendations = [
        RecommendationResponse(
            plant_id=r.plant_id,
            common_name=r.plant.common_name,
            scientific_name=r.plant.scientific_name,
            image_url=r.plant.image_url,
            care_level=r.plant.care_level,
            confidence=r.confidence,
            reasoning=r.reasoning,
            placement_zone=r.placement_zone,
            placement_details=PlacementDetails(**r.placement_details) if r.placement_details else None,
        )
        for r in message.recommendations
    ]

    metadata = None
    if message.metadata:
        metadata = MessageMetadata(
            model=message.metadata.get("model"),
            tokens_used=message.metadata.get("tokens_used"),
            processing_time_ms=message.metadata.get("processing_time_ms"),
            engines_used=message.metadata.get("engines_used", []),
        )

    return MessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        content_type=message.content_type,
        intent=message.intent,
        intent_confidence=message.intent_confidence,
        status=message.status,
        attachments=attachments,
        recommendations=recommendations,
        metadata=metadata,
        created_at=message.created_at,
    )


@router.get("/{message_id}/events", response_model=MessageEventsResponse)
async def get_message_events(
    message_id: str,
    user: CurrentUser,
    message_service: MessageServiceDep,
):
    """Get streaming events for a message (for replay)."""
    events = await message_service.get_events(message_id)

    return MessageEventsResponse(
        message_id=message_id,
        events=[
            MessageEventResponse(
                type=e.event_type,
                data=e.event_data,
                sequence=e.sequence,
            )
            for e in events
        ],
    )
