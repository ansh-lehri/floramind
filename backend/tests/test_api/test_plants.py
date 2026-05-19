"""Tests for plant catalog endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_search_plants_empty(client: AsyncClient):
    """Test searching plants when none exist."""
    response = await client.get("/api/v1/plants")

    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0


@pytest.mark.asyncio
async def test_search_plants_with_data(client: AsyncClient, test_plant):
    """Test searching plants with existing data."""
    response = await client.get("/api/v1/plants")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1
    assert len(data["items"]) >= 1


@pytest.mark.asyncio
async def test_search_plants_by_care_level(client: AsyncClient, test_plant):
    """Test filtering plants by care level."""
    response = await client.get("/api/v1/plants?care_level=easy")

    assert response.status_code == 200
    data = response.json()
    for plant in data["items"]:
        assert plant["care_level"] == "easy"


@pytest.mark.asyncio
async def test_search_plants_by_light_needs(client: AsyncClient, test_plant):
    """Test filtering plants by light needs."""
    response = await client.get("/api/v1/plants?light_needs=low")

    assert response.status_code == 200
    data = response.json()
    for plant in data["items"]:
        assert plant["light_needs"] == "low"


@pytest.mark.asyncio
async def test_search_plants_by_query(client: AsyncClient, test_plant):
    """Test searching plants by query string."""
    response = await client.get("/api/v1/plants?q=Test")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_get_plant_by_id(client: AsyncClient, test_plant):
    """Test getting a specific plant by ID."""
    response = await client.get(f"/api/v1/plants/{test_plant.id}")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == test_plant.id
    assert data["common_name"] == "Test Plant"


@pytest.mark.asyncio
async def test_get_plant_not_found(client: AsyncClient):
    """Test getting a non-existent plant."""
    response = await client.get("/api/v1/plants/nonexistent-id")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_search_plants_pagination(client: AsyncClient, test_plant):
    """Test plant search pagination."""
    response = await client.get("/api/v1/plants?page=1&limit=10")

    assert response.status_code == 200
    data = response.json()
    assert "page" in data
    assert "pages" in data
    assert "total" in data
    assert data["page"] == 1
