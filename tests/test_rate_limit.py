import pytest
from unittest.mock import AsyncMock

from diplomat_ai.bot.middlewares.rate_limit import RateLimitMiddleware


@pytest.fixture
def cache():
    mock = AsyncMock()
    mock.incr.return_value = 1
    mock.expire.return_value = True
    return mock


@pytest.fixture
def middleware(cache):
    return RateLimitMiddleware(cache)


async def test_first_request_not_limited(middleware, cache):
    cache.incr.return_value = 1
    result = await middleware._check_rate_limit(12345)
    assert result is False


async def test_sets_expiry_on_first_request(middleware, cache):
    cache.incr.return_value = 1
    await middleware._check_rate_limit(12345)
    cache.expire.assert_called_once_with("rl:12345", 60)


async def test_subsequent_requests_not_limited(middleware, cache):
    cache.incr.return_value = 10
    result = await middleware._check_rate_limit(42)
    assert result is False


async def test_rate_limit_exceeded(middleware, cache):
    from diplomat_ai.config import settings
    cache.incr.return_value = settings.rate_limit_per_minute + 1
    result = await middleware._check_rate_limit(99)
    assert result is True


async def test_redis_unavailable_allows_request(middleware, cache):
    cache.incr.return_value = None  # Redis down
    result = await middleware._check_rate_limit(777)
    assert result is False  # graceful degradation — never block


async def test_rate_limit_key_includes_user_id(middleware, cache):
    cache.incr.return_value = 1
    await middleware._check_rate_limit(55555)
    cache.incr.assert_called_once_with("rl:55555")
