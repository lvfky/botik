"""Aggregate / analytics queries for the admin panel.

All read-only. Heavy queries live here so they don't pollute the per-entity
repositories with admin-specific concerns.
"""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, desc, func, select, and_

from diplomat_ai.infrastructure.database.models import Dialog, DialogStatus, User
from diplomat_ai.infrastructure.database.repositories.base import BaseRepository


class AdminRepository(BaseRepository):
    """Aggregate queries for admin overview / per-user / per-scenario views."""

    # ---------- Users ----------

    async def count_users(self) -> int:
        result = await self._session.execute(select(func.count(User.id)))
        return int(result.scalar() or 0)

    async def count_users_created_after(self, since: datetime) -> int:
        result = await self._session.execute(
            select(func.count(User.id)).where(User.created_at >= since)
        )
        return int(result.scalar() or 0)

    async def count_active_users_since(self, since: date) -> int:
        """Users with last_activity_date >= since (set on dialog completion)."""
        result = await self._session.execute(
            select(func.count(User.id)).where(User.last_activity_date >= since)
        )
        return int(result.scalar() or 0)

    async def count_users_by_role(self) -> dict[str, int]:
        result = await self._session.execute(
            select(User.role, func.count(User.id)).group_by(User.role)
        )
        return {role.value: int(count) for role, count in result.all()}

    async def get_users_paginated(
        self, offset: int, limit: int
    ) -> list[User]:
        """Sort by last_activity_date desc (NULLs last), then by created_at desc."""
        result = await self._session.execute(
            select(User)
            .order_by(
                desc(User.last_activity_date.is_(None)),
                desc(User.last_activity_date),
                desc(User.created_at),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_top_streak_users(self, limit: int = 5) -> list[User]:
        result = await self._session.execute(
            select(User)
            .where(User.streak > 0)
            .order_by(User.streak.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    # ---------- Dialogs ----------

    async def count_dialogs_by_status(self) -> dict[str, int]:
        result = await self._session.execute(
            select(Dialog.status, func.count(Dialog.id)).group_by(Dialog.status)
        )
        out = {s.value: 0 for s in DialogStatus}
        for status, count in result.all():
            out[status.value] = int(count)
        return out

    async def count_dialogs_after(self, since: datetime) -> dict[str, int]:
        result = await self._session.execute(
            select(Dialog.status, func.count(Dialog.id))
            .where(Dialog.started_at >= since)
            .group_by(Dialog.status)
        )
        out = {s.value: 0 for s in DialogStatus}
        for status, count in result.all():
            out[status.value] = int(count)
        return out

    async def avg_score_overall(self) -> float | None:
        result = await self._session.execute(
            select(func.avg(Dialog.score)).where(Dialog.score.is_not(None))
        )
        val = result.scalar()
        return float(val) if val is not None else None

    async def avg_score_after(self, since: datetime) -> float | None:
        result = await self._session.execute(
            select(func.avg(Dialog.score)).where(
                Dialog.score.is_not(None), Dialog.started_at >= since
            )
        )
        val = result.scalar()
        return float(val) if val is not None else None

    # ---------- Token usage ----------

    async def token_totals(self, since: datetime | None = None) -> dict[str, int]:
        """Sum prompt/completion tokens, optionally filtered by dialog start date."""
        stmt = select(
            func.coalesce(func.sum(Dialog.prompt_tokens), 0),
            func.coalesce(func.sum(Dialog.completion_tokens), 0),
        )
        if since is not None:
            stmt = stmt.where(Dialog.started_at >= since)
        row = (await self._session.execute(stmt)).one()
        return {
            "prompt_tokens": int(row[0] or 0),
            "completion_tokens": int(row[1] or 0),
            "total": int((row[0] or 0) + (row[1] or 0)),
        }

    # ---------- Funnel & retention ----------

    async def count_premium_users(self) -> int:
        """Users with an active premium subscription right now."""
        now = datetime.now(timezone.utc)
        result = await self._session.execute(
            select(func.count(User.id)).where(
                and_(User.premium_until.is_not(None), User.premium_until > now)
            )
        )
        return int(result.scalar() or 0)

    async def funnel_counts(self) -> dict[str, int]:
        """Counts at each step of the activation funnel.

        registered → activated (>=1 dialog) → completed_first (>=1 completed)
        → returned (came back on day 2+) → habitual (>=3 completed) → paid (active premium).
        """
        # Total users
        total = await self.count_users()

        # Users with at least 1 dialog
        activated_row = (await self._session.execute(
            select(func.count(func.distinct(Dialog.user_id)))
        )).scalar() or 0

        # Users with at least 1 completed dialog
        completed_first_row = (await self._session.execute(
            select(func.count(func.distinct(Dialog.user_id)))
            .where(Dialog.status == DialogStatus.completed)
        )).scalar() or 0

        # Habitual: users with >= 3 completed dialogs
        habitual_subq = (
            select(Dialog.user_id)
            .where(Dialog.status == DialogStatus.completed)
            .group_by(Dialog.user_id)
            .having(func.count(Dialog.id) >= 3)
        ).subquery()
        habitual_row = (await self._session.execute(
            select(func.count()).select_from(habitual_subq)
        )).scalar() or 0

        # Returned: users whose last dialog start is at least 24h after first dialog start
        returned_subq = (
            select(Dialog.user_id)
            .group_by(Dialog.user_id)
            .having(
                func.max(Dialog.started_at) - func.min(Dialog.started_at)
                > timedelta(days=1)
            )
        ).subquery()
        returned_row = (await self._session.execute(
            select(func.count()).select_from(returned_subq)
        )).scalar() or 0

        # Paid: users with active premium right now
        paid_row = await self.count_premium_users()

        return {
            "registered": int(total),
            "activated": int(activated_row),
            "completed_first": int(completed_first_row),
            "returned": int(returned_row),
            "habitual": int(habitual_row),
            "paid": int(paid_row),
        }

    async def cohort_retention(self) -> dict[str, dict[str, int]]:
        """For users created in last 30 days, count D1 / D7 / D30 retention.

        D-N retention = users whose first dialog was created N+ days after registration.
        Simplified: counts users who have ANY dialog activity in the corresponding window.
        """
        now = datetime.now(timezone.utc)
        cohort_30d = now - timedelta(days=30)

        # Cohort: users registered in last 30 days
        cohort_users = (await self._session.execute(
            select(User.id, User.created_at).where(User.created_at >= cohort_30d)
        )).all()

        if not cohort_users:
            return {
                "cohort_size": 0,
                "d1": {"count": 0, "pct": 0},
                "d7": {"count": 0, "pct": 0},
                "d30": {"count": 0, "pct": 0},
            }

        # For each user, find latest dialog timestamp
        user_ids = [u[0] for u in cohort_users]
        latest_dialogs = (await self._session.execute(
            select(Dialog.user_id, func.max(Dialog.started_at))
            .where(Dialog.user_id.in_(user_ids))
            .group_by(Dialog.user_id)
        )).all()
        latest_by_user = {uid: ts for uid, ts in latest_dialogs}

        d1 = d7 = d30 = 0
        for uid, created in cohort_users:
            last = latest_by_user.get(uid)
            if last is None:
                continue
            delta_days = (last - created).days
            if delta_days >= 1:
                d1 += 1
            if delta_days >= 7:
                d7 += 1
            if delta_days >= 30:
                d30 += 1

        size = len(cohort_users)
        return {
            "cohort_size": size,
            "d1": {"count": d1, "pct": round(d1 * 100 / size, 1)},
            "d7": {"count": d7, "pct": round(d7 * 100 / size, 1)},
            "d30": {"count": d30, "pct": round(d30 * 100 / size, 1)},
        }

    async def user_token_totals(self, user_id: int) -> dict[str, int]:
        row = (await self._session.execute(
            select(
                func.coalesce(func.sum(Dialog.prompt_tokens), 0),
                func.coalesce(func.sum(Dialog.completion_tokens), 0),
            ).where(Dialog.user_id == user_id)
        )).one()
        return {
            "prompt_tokens": int(row[0] or 0),
            "completion_tokens": int(row[1] or 0),
            "total": int((row[0] or 0) + (row[1] or 0)),
        }

    # ---------- Per-scenario ----------

    async def get_scenario_breakdown(self) -> list[dict]:
        """Per scenario_id: total runs, completed runs, average score."""
        completed_one = case(
            (Dialog.status == DialogStatus.completed, 1), else_=0
        )
        rows = await self._session.execute(
            select(
                Dialog.scenario_id,
                func.count(Dialog.id).label("total"),
                func.sum(completed_one).label("completed"),
                func.avg(Dialog.score).label("avg"),
            ).group_by(Dialog.scenario_id)
        )
        out: list[dict] = []
        for scenario_id, total, completed, avg in rows.all():
            out.append({
                "scenario_id": scenario_id,
                "total": int(total or 0),
                "completed": int(completed or 0),
                "avg_score": float(avg) if avg is not None else None,
            })
        return out

    # ---------- Per-user details ----------

    async def get_user_scenario_breakdown(self, user_id: int) -> list[dict]:
        rows = await self._session.execute(
            select(
                Dialog.scenario_id,
                func.count(Dialog.id).label("total"),
                func.avg(Dialog.score),
            )
            .where(Dialog.user_id == user_id)
            .group_by(Dialog.scenario_id)
        )
        out: list[dict] = []
        for scenario_id, total, avg in rows.all():
            out.append({
                "scenario_id": scenario_id,
                "total": int(total or 0),
                "avg_score": float(avg) if avg is not None else None,
            })
        return out

    async def get_user_dialog_status_counts(self, user_id: int) -> dict[str, int]:
        result = await self._session.execute(
            select(Dialog.status, func.count(Dialog.id))
            .where(Dialog.user_id == user_id)
            .group_by(Dialog.status)
        )
        out = {s.value: 0 for s in DialogStatus}
        for status, count in result.all():
            out[status.value] = int(count)
        return out

    async def get_user_recent_dialogs(self, user_id: int, limit: int = 5) -> list[Dialog]:
        result = await self._session.execute(
            select(Dialog)
            .where(Dialog.user_id == user_id)
            .order_by(Dialog.started_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    # ---------- Recent activity (for "today" view) ----------

    async def get_recent_users(self, since: datetime, limit: int = 10) -> list[User]:
        result = await self._session.execute(
            select(User)
            .where(User.created_at >= since)
            .order_by(User.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
