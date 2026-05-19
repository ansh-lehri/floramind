"""Tests for rate limiter service."""

import pytest
from unittest.mock import AsyncMock

from app.services.rate_limiter import DailyRateLimiter


@pytest.fixture
def rate_limiter(mock_redis):
    return DailyRateLimiter(mock_redis)


@pytest.mark.asyncio
async def test_check_limit_under_limit(rate_limiter, mock_redis):
    mock_redis.get.return_value = "3"
    allowed, used, limit = await rate_limiter.check_limit("test-user", "free")
    assert allowed is True
    assert used == 3
    assert limit == rate_limiter.limits["free"]


@pytest.mark.asyncio
async def test_check_and_increment_blocks_over_limit(rate_limiter, mock_redis):
    mock_redis.incr.return_value = rate_limiter.limits["free"] + 1
    mock_redis.client.decr = AsyncMock(return_value=rate_limiter.limits["free"])
    allowed, used, limit = await rate_limiter.check_and_increment("test-user", "free")
    assert allowed is False
    assert used == limit


@pytest.mark.asyncio
async def test_premium_is_unlimited(rate_limiter):
    allowed, used, limit = await rate_limiter.check_limit("premium-user", "premium")
    assert allowed is True
    assert isinstance(used, int)
    assert limit == rate_limiter.limits["premium"]


@pytest.mark.asyncio
async def test_get_usage_shape(rate_limiter, mock_redis):
    mock_redis.get.return_value = "2"
    usage = await rate_limiter.get_usage("test-user", "free")
    assert usage["tier"] == "free"
    assert "daily_limit" in usage
    assert "chats_today" in usage
    assert "remaining" in usage
