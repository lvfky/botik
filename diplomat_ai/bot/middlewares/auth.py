from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from diplomat_ai.config import get_logger
from diplomat_ai.core.services.user_service import UserService

logger = get_logger(__name__)


class AuthMiddleware(BaseMiddleware):
    """
    Ensure every non-/start request comes from a registered user.
    Injects `db_user` into handler data if user exists.
    Blocks unregistered users (except /start) and prompts them to register.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user_service: UserService = data["user_service"]
        tg_user = None

        if isinstance(event, Update):
            if event.message:
                tg_user = event.message.from_user
            elif event.callback_query:
                tg_user = event.callback_query.from_user

        if tg_user is None:
            return await handler(event, data)

        # Always allow /start — user_service.get_or_create is called there
        if isinstance(event, Update) and event.message:
            text = event.message.text or ""
            if text.startswith("/start"):
                return await handler(event, data)

        db_user = await user_service.get_user(tg_user.id)

        if db_user is None:
            # User not registered — redirect to /start
            if isinstance(event, Update):
                if event.message:
                    await event.message.answer(
                        "👋 Пожалуйста, запустите бота командой /start для регистрации."
                    )
                elif event.callback_query:
                    await event.callback_query.answer(
                        "Сначала запустите /start.", show_alert=True
                    )
            logger.info("blocked unregistered user", user_id=tg_user.id)
            return None

        data["db_user"] = db_user
        return await handler(event, data)
