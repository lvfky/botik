"""Aggregates raw admin queries into ready-to-render view dicts."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger
from diplomat_ai.infrastructure.database.models import MessageRole
from diplomat_ai.infrastructure.database.repositories import (
    DialogRepository,
    MessageRepository,
)
from diplomat_ai.infrastructure.database.repositories.admin_repo import AdminRepository
from diplomat_ai.infrastructure.database.repositories.user_repo import UserRepository

logger = get_logger(__name__)

USERS_PER_PAGE = 10


class AdminService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def overview(self) -> dict:
        """Top-level dashboard: counts of users, dialogs, completion %, top streak."""
        now = datetime.now(timezone.utc)
        today = now.date()
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)
        today_dt = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

        async with self._session_factory() as session:
            repo = AdminRepository(session)

            total_users = await repo.count_users()
            new_today = await repo.count_users_created_after(today_dt)
            active_7d = await repo.count_active_users_since(week_ago)
            active_30d = await repo.count_active_users_since(month_ago)

            dialog_counts = await repo.count_dialogs_by_status()
            today_counts = await repo.count_dialogs_after(today_dt)
            avg_overall = await repo.avg_score_overall()

            top_streaks = await repo.get_top_streak_users(limit=3)
            roles = await repo.count_users_by_role()
            tokens_total = await repo.token_totals()
            tokens_today = await repo.token_totals(since=today_dt)

        total_dialogs = sum(dialog_counts.values())
        completed = dialog_counts.get("completed", 0)
        completion_rate = (completed / total_dialogs * 100) if total_dialogs else 0.0

        return {
            "total_users": total_users,
            "new_today": new_today,
            "active_7d": active_7d,
            "active_30d": active_30d,
            "dialog_counts": dialog_counts,
            "total_dialogs": total_dialogs,
            "completion_rate": completion_rate,
            "today_counts": today_counts,
            "today_total": sum(today_counts.values()),
            "avg_score_overall": avg_overall,
            "top_streaks": [
                {"id": u.id, "name": u.full_name, "streak": u.streak} for u in top_streaks
            ],
            "roles": roles,
            "tokens_total": tokens_total,
            "tokens_today": tokens_today,
        }

    async def users_page(self, page: int) -> dict:
        offset = page * USERS_PER_PAGE
        async with self._session_factory() as session:
            repo = AdminRepository(session)
            total = await repo.count_users()
            users = await repo.get_users_paginated(offset=offset, limit=USERS_PER_PAGE)
        total_pages = max(1, (total + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
        return {
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "users": [
                {
                    "id": u.id,
                    "name": u.full_name,
                    "username": u.username,
                    "role": u.role.value,
                    "dialogs_count": u.dialogs_count,
                    "average_score": u.average_score,
                    "streak": u.streak,
                    "last_activity": u.last_activity_date,
                    "created_at": u.created_at,
                }
                for u in users
            ],
        }

    async def user_detail(self, user_id: int) -> dict | None:
        async with self._session_factory() as session:
            user_repo = UserRepository(session)
            admin_repo = AdminRepository(session)

            user = await user_repo.get_by_id(user_id)
            if user is None:
                return None

            scenario_breakdown = await admin_repo.get_user_scenario_breakdown(user_id)
            status_counts = await admin_repo.get_user_dialog_status_counts(user_id)
            recent = await admin_repo.get_user_recent_dialogs(user_id, limit=5)
            tokens = await admin_repo.user_token_totals(user_id)

        return {
            "id": user.id,
            "name": user.full_name,
            "username": user.username,
            "role": user.role.value,
            "created_at": user.created_at,
            "last_activity": user.last_activity_date,
            "dialogs_count": user.dialogs_count,
            "average_score": user.average_score,
            "streak": user.streak,
            "premium_until": user.premium_until,
            "referred_by": user.referred_by,
            "referral_count": user.referral_count,
            "status_counts": status_counts,
            "scenario_breakdown": scenario_breakdown,
            "recent_dialogs": [
                {
                    "id": d.id,
                    "scenario_id": d.scenario_id,
                    "started_at": d.started_at,
                    "status": d.status.value,
                    "score": d.score,
                    "messages_count": d.messages_count,
                }
                for d in recent
            ],
            "tokens": tokens,
        }

    async def funnel(self) -> dict:
        """Funnel + retention metrics for the admin dashboard."""
        async with self._session_factory() as session:
            repo = AdminRepository(session)
            counts = await repo.funnel_counts()
            cohort = await repo.cohort_retention()
        return {"funnel": counts, "cohort": cohort}

    async def scenarios(self) -> list[dict]:
        async with self._session_factory() as session:
            return await AdminRepository(session).get_scenario_breakdown()

    async def dialog_transcript(self, dialog_id: uuid.UUID) -> dict | None:
        """Full transcript of one dialog: messages + meta + feedback if completed."""
        async with self._session_factory() as session:
            dialog = await DialogRepository(session).get_by_id(dialog_id)
            if dialog is None:
                return None
            messages = await MessageRepository(session).get_dialog_messages(dialog_id)
            user = await UserRepository(session).get_by_id(dialog.user_id)

        non_system = [m for m in messages if m.role != MessageRole.system]

        return {
            "id": dialog.id,
            "user_id": dialog.user_id,
            "user_name": user.full_name if user else f"id={dialog.user_id}",
            "scenario_id": dialog.scenario_id,
            "started_at": dialog.started_at,
            "finished_at": dialog.finished_at,
            "status": dialog.status.value,
            "score": dialog.score,
            "messages_count": dialog.messages_count,
            "prompt_tokens": dialog.prompt_tokens,
            "completion_tokens": dialog.completion_tokens,
            "feedback_json": dialog.feedback_json,
            "messages": [
                {
                    "role": m.role.value,
                    "content": m.content,
                    "turn_number": m.turn_number,
                    "created_at": m.created_at,
                }
                for m in non_system
            ],
        }

    async def daily_digest(self) -> dict:
        """Aggregate data for the nightly admin digest message."""
        now = datetime.now(timezone.utc)
        today_dt = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
        week_ago = today_dt - timedelta(days=7)

        async with self._session_factory() as session:
            repo = AdminRepository(session)
            total_users = await repo.count_users()
            new_today = await repo.count_users_created_after(today_dt)
            active_7d = await repo.count_active_users_since(week_ago.date())
            today_counts = await repo.count_dialogs_after(today_dt)
            avg_today = await repo.avg_score_after(today_dt)
            tokens_today = await repo.token_totals(since=today_dt)
            funnel = await repo.funnel_counts()
            premium_users = await repo.count_premium_users()

        return {
            "total_users": total_users,
            "new_today": new_today,
            "active_7d": active_7d,
            "today_dialogs_total": sum(today_counts.values()),
            "today_completed": today_counts.get("completed", 0),
            "avg_score_today": avg_today,
            "tokens_today": tokens_today,
            "funnel": funnel,
            "premium_users": premium_users,
        }

    async def today(self) -> dict:
        now = datetime.now(timezone.utc)
        today_dt = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
        async with self._session_factory() as session:
            repo = AdminRepository(session)
            today_counts = await repo.count_dialogs_after(today_dt)
            avg_today = await repo.avg_score_after(today_dt)
            new_users = await repo.get_recent_users(today_dt, limit=20)
            tokens_today = await repo.token_totals(since=today_dt)
        return {
            "today_counts": today_counts,
            "today_total": sum(today_counts.values()),
            "avg_score_today": avg_today,
            "new_users": [
                {"id": u.id, "name": u.full_name, "created_at": u.created_at}
                for u in new_users
            ],
            "tokens_today": tokens_today,
        }
