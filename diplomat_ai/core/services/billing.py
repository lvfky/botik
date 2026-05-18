"""Premium / free tier logic.

Pure-ish helpers that don't talk to Telegram — everything DB-side lives here so
handlers stay thin and testable.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.database.repositories import (
    DialogRepository,
    UserRepository,
)

logger = get_logger(__name__)


def is_premium_active(premium_until: datetime | None) -> bool:
    if premium_until is None:
        return False
    return premium_until > datetime.now(timezone.utc)


class BillingService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def can_start_dialog(self, user_id: int) -> tuple[bool, dict]:
        """Returns (allowed, info). info has used/limit/premium_until for messaging."""
        async with self._session_factory() as session:
            user = await UserRepository(session).get_by_id(user_id)
            if user is None:
                return False, {"reason": "user_not_found"}

            premium = is_premium_active(user.premium_until)
            if premium:
                return True, {"premium": True, "premium_until": user.premium_until}

            now = datetime.now(timezone.utc)
            day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
            used_today = await DialogRepository(session).count_user_dialogs_since(
                user_id, day_start
            )

        limit = settings.free_tier_daily_dialogs
        return used_today < limit, {
            "premium": False,
            "used_today": used_today,
            "limit": limit,
        }

    async def grant_premium(self, user_id: int, days: int) -> datetime:
        """Mark a user as premium for `days` (stacking with existing)."""
        async with self._session_factory() as session:
            async with session.begin():
                new_until = await UserRepository(session).extend_premium(user_id, days)
        logger.info("premium_granted", user_id=user_id, days=days, until=str(new_until))
        return new_until

    async def get_status(self, user_id: int) -> dict:
        """Snapshot for UI: premium flag, remaining free dialogs today, expiry."""
        async with self._session_factory() as session:
            user = await UserRepository(session).get_by_id(user_id)
            if user is None:
                return {"premium": False, "remaining": 0, "limit": settings.free_tier_daily_dialogs}
            now = datetime.now(timezone.utc)
            day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
            used = await DialogRepository(session).count_user_dialogs_since(user_id, day_start)

        if is_premium_active(user.premium_until):
            return {
                "premium": True,
                "premium_until": user.premium_until,
                "used_today": used,
            }
        return {
            "premium": False,
            "premium_until": user.premium_until,
            "used_today": used,
            "limit": settings.free_tier_daily_dialogs,
            "remaining": max(0, settings.free_tier_daily_dialogs - used),
        }
