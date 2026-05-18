import redis.asyncio as aioredis

from diplomat_ai.config import get_logger, settings

logger = get_logger(__name__)


class RedisCache:
    """Thin async wrapper over redis-py with graceful degradation on errors."""

    def __init__(self) -> None:
        self._client: aioredis.Redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )

    async def incr(self, key: str) -> int | None:
        try:
            return await self._client.incr(key)
        except Exception as exc:
            logger.warning("redis incr failed", key=key, error=str(exc))
            return None

    async def expire(self, key: str, seconds: int) -> None:
        try:
            await self._client.expire(key, seconds)
        except Exception as exc:
            logger.warning("redis expire failed", key=key, error=str(exc))

    async def get(self, key: str) -> str | None:
        try:
            return await self._client.get(key)
        except Exception as exc:
            logger.warning("redis get failed", key=key, error=str(exc))
            return None

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        try:
            await self._client.set(key, value, ex=ex)
        except Exception as exc:
            logger.warning("redis set failed", key=key, error=str(exc))

    async def ping(self) -> bool:
        try:
            await self._client.ping()
            return True
        except Exception:
            return False

    async def close(self) -> None:
        try:
            await self._client.aclose()
        except Exception:
            pass
