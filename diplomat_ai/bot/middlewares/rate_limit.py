from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.cache.redis_cache import RedisCache

logger = get_logger(__name__)

_RATE_LIMIT_MSG = (
    "⚠️ Вы отправляете сообщения слишком часто. "
    f"Пожалуйста, подождите немного (лимит: {settings.rate_limit_per_minute} сообщений в минуту)."
)


class RateLimitMiddleware(BaseMiddleware):
    """
    Fixed-window rate limiter: max N messages per user per 60 seconds.
    If Redis is unavailable, rate limiting is skipped (graceful degradation).
    """

    def __init__(self, cache: RedisCache) -> None:
        self._cache = cache
        super().__init__()

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_id = self._extract_user_id(event)
        if user_id is None:
            return await handler(event, data)

        is_limited = await self._check_rate_limit(user_id)
        if is_limited:
            await self._send_limit_notice(event)
            return None

        return await handler(event, data)

    def _extract_user_id(self, event: TelegramObject) -> int | None:
        if isinstance(event, Update):
            if event.message and event.message.from_user:
                return event.message.from_user.id
            if event.callback_query and event.callback_query.from_user:
                return event.callback_query.from_user.id
        return None

    async def _check_rate_limit(self, user_id: int) -> bool:
        """Return True if user has exceeded the rate limit."""
        key = f"rl:{user_id}"
        count = await self._cache.incr(key)

        if count is None:
            # Redis unavailable — allow request
            return False

        if count == 1:
            # First request in this window — set expiry
            await self._cache.expire(key, 60)

        if count > settings.rate_limit_per_minute:
            logger.warning("rate limit exceeded", user_id=user_id, count=count)
            return True

        return False

    async def _send_limit_notice(self, event: TelegramObject) -> None:
        if isinstance(event, Update):
            if event.message:
                await event.message.answer(_RATE_LIMIT_MSG)
            elif event.callback_query:
                await event.callback_query.answer(
                    "Слишком много запросов. Подождите немного.", show_alert=True
                )
