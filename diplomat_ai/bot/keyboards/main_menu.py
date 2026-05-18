from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🎯 Начать тренировку", callback_data="menu:train")
    builder.button(text="📊 Мой прогресс", callback_data="menu:stats")
    builder.button(text="📋 История диалогов", callback_data="menu:history")
    builder.button(text="💎 Premium", callback_data="billing:premium")
    builder.button(text="ℹ️ О боте", callback_data="menu:about")
    builder.adjust(1)
    return builder.as_markup()


def history_list_keyboard(dialogs: list) -> InlineKeyboardMarkup:
    from diplomat_ai.core.services.scenario_loader import get_scenario
    from diplomat_ai.infrastructure.database.models import DialogStatus

    builder = InlineKeyboardBuilder()
    for dialog in dialogs:
        try:
            scenario_name = get_scenario(dialog.scenario_id).name
        except KeyError:
            scenario_name = dialog.scenario_id

        status_icon = {
            DialogStatus.completed: "✅",
            DialogStatus.abandoned: "❌",
            DialogStatus.in_progress: "⏳",
        }.get(dialog.status, "❓")

        score_str = f"{dialog.score:.1f}" if dialog.score is not None else "—"
        date_str = dialog.started_at.strftime("%d.%m")
        label = f"{status_icon} {scenario_name} · {score_str}/10 · {date_str}"

        builder.button(text=label, callback_data=f"history:view:{dialog.id}")

    builder.button(text="🏠 В меню", callback_data="menu:back")
    builder.adjust(1)
    return builder.as_markup()


def history_detail_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ К истории", callback_data="menu:history")
    builder.button(text="🏠 В меню", callback_data="menu:back")
    builder.adjust(1)
    return builder.as_markup()
