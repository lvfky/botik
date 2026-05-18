import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update

from diplomat_ai.infrastructure.database.models import Dialog, DialogStatus
from diplomat_ai.infrastructure.database.repositories.base import BaseRepository


class DialogRepository(BaseRepository[Dialog]):
    """CRUD operations for the dialogs table."""

    async def get_by_id(self, dialog_id: uuid.UUID) -> Dialog | None:
        result = await self._session.execute(
            select(Dialog).where(Dialog.id == dialog_id)
        )
        return result.scalar_one_or_none()

    async def create(self, user_id: int, scenario_id: str) -> Dialog:
        dialog = Dialog(
            id=uuid.uuid4(),
            user_id=user_id,
            scenario_id=scenario_id,
            status=DialogStatus.in_progress,
        )
        self._session.add(dialog)
        await self._session.flush()
        return dialog

    async def get_active_dialog(self, user_id: int) -> Dialog | None:
        """Return the currently in-progress dialog for a user, if any."""
        result = await self._session.execute(
            select(Dialog)
            .where(Dialog.user_id == user_id, Dialog.status == DialogStatus.in_progress)
            .order_by(Dialog.started_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_user_dialogs(
        self, user_id: int, limit: int = 10
    ) -> list[Dialog]:
        result = await self._session.execute(
            select(Dialog)
            .where(Dialog.user_id == user_id)
            .order_by(Dialog.started_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def complete(
        self,
        dialog_id: uuid.UUID,
        score: float,
        feedback_json: dict,
    ) -> None:
        await self._session.execute(
            update(Dialog)
            .where(Dialog.id == dialog_id)
            .values(
                status=DialogStatus.completed,
                finished_at=datetime.now(timezone.utc),
                score=score,
                feedback_json=feedback_json,
            )
        )

    async def abandon(self, dialog_id: uuid.UUID) -> None:
        await self._session.execute(
            update(Dialog)
            .where(Dialog.id == dialog_id)
            .values(
                status=DialogStatus.abandoned,
                finished_at=datetime.now(timezone.utc),
            )
        )

    async def increment_messages_count(self, dialog_id: uuid.UUID) -> None:
        await self._session.execute(
            update(Dialog)
            .where(Dialog.id == dialog_id)
            .values(messages_count=Dialog.messages_count + 1)
        )

    async def add_token_usage(
        self, dialog_id: uuid.UUID, prompt_tokens: int, completion_tokens: int
    ) -> None:
        if not prompt_tokens and not completion_tokens:
            return
        await self._session.execute(
            update(Dialog)
            .where(Dialog.id == dialog_id)
            .values(
                prompt_tokens=Dialog.prompt_tokens + prompt_tokens,
                completion_tokens=Dialog.completion_tokens + completion_tokens,
            )
        )

    async def count_user_dialogs_since(
        self, user_id: int, since: datetime
    ) -> int:
        """Count how many dialogs a user has STARTED since `since`."""
        result = await self._session.execute(
            select(func.count(Dialog.id))
            .where(Dialog.user_id == user_id, Dialog.started_at >= since)
        )
        return int(result.scalar() or 0)

    async def get_user_best_score(
        self, user_id: int, scenario_id: str
    ) -> tuple[float, datetime] | None:
        """Return (best_score, started_at) for a user's best run of a scenario."""
        result = await self._session.execute(
            select(Dialog.score, Dialog.started_at)
            .where(
                Dialog.user_id == user_id,
                Dialog.scenario_id == scenario_id,
                Dialog.score.is_not(None),
            )
            .order_by(Dialog.score.desc(), Dialog.started_at.desc())
            .limit(1)
        )
        row = result.first()
        if row is None:
            return None
        return float(row[0]), row[1]

    async def cleanup_stale(self, max_age_hours: int) -> int:
        """Mark in_progress dialogs older than `max_age_hours` as abandoned. Returns count."""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        result = await self._session.execute(
            update(Dialog)
            .where(
                Dialog.status == DialogStatus.in_progress,
                Dialog.started_at < cutoff,
            )
            .values(
                status=DialogStatus.abandoned,
                finished_at=datetime.now(timezone.utc),
            )
        )
        return result.rowcount or 0
