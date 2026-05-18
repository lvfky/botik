import asyncio
import uuid
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger
from diplomat_ai.core.models.scenario import Scenario
from diplomat_ai.core.services.difficulty import build_difficulty_modifier
from diplomat_ai.core.utils import strip_cjk
from diplomat_ai.infrastructure.database.models import Dialog, Message, MessageRole
from diplomat_ai.infrastructure.database.repositories import (
    DialogRepository,
    MessageRepository,
    UserRepository,
)
from diplomat_ai.infrastructure.llm.base import LLMMessage, LLMProvider

logger = get_logger(__name__)

# Always appended to scenario system prompts. Telegram renders HTML, not Markdown,
# so asking the model to skip Markdown avoids the user seeing literal **stars**
# or `backticks`.
_FORMAT_TAIL = (
    "\n\n[ФОРМАТ ОТВЕТА]\n"
    "Отвечай чистым текстом без Markdown. Не используй **жирный**, *курсив*, `код`, "
    "заголовки `#`, списки `-` и `*`. Только обычный текст с обычными знаками препинания."
)


class DialogService:
    """Manages dialog lifecycle and LLM interaction during a session."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        llm_provider: LLMProvider,
    ) -> None:
        self._session_factory = session_factory
        self._llm = llm_provider
        # Per-dialog locks to serialise concurrent generations for the same dialog.
        self._dialog_locks: dict[uuid.UUID, asyncio.Lock] = {}
        self._locks_master = asyncio.Lock()

    async def _acquire_dialog_lock(self, dialog_id: uuid.UUID) -> asyncio.Lock:
        async with self._locks_master:
            lock = self._dialog_locks.get(dialog_id)
            if lock is None:
                lock = asyncio.Lock()
                self._dialog_locks[dialog_id] = lock
            return lock

    async def _release_dialog_lock(self, dialog_id: uuid.UUID) -> None:
        """Drop the lock once the dialog is no longer active to avoid leaking entries."""
        async with self._locks_master:
            self._dialog_locks.pop(dialog_id, None)

    async def start_dialog(self, user_id: int, scenario: Scenario) -> Dialog:
        """Create a new dialog record and persist the system prompt as turn 0.

        Adapts difficulty based on user's history (dialogs_count + average_score).
        """
        async with self._session_factory() as session:
            async with session.begin():
                dialog_repo = DialogRepository(session)
                msg_repo = MessageRepository(session)
                user_repo = UserRepository(session)

                user = await user_repo.get_by_id(user_id)
                modifier = build_difficulty_modifier(
                    dialogs_count=user.dialogs_count if user else 0,
                    average_score=user.average_score if user else None,
                )
                final_prompt = scenario.system_prompt + modifier + _FORMAT_TAIL

                dialog = await dialog_repo.create(user_id, scenario.id)
                await msg_repo.create(
                    dialog_id=dialog.id,
                    role=MessageRole.system,
                    content=final_prompt,
                    turn_number=0,
                )
                await user_repo.increment_dialogs_count(user_id)
                logger.info(
                    "dialog started",
                    dialog_id=str(dialog.id),
                    scenario_id=scenario.id,
                    user_id=user_id,
                    has_difficulty_modifier=bool(modifier),
                )
                return dialog

    async def get_active_dialog(self, user_id: int) -> Dialog | None:
        async with self._session_factory() as session:
            return await DialogRepository(session).get_active_dialog(user_id)

    async def get_dialog(self, dialog_id: uuid.UUID) -> Dialog | None:
        async with self._session_factory() as session:
            return await DialogRepository(session).get_by_id(dialog_id)

    async def get_user_best_score(
        self, user_id: int, scenario_id: str
    ):
        async with self._session_factory() as session:
            return await DialogRepository(session).get_user_best_score(user_id, scenario_id)

    async def get_user_history(self, user_id: int, limit: int = 10) -> list[Dialog]:
        async with self._session_factory() as session:
            return await DialogRepository(session).get_user_dialogs(user_id, limit)

    async def get_messages(self, dialog_id: uuid.UUID) -> list[Message]:
        async with self._session_factory() as session:
            return await MessageRepository(session).get_dialog_messages(dialog_id)

    async def abandon_dialog(self, dialog_id: uuid.UUID) -> None:
        async with self._session_factory() as session:
            async with session.begin():
                await DialogRepository(session).abandon(dialog_id)
        await self._release_dialog_lock(dialog_id)
        logger.info("dialog abandoned", dialog_id=str(dialog_id))

    async def cleanup_stale_dialogs(self, max_age_hours: int) -> int:
        """Bulk-abandon dialogs with no completion older than max_age_hours."""
        async with self._session_factory() as session:
            async with session.begin():
                count = await DialogRepository(session).cleanup_stale(max_age_hours)
        if count:
            logger.info("stale dialogs cleaned up", count=count, max_age_hours=max_age_hours)
        # Periodically prune locks for dialogs no longer in progress.
        await self._prune_inactive_locks()
        return count

    async def _prune_inactive_locks(self) -> None:
        """Drop lock entries for dialogs no longer in_progress (cheap maintenance)."""
        async with self._locks_master:
            ids = list(self._dialog_locks.keys())
        if not ids:
            return
        async with self._session_factory() as session:
            repo = DialogRepository(session)
            still_active: set[uuid.UUID] = set()
            for did in ids:
                d = await repo.get_by_id(did)
                if d is not None and d.status.value == "in_progress":
                    still_active.add(did)
        async with self._locks_master:
            for did in ids:
                if did not in still_active:
                    self._dialog_locks.pop(did, None)

    async def stream_ai_response(
        self,
        dialog_id: uuid.UUID,
        user_text: str,
    ) -> AsyncGenerator[str, None]:
        """
        Save user message, build LLM context, stream AI reply, save full reply.
        Yields text chunks for real-time Telegram editing.
        Serialised per-dialog so concurrent user messages don't corrupt turn order.
        """
        lock = await self._acquire_dialog_lock(dialog_id)
        async with lock:
            async with self._session_factory() as session:
                async with session.begin():
                    msg_repo = MessageRepository(session)
                    dialog_repo = DialogRepository(session)

                    last_turn = await msg_repo.get_last_turn_number(dialog_id)
                    next_turn = last_turn + 1

                    await msg_repo.create(
                        dialog_id=dialog_id,
                        role=MessageRole.user,
                        content=user_text,
                        turn_number=next_turn,
                    )
                    await dialog_repo.increment_messages_count(dialog_id)

                    all_messages = await msg_repo.get_dialog_messages(dialog_id)

            llm_messages = [
                LLMMessage(role=m.role.value, content=m.content) for m in all_messages
            ]

            full_response_parts: list[str] = []
            usage: dict = {}

            async for chunk in self._llm.stream(llm_messages, usage_out=usage):
                chunk = strip_cjk(chunk)
                if not chunk:
                    continue
                full_response_parts.append(chunk)
                yield chunk

            full_response = "".join(full_response_parts)

            async with self._session_factory() as session:
                async with session.begin():
                    msg_repo = MessageRepository(session)
                    dialog_repo = DialogRepository(session)

                    last_turn = await msg_repo.get_last_turn_number(dialog_id)
                    await msg_repo.create(
                        dialog_id=dialog_id,
                        role=MessageRole.assistant,
                        content=full_response,
                        turn_number=last_turn + 1,
                    )
                    await dialog_repo.increment_messages_count(dialog_id)
                    await dialog_repo.add_token_usage(
                        dialog_id,
                        prompt_tokens=usage.get("prompt_tokens", 0),
                        completion_tokens=usage.get("completion_tokens", 0),
                    )

            logger.info(
                "ai response saved",
                dialog_id=str(dialog_id),
                response_length=len(full_response),
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
            )

    async def stream_ai_opening(
        self,
        dialog_id: uuid.UUID,
    ) -> AsyncGenerator[str, None]:
        """
        Generate AI's first line without a user message.
        Used when ai_starts_first=True: sends a hidden trigger not saved to DB.
        """
        lock = await self._acquire_dialog_lock(dialog_id)
        async with lock:
            async with self._session_factory() as session:
                all_messages = await MessageRepository(session).get_dialog_messages(dialog_id)

            llm_messages = [
                LLMMessage(role=m.role.value, content=m.content) for m in all_messages
            ]
            # Hidden trigger — not saved to DB, just kicks off the AI's opening line
            llm_messages.append(LLMMessage(
                role="user",
                content="(Начни диалог. Произнеси свою первую реплику согласно своей роли и сценарию.)",
            ))

            full_response_parts: list[str] = []
            usage: dict = {}

            async for chunk in self._llm.stream(llm_messages, usage_out=usage):
                chunk = strip_cjk(chunk)
                if not chunk:
                    continue
                full_response_parts.append(chunk)
                yield chunk

            full_response = "".join(full_response_parts)

            async with self._session_factory() as session:
                async with session.begin():
                    msg_repo = MessageRepository(session)
                    dialog_repo = DialogRepository(session)
                    last_turn = await msg_repo.get_last_turn_number(dialog_id)
                    await msg_repo.create(
                        dialog_id=dialog_id,
                        role=MessageRole.assistant,
                        content=full_response,
                        turn_number=last_turn + 1,
                    )
                    await dialog_repo.increment_messages_count(dialog_id)
                    await dialog_repo.add_token_usage(
                        dialog_id,
                        prompt_tokens=usage.get("prompt_tokens", 0),
                        completion_tokens=usage.get("completion_tokens", 0),
                    )

            logger.info(
                "ai opening saved",
                dialog_id=str(dialog_id),
                response_length=len(full_response),
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
            )

    async def count_user_turns(self, dialog_id: uuid.UUID) -> int:
        """Return number of user turns (excludes system message)."""
        messages = await self.get_messages(dialog_id)
        return sum(1 for m in messages if m.role == MessageRole.user)

    def build_llm_context(self, messages: list[Message]) -> list[LLMMessage]:
        """Convert DB messages to LLM format."""
        return [LLMMessage(role=m.role.value, content=m.content) for m in messages]
