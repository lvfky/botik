import uuid

from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.types import CallbackQuery

from diplomat_ai.bot.keyboards.main_menu import (
    history_detail_keyboard,
    history_list_keyboard,
    main_menu_keyboard,
)
from diplomat_ai.config import get_logger
from diplomat_ai.core.services.dialog_service import DialogService
from diplomat_ai.core.services.scenario_loader import get_scenario
from diplomat_ai.core.services.user_service import UserService
from diplomat_ai.infrastructure.database.models import DialogStatus

router = Router(name="profile")
logger = get_logger(__name__)

_ROLE_LABELS = {
    "sales_manager": "Менеджер по продажам",
    "entrepreneur": "Предприниматель",
    "freelancer": "Фрилансер",
    "hr": "HR-специалист",
    "other": "Другое",
}

_ABOUT_TEXT = (
    "<b>ДипломатAI</b> — тренажёр переговоров на базе искусственного интеллекта.\n\n"
    "🎯 <b>Что вы получаете:</b>\n"
    "• Реалистичные сценарии переговоров\n"
    "• AI-собеседник, который ведёт себя как живой человек\n"
    "• Детальный разбор каждого диалога с оценкой\n"
    "• Конкретные рекомендации по улучшению\n\n"
    "📚 <b>Доступные категории:</b>\n"
    "• 💼 Продажи — холодные звонки, работа с возражениями\n"
    "• 🤝 Переговоры — ценовые переговоры, питч инвестору\n"
    "• 👥 HR — продажа вакансии кандидату\n\n"
    "Практикуйтесь регулярно — навыки приходят через повторение. 💪"
)


@router.callback_query(lambda c: c.data == "menu:stats")
async def handle_stats(
    callback: CallbackQuery,
    user_service: UserService,
    dialog_service: DialogService,
) -> None:
    await callback.answer()

    stats = await user_service.get_stats(callback.from_user.id)
    if not stats:
        await callback.message.answer(  # type: ignore[union-attr]
            "Профиль не найден. Запустите /start.",
            reply_markup=main_menu_keyboard(),
        )
        return

    avg = stats.get("average_score")
    avg_str = f"{avg:.1f}/10" if avg is not None else "нет данных"
    role = _ROLE_LABELS.get(stats.get("role", "other"), "Другое")
    since = stats["member_since"].strftime("%d.%m.%Y")

    dialogs = await dialog_service.get_user_history(callback.from_user.id, limit=10)
    scored = [d for d in dialogs if d.score is not None and d.status == DialogStatus.completed]
    trend_str = ""
    if len(scored) >= 2:
        recent = list(reversed(scored[:5]))  # 5 newest, oldest first
        scores = [d.score for d in recent]
        arrow = "📈" if scores[-1] > scores[0] else ("📉" if scores[-1] < scores[0] else "➡️")
        trend_str = "\n📉📈 <b>Динамика:</b> " + " → ".join(f"{s:.1f}" for s in scores) + f" {arrow}"

    streak = stats.get("streak", 0)
    streak_str = f"🔥 <b>Стрик:</b> {streak} {'день' if streak == 1 else 'дня' if 2 <= streak <= 4 else 'дней'}" if streak > 0 else ""

    text = (
        f"📊 <b>Ваш профиль</b>\n\n"
        f"👤 <b>Имя:</b> {stats['full_name']}\n"
        f"🏷️ <b>Роль:</b> {role}\n"
        f"📅 <b>С нами с:</b> {since}\n\n"
        f"🎯 <b>Диалогов проведено:</b> {stats['dialogs_count']}\n"
        f"⭐ <b>Средняя оценка:</b> {avg_str}"
        f"{trend_str}"
        + (f"\n{streak_str}" if streak_str else "")
    )

    await callback.message.edit_text(  # type: ignore[union-attr]
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(),
    )


@router.callback_query(lambda c: c.data == "menu:history")
async def handle_history(
    callback: CallbackQuery,
    dialog_service: DialogService,
) -> None:
    await callback.answer()

    dialogs = await dialog_service.get_user_history(callback.from_user.id, limit=10)
    if not dialogs:
        await callback.message.edit_text(  # type: ignore[union-attr]
            "У вас пока нет завершённых диалогов. Начните тренировку! 🎯",
            reply_markup=main_menu_keyboard(),
        )
        return

    text = "📋 <b>История диалогов</b>\nНажмите на диалог, чтобы посмотреть разбор."
    await callback.message.edit_text(  # type: ignore[union-attr]
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=history_list_keyboard(dialogs),
    )


@router.callback_query(lambda c: c.data and c.data.startswith("history:view:"))
async def handle_history_item(
    callback: CallbackQuery,
    dialog_service: DialogService,
) -> None:
    await callback.answer()

    dialog_id_str = callback.data.split(":", 2)[2]  # type: ignore[union-attr]
    try:
        dialog_id = uuid.UUID(dialog_id_str)
    except ValueError:
        await callback.message.answer("Некорректный ID диалога.")  # type: ignore[union-attr]
        return

    dialog = await dialog_service.get_dialog(dialog_id)
    if not dialog or not dialog.feedback_json:
        await callback.message.answer(  # type: ignore[union-attr]
            "Разбор для этого диалога недоступен.",
            reply_markup=history_detail_keyboard(),
        )
        return

    from diplomat_ai.bot.handlers.feedback import _format_feedback
    text = _format_feedback(dialog.feedback_json, dialog.scenario_id)

    try:
        scenario_name = get_scenario(dialog.scenario_id).name
    except KeyError:
        scenario_name = dialog.scenario_id

    date_str = dialog.started_at.strftime("%d.%m.%Y %H:%M")
    header = f"<b>{scenario_name}</b> · {date_str}\n\n"

    await callback.message.edit_text(  # type: ignore[union-attr]
        header + text,
        parse_mode=ParseMode.HTML,
        reply_markup=history_detail_keyboard(),
    )


@router.callback_query(lambda c: c.data == "menu:about")
async def handle_about(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.edit_text(  # type: ignore[union-attr]
        _ABOUT_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(),
    )
