from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message, TelegramObject

from diplomat_ai.config import settings


class AdminFilter(Filter):
    """Allows handler only if event comes from configured ADMIN_TELEGRAM_ID."""

    async def __call__(self, event: TelegramObject) -> bool:
        if not settings.admin_telegram_id:
            return False
        user_id: int | None = None
        if isinstance(event, Message) and event.from_user:
            user_id = event.from_user.id
        elif isinstance(event, CallbackQuery) and event.from_user:
            user_id = event.from_user.id
        return user_id == settings.admin_telegram_id
