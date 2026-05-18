import json
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from diplomat_ai.config import get_logger
from diplomat_ai.core.models.scenario import Scenario
from diplomat_ai.core.services.scenario_loader import format_feedback_user_prompt
from diplomat_ai.core.utils import strip_cjk_recursive
from diplomat_ai.infrastructure.database.models import MessageRole
from diplomat_ai.infrastructure.database.repositories import (
    DialogRepository,
    MessageRepository,
    UserRepository,
)
from diplomat_ai.infrastructure.llm.base import LLMMessage, LLMProvider

logger = get_logger(__name__)



def _repair_json(raw: str) -> dict | None:
    """Try to close truncated JSON by balancing brackets."""
    try:
        # Count unclosed braces/brackets and append them
        stack = []
        in_string = False
        escape_next = False
        for ch in raw:
            if escape_next:
                escape_next = False
                continue
            if ch == "\\" and in_string:
                escape_next = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch in "{[":
                stack.append("}" if ch == "{" else "]")
            elif ch in "}]" and stack:
                stack.pop()
        closing = "".join(reversed(stack))
        # Remove trailing comma before closing if present
        trimmed = raw.rstrip().rstrip(",")
        candidate = trimmed + closing
        return json.loads(candidate)
    except Exception:
        return None


_FALLBACK_FEEDBACK: dict = {
    "overall_score": 5.0,
    "overall_comment": "Не удалось получить автоматический разбор. Попробуйте ещё раз.",
    "strengths": ["—"],
    "improvements": ["—"],
    "recommendations": ["—"],
    "criteria_scores": [],
    "key_moment": "—",
}


class FeedbackService:
    """Generates structured LLM feedback and finalises completed dialogs."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        llm_provider: LLMProvider,
    ) -> None:
        self._session_factory = session_factory
        self._llm = llm_provider

    def _format_dialog_text(self, messages: list) -> str:
        """Convert DB messages into a human-readable transcript."""
        lines: list[str] = []
        for msg in messages:
            if msg.role == MessageRole.system:
                continue
            label = "Пользователь" if msg.role == MessageRole.user else "AI-собеседник"
            lines.append(f"{label}: {msg.content}")
        return "\n\n".join(lines)

    async def _call_llm_for_feedback(
        self, scenario: Scenario, dialog_text: str
    ) -> tuple[dict, int, int]:
        """Returns (feedback_dict, prompt_tokens, completion_tokens)."""
        from diplomat_ai.core.services.scenario_loader import get_feedback_prompt

        prompt_data = get_feedback_prompt()
        system_prompt = prompt_data["system"]
        user_prompt = format_feedback_user_prompt(scenario, dialog_text)

        messages = [
            LLMMessage(role="system", content=system_prompt),
            LLMMessage(role="user", content=user_prompt),
        ]

        try:
            response = await self._llm.complete(
                messages=messages,
                temperature=0.3,
                max_tokens=4096,
            )
            pt = response.prompt_tokens or 0
            ct = response.completion_tokens or 0
            raw = response.content.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()
            try:
                return strip_cjk_recursive(json.loads(raw)), pt, ct  # type: ignore[return-value]
            except json.JSONDecodeError as exc:
                logger.warning("feedback JSON parse failed, attempting repair", error=str(exc))
                repaired = _repair_json(raw)
                if repaired:
                    return strip_cjk_recursive(repaired), pt, ct  # type: ignore[return-value]
                logger.error("feedback JSON repair failed", raw_tail=raw[-200:])
                return _FALLBACK_FEEDBACK, pt, ct
        except Exception as exc:
            logger.error("feedback LLM call failed", error=str(exc))
            return _FALLBACK_FEEDBACK, 0, 0

    async def generate_and_save(
        self,
        dialog_id: uuid.UUID,
        scenario: Scenario,
    ) -> dict:
        """
        Generate feedback for a completed dialog, persist it, update user stats.
        Returns the feedback dict for immediate display.
        """
        async with self._session_factory() as session:
            messages = await MessageRepository(session).get_dialog_messages(dialog_id)
            dialog = await DialogRepository(session).get_by_id(dialog_id)

        if not messages or dialog is None:
            logger.warning("generate_and_save: dialog or messages not found", dialog_id=str(dialog_id))
            return _FALLBACK_FEEDBACK

        dialog_text = self._format_dialog_text(messages)
        feedback, pt, ct = await self._call_llm_for_feedback(scenario, dialog_text)

        score = float(feedback.get("overall_score", 5.0))

        async with self._session_factory() as session:
            async with session.begin():
                dialog_repo = DialogRepository(session)
                await dialog_repo.complete(
                    dialog_id=dialog_id,
                    score=score,
                    feedback_json=feedback,
                )
                await dialog_repo.add_token_usage(
                    dialog_id, prompt_tokens=pt, completion_tokens=ct
                )
                user_repo = UserRepository(session)
                await user_repo.update_average_score(dialog.user_id, score)
                streak = await user_repo.update_streak(dialog.user_id)
        feedback["_streak"] = streak

        logger.info(
            "feedback saved",
            dialog_id=str(dialog_id),
            score=score,
            scenario_id=scenario.id,
        )
        return feedback

    async def get_saved_feedback(self, dialog_id: uuid.UUID) -> dict | None:
        """Return already-saved feedback_json without re-generating."""
        async with self._session_factory() as session:
            dialog = await DialogRepository(session).get_by_id(dialog_id)
        return dialog.feedback_json if dialog else None
