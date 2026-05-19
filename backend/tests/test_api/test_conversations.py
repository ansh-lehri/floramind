"""Tests for conversation endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_list_conversations_unauthenticated(client: AsyncClient):
    """Test listing conversations without authentication."""
    response = await client.get("/api/v1/conversations")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_conversations_empty(client: AsyncClient, auth_headers: dict):
    """Test listing conversations when none exist."""
    response = await client.get("/api/v1/conversations", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0


@pytest.mark.asyncio
async def test_create_conversation(client: AsyncClient, auth_headers: dict):
    """Test creating a new conversation."""
    response = await client.post(
        "/api/v1/conversations",
        json={"title": "Test Conversation"},
        headers=auth_headers,
    )

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Test Conversation"
    assert "id" in data


@pytest.mark.asyncio
async def test_create_and_list_conversations(client: AsyncClient, auth_headers: dict):
    """Test creating and then listing conversations."""
    # Create a conversation
    create_response = await client.post(
        "/api/v1/conversations",
        json={"title": "My Plant Questions"},
        headers=auth_headers,
    )
    assert create_response.status_code == 201
    created = create_response.json()

    # List conversations
    list_response = await client.get("/api/v1/conversations", headers=auth_headers)
    assert list_response.status_code == 200
    data = list_response.json()

    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == created["id"]


@pytest.mark.asyncio
async def test_get_conversation(client: AsyncClient, auth_headers: dict):
    """Test getting a specific conversation."""
    # Create a conversation first
    create_response = await client.post(
        "/api/v1/conversations",
        json={"title": "Test"},
        headers=auth_headers,
    )
    conv_id = create_response.json()["id"]

    # Get the conversation
    response = await client.get(
        f"/api/v1/conversations/{conv_id}",
        headers=auth_headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == conv_id
    assert data["title"] == "Test"
    assert "messages" in data


@pytest.mark.asyncio
async def test_update_conversation(client: AsyncClient, auth_headers: dict):
    """Test updating a conversation."""
    # Create a conversation
    create_response = await client.post(
        "/api/v1/conversations",
        json={"title": "Original Title"},
        headers=auth_headers,
    )
    conv_id = create_response.json()["id"]

    # Update it
    response = await client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "Updated Title"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Updated Title"


@pytest.mark.asyncio
async def test_delete_conversation(client: AsyncClient, auth_headers: dict):
    """Test deleting a conversation."""
    # Create a conversation
    create_response = await client.post(
        "/api/v1/conversations",
        json={"title": "To Delete"},
        headers=auth_headers,
    )
    conv_id = create_response.json()["id"]

    # Delete it
    delete_response = await client.delete(
        f"/api/v1/conversations/{conv_id}",
        headers=auth_headers,
    )
    assert delete_response.status_code == 204

    # Verify it's gone
    get_response = await client.get(
        f"/api/v1/conversations/{conv_id}",
        headers=auth_headers,
    )
    assert get_response.status_code == 404
