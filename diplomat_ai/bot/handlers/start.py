import uuid

from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from diplomat_ai.bot.keyboards.main_menu import main_menu_keyboard
from diplomat_ai.bot.keyboards.onboarding import role_keyboard
from diplomat_ai.bot.states.states import OnboardingStates
from diplomat_ai.config import get_logger
from diplomat_ai.core.services.dialog_service import DialogService
from diplomat_ai.core.services.user_service import UserService
from diplomat_ai.infrastructure.database.models import UserRole


# Recommended first scenario per user role — picks something the user can relate to
# from their day-to-day work, so the first dialog clicks faster.
_FIRST_SCENARIO_BY_ROLE = {
    UserRole.sales_manager: "cold_call",
    UserRole.entrepreneur: "investor_pitch",
    UserRole.freelancer: "price_negotiation",
    UserRole.hr: "hr_interview",
    UserRole.other: "objection_handling",
}

_ONBOARDING_TEXT = (
    "✅ <b>Профиль готов!</b>\n\n"
    "Вот как это работает:\n\n"
    "1️⃣ Выбираете сценарий переговоров (5 на старте — от холодного звонка до питча инвестору)\n"
    "2️⃣ AI играет роль вашего собеседника — клиента, инвестора, кандидата — и ведёт себя как живой человек\n"
    "3️⃣ Вы пишете реплики (или голосом) — диалог идёт в реальном времени\n"
    "4️⃣ После диалога получаете <b>детальный разбор</b>: оценку, сильные стороны, конкретные ошибки и что говорить лучше\n\n"
    "💡 <i>Регулярная практика — главное. Стрик пополняется за каждый день, в который вы провели хотя бы один диалог.</i>\n\n"
    "Готовы начать? Я подобрал для вас стартовый сценарий👇"
)


def _onboarding_keyboard(recommended_scenario_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🚀 Начать с рекомендованного",
            callback_data=f"scenario:select:{recommended_scenario_id}",
        )],
        [InlineKeyboardButton(text="📚 Все сценарии", callback_data="menu:train")],
        [InlineKeyboardButton(text="🏠 В меню", callback_data="menu:back")],
    ])

router = Router(name="start")
logger = get_logger(__name__)

_WELCOME_NEW = (
    "👋 Добро пожаловать в <b>ДипломатAI</b>!\n\n"
    "Я — тренажёр переговоров. Здесь вы практикуете навыки продаж, "
    "управления возражениями и переговоров в безопасной среде.\n"
    "После каждого диалога AI даст детальный разбор ваших сильных сторон "
    "и точек роста.\n\n"
    "Как вас зовут? Введите своё имя:"
)

_WELCOME_BACK = "С возвращением, <b>{name}</b>! 👋\n\nЧем займёмся сегодня?"


def _parse_referrer_id(text: str | None) -> int | None:
    """Extract referrer user_id from /start ref_USERID deep-link payload."""
    if not text or " " not in text:
        return None
    payload = text.split(maxsplit=1)[1].strip()
    if not payload.startswith("ref_"):
        return None
    try:
        return int(payload[4:])
    except ValueError:
        return None


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    user_service: UserService,
) -> None:
    await state.clear()

    referrer_id = _parse_referrer_id(message.text)

    user, is_new = await user_service.get_or_create(
        user_id=message.from_user.id,
        full_name=message.from_user.full_name or "Пользователь",
        username=message.from_user.username,
    )

    if is_new:
        if referrer_id and referrer_id != message.from_user.id:
            await state.update_data(referrer_id=referrer_id)
        await state.set_state(OnboardingStates.waiting_name)
        await message.answer(_WELCOME_NEW, parse_mode=ParseMode.HTML)
    else:
        await message.answer(
            _WELCOME_BACK.format(name=user.full_name),
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(),
        )


@router.message(OnboardingStates.waiting_name)
async def handle_name(
    message: Message,
    state: FSMContext,
    user_service: UserService,
) -> None:
    name = message.text.strip() if message.text else ""
    if not name or len(name) > 100:
        await message.answer("Пожалуйста, введите корректное имя (до 100 символов).")
        return

    await user_service.set_full_name(message.from_user.id, name)
    await state.set_state(OnboardingStates.waiting_role)
    await message.answer(
        f"Отлично, <b>{name}</b>! 🎉\n\nКто вы по роду деятельности?",
        parse_mode=ParseMode.HTML,
        reply_markup=role_keyboard(),
    )


@router.callback_query(OnboardingStates.waiting_role)
async def handle_role(
    callback: CallbackQuery,
    state: FSMContext,
    user_service: UserService,
) -> None:
    if not callback.data or not callback.data.startswith("role:"):
        return
    await callback.answer()

    role_str = callback.data.split(":", 1)[1]
    try:
        role = UserRole(role_str)
    except ValueError:
        role = UserRole.other

    await user_service.set_role(callback.from_user.id, role)

    data = await state.get_data()
    referrer_id: int | None = data.get("referrer_id")
    await state.clear()

    if referrer_id:
        try:
            await user_service.process_referral(referrer_id, callback.from_user.id)
        except Exception:
            pass  # referral is best-effort; never block onboarding

    recommended = _FIRST_SCENARIO_BY_ROLE.get(role, "objection_handling")
    await callback.message.edit_text(  # type: ignore[union-attr]
        _ONBOARDING_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=_onboarding_keyboard(recommended),
    )


@router.callback_query(lambda c: c.data == "menu:back")
async def handle_menu_back(callback: CallbackQuery, state: FSMContext, dialog_service: DialogService) -> None:
    await callback.answer()
    data = await state.get_data()
    dialog_id_str = data.get("dialog_id")
    if dialog_id_str:
        try:
            await dialog_service.abandon_dialog(uuid.UUID(dialog_id_str))
        except Exception:
            pass
    await state.clear()
    await callback.message.edit_text(  # type: ignore[union-attr]
        "Главное меню:",
        reply_markup=main_menu_keyboard(),
    )
