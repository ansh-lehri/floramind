"""Tests for conversation service."""

import pytest

from app.core.exceptions import NotFoundError
from app.services.conversation_service import ConversationService


@pytest.fixture
def conversation_service(db_session):
    return ConversationService(db_session)


@pytest.mark.asyncio
async def test_create_conversation_with_title(conversation_service):
    conversation = await conversation_service.create("test-user-id", "My Plants")
    assert conversation.user_id == "test-user-id"
    assert conversation.title == "My Plants"


@pytest.mark.asyncio
async def test_create_conversation_without_title(conversation_service):
    conversation = await conversation_service.create("test-user-id")
    assert conversation.title == "New conversation"


@pytest.mark.asyncio
async def test_get_conversation_not_found(conversation_service):
    with pytest.raises(NotFoundError):
        await conversation_service.get_by_id("nonexistent-id", user_id="test-user")
