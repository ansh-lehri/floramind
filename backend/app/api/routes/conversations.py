"""Conversation routes."""

import math
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response

from app.api.deps import (
    AnonymousServiceDep,
    ConversationServiceDep,
    CurrentUser,
    CurrentUserOptional,
    MessageServiceDep,
    RateLimiterDep,
    StreamManagerDep,
    UserServiceDep,
)
from app.config import settings
from app.core.exceptions import RateLimitError
from app.schemas.conversation import (
    ConversationCreate,
    ConversationListResponse,
    ConversationResponse,
    ConversationSummary,
    ConversationUpdate,
)
from app.ai.pipeline import run_ai_pipeline
from app.schemas.message import (
    AttachmentResponse,
    MessageAcceptedResponse,
    MessageCreate,
    MessageListResponse,
    MessageSummary,
)

router = APIRouter()

def _safe_conversation_stats(conversation) -> tuple[int, Optional[object]]:
    """
    Avoid lazy-loading relationship attributes in async response building.
    """
    if "messages" in conversation.__dict__ and conversation.messages is not None:
        count = len(conversation.messages)
        last = conversation.messages[-1].created_at if count else None
        return count, last
    return 0, None


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    archived: bool = Query(False),
):
    """List user's conversations with pagination."""
    conversations, total = await conversation_service.list_for_user(
        user.id, page=page, limit=limit, archived=archived
    )

    pages = math.ceil(total / limit) if total > 0 else 1

    return ConversationListResponse(
        items=[
            ConversationSummary(
                id=c.id,
                title=c.title,
                summary=c.summary,
                thumbnail_url=c.thumbnail_url,
                message_count=_safe_conversation_stats(c)[0],
                last_message_at=_safe_conversation_stats(c)[1],
                created_at=c.created_at,
            )
            for c in conversations
        ],
        total=total,
        page=page,
        pages=pages,
        has_more=page < pages,
    )


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    request: Request,
    response: Response,
    user_ctx: CurrentUserOptional,
    conversation_service: ConversationServiceDep,
    anon_service: AnonymousServiceDep,
    user_service: UserServiceDep,
    data: ConversationCreate,
):
    """Create a new conversation (works for both authenticated and anonymous users)."""
    if user_ctx.is_anonymous:
        # For anonymous users, get or create anon session
        client_ip = request.client.host if request.client else "unknown"
        anon_token, _ = await anon_service.get_or_create_anon_session(
            user_ctx.anon_token, response, client_ip
        )
        # Create or get anonymous user in database
        anon_user = await user_service.get_or_create_anonymous_user(anon_token)
        user_id = anon_user.id
    else:
        user_id = user_ctx.user_id

    conversation = await conversation_service.create(user_id, data.title)

    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        summary=conversation.summary,
        thumbnail_url=conversation.thumbnail_url,
        message_count=0,
        last_message_at=None,
        created_at=conversation.created_at,
    )


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: str,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
):
    """Get conversation with recent messages."""
    conversation = await conversation_service.get_by_id(
        conversation_id, user.id, include_messages=True
    )

    return ConversationResponse(
        id=conversation.id,
        title=conversation.title,
        summary=conversation.summary,
        thumbnail_url=conversation.thumbnail_url,
        is_archived=conversation.is_archived,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[
            MessageSummary(
                id=m.id,
                role=m.role,
                content=m.content,
                attachments=[
                    AttachmentResponse(
                        id=a.id,
                        type=a.file_type,
                        url=a.file_url,
                        thumbnail_url=a.thumbnail_url,
                    )
                    for a in m.attachments
                ],
                created_at=m.created_at,
            )
            for m in conversation.messages[-50:]  # Last 50 messages
        ],
    )


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    conversation_id: str,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
    data: ConversationUpdate,
):
    """Update conversation title or archive status."""
    conversation = await conversation_service.update(
        conversation_id,
        user.id,
        title=data.title,
        is_archived=data.is_archived,
    )

    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        summary=conversation.summary,
        thumbnail_url=conversation.thumbnail_url,
        message_count=_safe_conversation_stats(conversation)[0],
        last_message_at=_safe_conversation_stats(conversation)[1],
        created_at=conversation.created_at,
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
):
    """Delete a conversation permanently."""
    await conversation_service.delete(conversation_id, user.id)


@router.get("/{conversation_id}/messages", response_model=MessageListResponse)
async def list_messages(
    conversation_id: str,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
    message_service: MessageServiceDep,
    before: Optional[str] = Query(None),
    after: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
):
    """Get paginated messages in a conversation."""
    # Verify access
    await conversation_service.get_by_id(conversation_id, user.id)

    messages, has_more = await message_service.list_for_conversation(
        conversation_id, before=before, after=after, limit=limit
    )

    return MessageListResponse(
        items=[
            MessageSummary(
                id=m.id,
                role=m.role,
                content=m.content,
                attachments=[
                    AttachmentResponse(
                        id=a.id,
                        type=a.file_type,
                        url=a.file_url,
                        thumbnail_url=a.thumbnail_url,
                    )
                    for a in m.attachments
                ],
                created_at=m.created_at,
            )
            for m in messages
        ],
        has_more=has_more,
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageAcceptedResponse,
    status_code=202,
)
async def create_message(
    conversation_id: str,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    user_ctx: CurrentUserOptional,
    conversation_service: ConversationServiceDep,
    message_service: MessageServiceDep,
    rate_limiter: RateLimiterDep,
    anon_service: AnonymousServiceDep,
    user_service: UserServiceDep,
    stream_manager: StreamManagerDep,
    data: MessageCreate,
):
    """Send a message and trigger AI processing."""
    # Handle anonymous vs authenticated users
    if user_ctx.is_anonymous:
        # Get or create anonymous session
        client_ip = request.client.host if request.client else "unknown"
        anon_token, _ = await anon_service.get_or_create_anon_session(
            user_ctx.anon_token, response, client_ip
        )
        # Create or get anonymous user in database
        anon_user = await user_service.get_or_create_anonymous_user(anon_token)
        user_id = anon_user.id

        # Check anonymous rate limit
        allowed, _ = await anon_service.check_anon_limit(anon_token)
        if not allowed:
            raise RateLimitError(
                f"Anonymous chat limit of {settings.rate_limits.ANON_CHAT_LIMIT} reached. Sign up to continue!",
                limit=settings.rate_limits.ANON_CHAT_LIMIT,
                remaining=0,
            )
        # Increment anonymous usage
        await anon_service.increment_anon_usage(anon_token)
    else:
        user_id = user_ctx.user_id

    # Verify access to conversation
    await conversation_service.get_by_id(conversation_id, user_id)

    # Check rate limit for authenticated users (skip for anonymous - already checked above)
    if not user_ctx.is_anonymous:
        allowed, _, limit = await rate_limiter.check_and_increment(
            user_id, user_ctx.tier
        )
        if not allowed:
            usage = await rate_limiter.get_usage(user_id, user_ctx.tier)
            raise RateLimitError(
                f"Daily limit of {limit} chats reached",
                reset_at=usage.get("reset_at"),
                limit=limit,
                remaining=0,
            )

    # Create user message
    attachment_ids = [a.upload_id for a in data.attachments] if data.attachments else None
    user_message = await message_service.create_user_message(
        conversation_id, data.content, attachment_ids
    )

    # Create pending assistant message
    assistant_message = await message_service.create_assistant_message(
        conversation_id, user_message.id
    )

    # Build WebSocket URL
    ws_scheme = "wss" if request.url.scheme == "https" else "ws"
    stream_url = f"{ws_scheme}://{request.url.netloc}/ws/stream/{conversation_id}"

    # Collect attachment upload IDs
    attachment_upload_ids = [a.upload_id for a in (data.attachments or [])]

    # Trigger AI processing in background
    background_tasks.add_task(
        run_ai_pipeline,
        conversation_id=conversation_id,
        assistant_message_id=assistant_message.id,
        user_message_id=user_message.id,
        user_id=user_id,
        tier=user_ctx.tier,
        message_content=data.content,
        attachment_upload_ids=attachment_upload_ids,
    )

    return MessageAcceptedResponse(
        message_id=assistant_message.id,
        status="processing",
        stream_url=stream_url,
    )
