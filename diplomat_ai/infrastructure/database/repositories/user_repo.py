from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, update

from diplomat_ai.infrastructure.database.models import User, UserRole
from diplomat_ai.infrastructure.database.repositories.base import BaseRepository


def calculate_new_streak(
    current_streak: int,
    last_activity: date | None,
    today: date,
) -> int | None:
    """Pure streak math. Returns new streak value, or None if no update needed
    (today already counted)."""
    if last_activity == today:
        return None
    if last_activity == today - timedelta(days=1):
        return (current_streak or 0) + 1
    return 1


class UserRepository(BaseRepository[User]):
    """CRUD operations for the users table."""

    async def get_by_id(self, user_id: int) -> User | None:
        result = await self._session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        full_name: str,
        username: str | None = None,
        role: UserRole = UserRole.other,
    ) -> User:
        user = User(
            id=user_id,
            full_name=full_name,
            username=username,
            role=role,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def get_or_create(
        self,
        user_id: int,
        full_name: str,
        username: str | None = None,
    ) -> tuple[User, bool]:
        """Return (user, created). created=True if a new row was inserted."""
        user = await self.get_by_id(user_id)
        if user is not None:
            return user, False
        user = await self.create(user_id, full_name, username)
        return user, True

    async def update_role(self, user_id: int, role: UserRole) -> None:
        await self._session.execute(
            update(User).where(User.id == user_id).values(role=role)
        )

    async def update_full_name(self, user_id: int, full_name: str) -> None:
        await self._session.execute(
            update(User).where(User.id == user_id).values(full_name=full_name)
        )

    async def increment_dialogs_count(self, user_id: int) -> None:
        await self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(dialogs_count=User.dialogs_count + 1)
        )

    async def update_streak(self, user_id: int) -> int:
        """Update streak based on today's date. Returns new streak value."""
        today = date.today()
        user = await self.get_by_id(user_id)
        if user is None:
            return 0
        new_streak = calculate_new_streak(user.streak or 0, user.last_activity_date, today)
        if new_streak is None:
            return user.streak  # already counted today
        await self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(streak=new_streak, last_activity_date=today)
        )
        return new_streak

    async def extend_premium(self, user_id: int, days: int) -> datetime:
        """Extend a user's premium_until by `days`. Stacks if already premium.
        Returns the new expiry timestamp."""
        user = await self.get_by_id(user_id)
        if user is None:
            raise ValueError(f"user {user_id} not found")
        now = datetime.now(timezone.utc)
        base = user.premium_until if user.premium_until and user.premium_until > now else now
        new_until = base + timedelta(days=days)
        await self._session.execute(
            update(User).where(User.id == user_id).values(premium_until=new_until)
        )
        return new_until

    async def find_users_to_remind(
        self,
        inactive_days: int,
        cooldown_days: int,
        limit: int = 100,
    ) -> list[User]:
        """Eligible-for-reminder users: last activity older than `inactive_days`,
        and last reminder either never or older than `cooldown_days`.
        Excludes users we've marked inactive (e.g. blocked us)."""
        today = date.today()
        inactive_cutoff = today - timedelta(days=inactive_days)
        now = datetime.now(timezone.utc)
        cooldown_cutoff = now - timedelta(days=cooldown_days)

        result = await self._session.execute(
            select(User)
            .where(
                User.is_active == True,  # noqa: E712 — sqlalchemy column comparison
                User.last_activity_date.is_not(None),
                User.last_activity_date <= inactive_cutoff,
                (User.last_reminder_sent_at.is_(None))
                | (User.last_reminder_sent_at < cooldown_cutoff),
            )
            .limit(limit)
        )
        return list(result.scalars().all())

    async def mark_reminder_sent(self, user_id: int) -> None:
        await self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(last_reminder_sent_at=datetime.now(timezone.utc))
        )

    async def deactivate(self, user_id: int) -> None:
        """Mark user as inactive (typically when they blocked the bot)."""
        await self._session.execute(
            update(User).where(User.id == user_id).values(is_active=False)
        )

    async def set_referred_by(self, user_id: int, referrer_id: int) -> None:
        await self._session.execute(
            update(User).where(User.id == user_id).values(referred_by=referrer_id)
        )

    async def increment_referral_count(self, referrer_id: int) -> None:
        await self._session.execute(
            update(User)
            .where(User.id == referrer_id)
            .values(referral_count=User.referral_count + 1)
        )

    async def update_average_score(self, user_id: int, new_score: float) -> None:
        """Recalculate average_score using current dialogs_count."""
        user = await self.get_by_id(user_id)
        if user is None:
            return
        count = user.dialogs_count or 1
        prev_avg = user.average_score or 0.0
        updated_avg = ((prev_avg * (count - 1)) + new_score) / count
        await self._session.execute(
            update(User)
            .where(User.id == user_id)
            .values(average_score=round(updated_avg, 2))
        )
