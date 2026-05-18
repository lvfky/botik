from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from diplomat_ai.core.models.scenario import Scenario


def scenarios_list_keyboard(scenarios: list[Scenario]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for s in scenarios:
        label = f"{s.difficulty_emoji} {s.name}"
        builder.button(text=label, callback_data=f"scenario:select:{s.id}")
    builder.button(text="🏠 В меню", callback_data="menu:back")
    builder.adjust(1)
    return builder.as_markup()


def scenario_briefing_keyboard(scenario_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="▶️ Начать диалог", callback_data=f"scenario:start:{scenario_id}")
    builder.button(text="◀️ Назад к списку", callback_data="menu:train")
    builder.adjust(1)
    return builder.as_markup()
