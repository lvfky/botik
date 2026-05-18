import time
import traceback
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from diplomat_ai.config import get_logger, settings

logger = get_logger(__name__)

_ERROR_MSG = (
    "😔 Произошла внутренняя ошибка. Попробуйте ещё раз или вернитесь в меню командой /start."
)

# Rate-limit admin alerts: one alert per error class per 5 minutes
_ALERT_COOLDOWN = 300
_last_alert: dict[str, float] = defaultdict(float)


class ErrorHandlerMiddleware(BaseMiddleware):
    """Global error handler: catches unhandled exceptions, logs them, notifies user and admin."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except TelegramAPIError:
            raise
        except Exception as exc:
            user_id = self._extract_user_id(event)
            tb = traceback.format_exc()
            logger.error(
                "unhandled exception in handler",
                user_id=user_id,
                exc_type=type(exc).__name__,
                traceback=tb,
            )
            await self._notify_user(event, data)
            await self._alert_admin(data, exc, tb, user_id)
            return None

    def _extract_user_id(self, event: TelegramObject) -> int | None:
        if isinstance(event, Update):
            if event.message and event.message.from_user:
                return event.message.from_user.id
            if event.callback_query and event.callback_query.from_user:
                return event.callback_query.from_user.id
        return None

    async def _notify_user(self, event: TelegramObject, data: dict[str, Any]) -> None:
        try:
            if isinstance(event, Update):
                if event.message:
                    await event.message.answer(_ERROR_MSG)
                elif event.callback_query:
                    await event.callback_query.answer(
                        "Произошла ошибка. Попробуйте ещё раз.", show_alert=True
                    )
                    await event.callback_query.message.answer(_ERROR_MSG)  # type: ignore[union-attr]
        except Exception as notify_exc:
            logger.error("failed to send error notification", error=str(notify_exc))

    async def _alert_admin(
        self,
        data: dict[str, Any],
        exc: Exception,
        tb: str,
        user_id: int | None,
    ) -> None:
        if not settings.admin_telegram_id:
            return

        exc_class = type(exc).__name__
        now = time.monotonic()
        if now - _last_alert[exc_class] < _ALERT_COOLDOWN:
            return
        _last_alert[exc_class] = now

        bot = data.get("bot")
        if bot is None:
            return

        tb_short = tb[-800:] if len(tb) > 800 else tb
        text = (
            f"⚠️ <b>Unhandled {exc_class}</b>\n"
            f"user_id: <code>{user_id}</code>\n\n"
            f"<pre>{tb_short}</pre>"
        )
        try:
            from aiogram.enums import ParseMode
            await bot.send_message(
                settings.admin_telegram_id,
                text,
                parse_mode=ParseMode.HTML,
            )
        except Exception as alert_exc:
            logger.error("failed to send admin error alert", error=str(alert_exc))
