from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def end_dialog_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🏁 Завершить диалог", callback_data="dialog:end")
    return builder.as_markup()


def feedback_keyboard(scenario_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Попробовать ещё раз", callback_data=f"feedback:retry:{scenario_id}")
    builder.button(text="📋 Другой сценарий", callback_data="menu:train")
    builder.button(text="🏠 В меню", callback_data="menu:back")
    builder.adjust(1)
    return builder.as_markup()
