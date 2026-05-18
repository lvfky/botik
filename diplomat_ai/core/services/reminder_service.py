"""Push reminders for inactive users.

Looks up users who haven't been active for N days and sends them a Telegram
nudge. Tracks `last_reminder_sent_at` to avoid spamming on consecutive runs.
Marks the user as inactive if Telegram says they blocked the bot.
"""
import random
from datetime import date, timedelta

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.database.repositories import UserRepository

logger = get_logger(__name__)

# Tone-varied templates so people don't get the exact same line every time.
_REMINDER_TEMPLATES_GENERIC = [
    "👋 <b>{name}</b>, давно не тренировались!\n\n"
    "Навыки переговоров — как мышцы: без регулярной нагрузки ослабевают. "
    "Один диалог сегодня — и вы снова в форме.",

    "⏰ <b>{name}</b>, помните про ДипломатAI?\n\n"
    "Прошло {days} дней с вашего последнего диалога. "
    "Лучшие переговорщики тренируются регулярно — давайте вернёмся к практике?",

    "🎯 <b>{name}</b>, у вас открыт незавершённый прогресс.\n\n"
    "За {days} дней без практики мозг забывает половину тактик. "
    "10 минут — и вы снова на уровне.",
]

_REMINDER_TEMPLATES_STREAK_BREAK = [
    "🔥 <b>{name}</b>, ваш стрик прервался — но ничего страшного!\n\n"
    "Один диалог сегодня — и начнём новую серию. "
    "В прошлый раз вы дошли до {prev_streak} дней подряд — побьём рекорд?",
]


def _pick_message(name: str, days_inactive: int, prev_streak: int) -> str:
    name_safe = name or "Друг"
    if prev_streak >= 3:
        template = random.choice(_REMINDER_TEMPLATES_STREAK_BREAK)
        return template.format(name=name_safe, prev_streak=prev_streak)
    template = random.choice(_REMINDER_TEMPLATES_GENERIC)
    return template.format(name=name_safe, days=days_inactive)


def _reminder_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Тренироваться", callback_data="menu:train")],
        [InlineKeyboardButton(text="🔕 Не сейчас", callback_data="menu:back")],
    ])


class ReminderService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def send_due_reminders(self, bot: Bot) -> dict:
        """Send reminders to all users who qualify. Returns counters for logging."""
        async with self._session_factory() as session:
            users = await UserRepository(session).find_users_to_remind(
                inactive_days=settings.reminder_inactive_days,
                cooldown_days=settings.reminder_cooldown_days,
            )

        sent = blocked = failed = 0
        today = date.today()

        for user in users:
            days_inactive = (today - user.last_activity_date).days if user.last_activity_date else 0
            text = _pick_message(user.full_name, days_inactive, user.streak or 0)
            try:
                await bot.send_message(
                    chat_id=user.id,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=_reminder_keyboard(),
                )
                sent += 1
                async with self._session_factory() as session:
                    async with session.begin():
                        await UserRepository(session).mark_reminder_sent(user.id)
            except TelegramForbiddenError:
                # User blocked the bot — stop bothering them.
                blocked += 1
                async with self._session_factory() as session:
                    async with session.begin():
                        await UserRepository(session).deactivate(user.id)
                logger.info("reminder_user_blocked_bot", user_id=user.id)
            except Exception as exc:
                failed += 1
                logger.warning(
                    "reminder_send_failed",
                    user_id=user.id,
                    error=str(exc),
                )

        if sent or blocked or failed:
            logger.info(
                "reminders_run_complete",
                eligible=len(users), sent=sent, blocked=blocked, failed=failed,
            )
        return {"eligible": len(users), "sent": sent, "blocked": blocked, "failed": failed}
