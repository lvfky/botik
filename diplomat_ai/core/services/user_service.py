from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.database.models import User, UserRole
from diplomat_ai.infrastructure.database.repositories import UserRepository

logger = get_logger(__name__)


class UserService:
    """Manages user lifecycle: creation, onboarding, profile updates."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_or_create(
        self,
        user_id: int,
        full_name: str,
        username: str | None = None,
    ) -> tuple[User, bool]:
        """Return (user, is_new). Commits the new user if created."""
        async with self._session_factory() as session:
            async with session.begin():
                repo = UserRepository(session)
                user, created = await repo.get_or_create(user_id, full_name, username)
                if created:
                    logger.info("new user registered", user_id=user_id, full_name=full_name)
                return user, created

    async def get_user(self, user_id: int) -> User | None:
        async with self._session_factory() as session:
            return await UserRepository(session).get_by_id(user_id)

    async def set_role(self, user_id: int, role: UserRole) -> None:
        async with self._session_factory() as session:
            async with session.begin():
                await UserRepository(session).update_role(user_id, role)
        logger.info("user role updated", user_id=user_id, role=role)

    async def set_full_name(self, user_id: int, full_name: str) -> None:
        async with self._session_factory() as session:
            async with session.begin():
                await UserRepository(session).update_full_name(user_id, full_name)

    async def process_referral(
        self, referrer_id: int, new_user_id: int, bonus_days: int | None = None
    ) -> bool:
        """Record referral and reward both parties with premium days.
        Returns False if referral is invalid (referrer not found, already referred, self-referral)."""
        if bonus_days is None:
            bonus_days = settings.referral_bonus_days
        if referrer_id == new_user_id:
            return False
        async with self._session_factory() as session:
            async with session.begin():
                repo = UserRepository(session)
                new_user = await repo.get_by_id(new_user_id)
                if new_user is None or new_user.referred_by is not None:
                    return False
                referrer = await repo.get_by_id(referrer_id)
                if referrer is None:
                    return False
                await repo.set_referred_by(new_user_id, referrer_id)
                await repo.increment_referral_count(referrer_id)
                await repo.extend_premium(referrer_id, bonus_days)
                await repo.extend_premium(new_user_id, bonus_days)
        logger.info(
            "referral_processed",
            referrer_id=referrer_id,
            new_user_id=new_user_id,
            bonus_days=bonus_days,
        )
        return True

    async def get_stats(self, user_id: int) -> dict:
        """Return a dict with profile statistics for display."""
        async with self._session_factory() as session:
            user = await UserRepository(session).get_by_id(user_id)
            if user is None:
                return {}
            return {
                "full_name": user.full_name,
                "role": user.role.value,
                "dialogs_count": user.dialogs_count,
                "average_score": user.average_score,
                "member_since": user.created_at,
                "streak": user.streak or 0,
            }
