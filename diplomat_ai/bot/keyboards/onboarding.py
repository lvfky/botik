from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def role_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💼 Менеджер по продажам", callback_data="role:sales_manager")
    builder.button(text="🚀 Предприниматель", callback_data="role:entrepreneur")
    builder.button(text="💻 Фрилансер", callback_data="role:freelancer")
    builder.button(text="👥 HR-специалист", callback_data="role:hr")
    builder.button(text="🔹 Другое", callback_data="role:other")
    builder.adjust(1)
    return builder.as_markup()
