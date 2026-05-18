from aiogram import Bot, Router
from aiogram.enums import ParseMode
from aiogram.types import CallbackQuery

from diplomat_ai.bot.keyboards.dialog import feedback_keyboard
from diplomat_ai.bot.keyboards.main_menu import main_menu_keyboard
from diplomat_ai.config import get_logger
from diplomat_ai.core.services.dialog_service import DialogService

router = Router(name="feedback")
logger = get_logger(__name__)


def _score_emoji(score: float) -> str:
    if score >= 8:
        return "🏆"
    if score >= 6:
        return "👍"
    if score >= 4:
        return "📈"
    return "💪"


def _format_feedback(feedback: dict, scenario_id: str) -> str:
    score = feedback.get("overall_score", 0)
    emoji = _score_emoji(score)
    comment = feedback.get("overall_comment", "")

    strengths = feedback.get("strengths", [])
    improvements = feedback.get("improvements", [])
    recommendations = feedback.get("recommendations", [])
    criteria = feedback.get("criteria_scores", [])
    key_moment = feedback.get("key_moment", "")

    lines: list[str] = [
        f"📊 <b>Разбор переговоров</b>\n",
        f"{emoji} <b>Общая оценка: {score}/10</b>",
        f"<i>{comment}</i>\n",
    ]

    if strengths:
        lines.append("✅ <b>Что хорошо:</b>")
        for s in strengths:
            lines.append(f"• {s}")
        lines.append("")

    if improvements:
        lines.append("📌 <b>Что улучшить:</b>")
        for imp in improvements:
            lines.append(f"• {imp}")
        lines.append("")

    if recommendations:
        lines.append("💡 <b>Рекомендации:</b>")
        for rec in recommendations:
            lines.append(f"• {rec}")
        lines.append("")

    if criteria:
        lines.append("📋 <b>По критериям:</b>")
        for c in criteria:
            c_score = c.get("score", "—")
            c_name = c.get("name", "")
            c_comment = c.get("comment", "")
            lines.append(f"• <b>{c_name}:</b> {c_score}/10 — <i>{c_comment}</i>")
        lines.append("")

    key_mistakes = feedback.get("key_mistakes", [])
    if key_mistakes:
        lines.append("🔬 <b>Разбор по моментам:</b>")
        for m in key_mistakes:
            user_said = m.get("user_said", "")
            problem = m.get("problem", "")
            better = m.get("better", "")
            lines.append(f"\n❌ Вы сказали: <i>«{user_said}»</i>")
            if problem:
                lines.append(f"⚠️ {problem}")
            if better:
                lines.append(f"✅ Лучше: <i>{better}</i>")
        lines.append("")

    if key_moment:
        lines.append(f"🔑 <b>Ключевой момент:</b>\n<i>{key_moment}</i>")

    return "\n".join(lines)


def _streak_line(feedback: dict) -> str:
    streak = feedback.get("_streak", 0)
    if streak <= 0:
        return ""
    if streak == 1:
        return "\n\n💡 Начало положено! Возвращайтесь завтра, чтобы начать стрик 🔥"
    days = f"{streak} {'день' if streak == 1 else 'дня' if 2 <= streak <= 4 else 'дней'}"
    return f"\n\n🔥 <b>Стрик: {days} подряд!</b> Так держать!"


async def send_feedback(
    bot: Bot,
    chat_id: int,
    feedback: dict,
    scenario_id: str,
) -> None:
    """Send formatted feedback message with action buttons."""
    text = _format_feedback(feedback, scenario_id) + _streak_line(feedback)
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=feedback_keyboard(scenario_id),
        )
    except Exception as exc:
        logger.error("failed to send feedback", error=str(exc))
        await bot.send_message(
            chat_id=chat_id,
            text="Разбор готов, но произошла ошибка форматирования. Попробуйте начать новый диалог.",
            reply_markup=main_menu_keyboard(),
        )


@router.callback_query(lambda c: c.data and c.data.startswith("feedback:retry:"))
async def handle_retry(callback: CallbackQuery, dialog_service: DialogService) -> None:
    """Re-trigger scenario briefing for the same scenario."""
    await callback.answer()
    scenario_id = callback.data.split(":", 2)[2]  # type: ignore[union-attr]
    from diplomat_ai.bot.keyboards.scenarios import scenario_briefing_keyboard
    from diplomat_ai.core.services.scenario_loader import get_scenario
    try:
        scenario = get_scenario(scenario_id)
        from diplomat_ai.bot.handlers.scenario import scenario_briefing_text
        best = await dialog_service.get_user_best_score(callback.from_user.id, scenario_id)
        await callback.message.answer(  # type: ignore[union-attr]
            scenario_briefing_text(scenario, best_score=best),
            parse_mode=ParseMode.HTML,
            reply_markup=scenario_briefing_keyboard(scenario.id),
        )
    except KeyError:
        await callback.message.answer(  # type: ignore[union-attr]
            "Сценарий не найден. Выберите другой.",
            reply_markup=main_menu_keyboard(),
        )
