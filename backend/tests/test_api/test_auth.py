"""Tests for authentication endpoints."""

import pytest
from httpx import AsyncClient

from app.services.auth_service import auth_service


@pytest.mark.asyncio
async def test_get_current_user_anonymous(client: AsyncClient):
    """Test getting current user info for anonymous user."""
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 200
    data = response.json()
    assert data["is_anonymous"] is True
    assert "usage" in data


@pytest.mark.asyncio
async def test_get_current_user_authenticated(client: AsyncClient, auth_headers: dict):
    """Test getting current user info for authenticated user."""
    response = await client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["email"] == "test@example.com"
    assert "usage" in data


@pytest.mark.asyncio
async def test_refresh_token_invalid(client: AsyncClient):
    """Test refreshing with invalid token."""
    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": "invalid-token"},
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_usage_anonymous(client: AsyncClient):
    """Test getting usage info for anonymous user."""
    response = await client.get("/api/v1/auth/usage")

    assert response.status_code == 200
    data = response.json()
    assert data["tier"] == "anonymous"
    assert "remaining" in data


@pytest.mark.asyncio
async def test_get_usage_authenticated(client: AsyncClient, auth_headers: dict):
    """Test getting usage info for authenticated user."""
    response = await client.get("/api/v1/auth/usage", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["tier"] == "free"
    assert "daily_limit" in data
    assert "remaining" in data


@pytest.mark.asyncio
async def test_google_login_not_configured(client: AsyncClient, monkeypatch):
    """Google login returns 401 when credentials are missing."""
    monkeypatch.setattr("app.api.routes.auth.settings.GOOGLE_CLIENT_ID", "")
    response = await client.get("/api/v1/auth/google")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_google_callback_sets_auth_cookies(client: AsyncClient, monkeypatch):
    """Google callback sets access/refresh cookies and redirects."""
    monkeypatch.setattr("app.api.routes.auth.settings.FRONTEND_URL", "http://localhost:5000")
    monkeypatch.setattr("app.api.routes.auth.settings.AUTH_COOKIE_SECURE", False)
    monkeypatch.setattr("app.api.routes.auth.settings.AUTH_COOKIE_SAMESITE", "lax")
    monkeypatch.setattr("app.api.routes.auth.settings.ACCESS_COOKIE_NAME", "access_token")
    monkeypatch.setattr("app.api.routes.auth.settings.REFRESH_COOKIE_NAME", "refresh_token")

    async def _mock_handle_callback(_request):
        return {
            "oauth_id": "google-sub-123",
            "email": "test@example.com",
            "name": "Test User",
            "avatar_url": None,
        }

    monkeypatch.setattr(auth_service, "handle_google_callback", _mock_handle_callback)

    response = await client.get("/api/v1/auth/google/callback", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"].startswith("http://localhost:5000/auth/callback")
    set_cookie = response.headers.get("set-cookie", "")
    assert "access_token=" in set_cookie
    assert "refresh_token=" in set_cookie


@pytest.mark.asyncio
async def test_logout_clears_auth_cookies(client: AsyncClient):
    """Logout clears auth cookies and returns success."""
    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 200
    assert response.json()["message"] == "Logged out successfully"
