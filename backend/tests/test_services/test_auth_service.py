"""Tests for authentication primitives."""

import pytest

from app.core.security import AuthService


@pytest.fixture
def auth_service():
    """Create auth service instance with deterministic test config."""
    return AuthService(secret="test-secret", algorithm="HS256")


class TestJWTTokens:
    """Tests for JWT token creation and verification."""

    def test_create_access_token(self, auth_service):
        token = auth_service.create_access_token("test-user-id", tier="free")
        assert isinstance(token, str)
        payload = auth_service.verify_token(token)
        assert payload["sub"] == "test-user-id"
        assert payload["type"] == "access"

    def test_create_refresh_token(self, auth_service):
        token = auth_service.create_refresh_token("test-user-id")
        assert isinstance(token, str)
        payload = auth_service.verify_token(token)
        assert payload["sub"] == "test-user-id"
        assert payload["type"] == "refresh"

    def test_verify_invalid_token(self, auth_service):
        with pytest.raises(ValueError):
            auth_service.verify_token("invalid-token")
