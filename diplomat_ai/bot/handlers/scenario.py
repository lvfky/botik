import uuid

from aiogram import Bot, Router
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from diplomat_ai.bot.keyboards.dialog import end_dialog_keyboard
from diplomat_ai.bot.keyboards.main_menu import main_menu_keyboard
from diplomat_ai.bot.keyboards.scenarios import scenario_briefing_keyboard, scenarios_list_keyboard
from diplomat_ai.bot.states.states import DialogStates
from diplomat_ai.config import get_logger
from diplomat_ai.core.models.scenario import Scenario
from diplomat_ai.core.services.billing import BillingService
from diplomat_ai.core.services.dialog_service import DialogService
from diplomat_ai.core.services.scenario_loader import get_all_scenarios, get_scenario
from diplomat_ai.core.services.user_service import UserService

router = Router(name="scenario")
logger = get_logger(__name__)

_DIFFICULTY_LABEL = {"easy": "Легкий", "medium": "Средний", "hard": "Сложный"}
_CATEGORY_LABEL = {"sales": "Продажи", "negotiation": "Переговоры", "hr": "HR"}


def scenario_list_text(scenarios: list[Scenario]) -> str:
    lines = ["<b>Выберите сценарий для тренировки:</b>\n"]
    for s in scenarios:
        diff = _DIFFICULTY_LABEL.get(s.difficulty, s.difficulty)
        cat = _CATEGORY_LABEL.get(s.category, s.category)
        lines.append(
            f"{s.difficulty_emoji} <b>{s.name}</b>\n"
            f"   {s.category_emoji} {cat} · {diff}\n"
            f"   <i>{s.description}</i>\n"
        )
    return "\n".join(lines)


def scenario_briefing_text(s: Scenario, best_score: tuple | None = None) -> str:
    diff = _DIFFICULTY_LABEL.get(s.difficulty, s.difficulty)
    cat = _CATEGORY_LABEL.get(s.category, s.category)
    criteria_lines = "\n".join(
        f"  • {c.name}" for c in s.evaluation_criteria
    )
    context_block = f"\n\n🧑‍💼 <b>Ваша роль:</b>\n{s.user_context}" if s.user_context else ""
    tip_block = f"\n\n💡 <b>Совет перед стартом:</b>\n<i>{s.tip}</i>" if s.tip else ""

    record_block = ""
    if best_score is not None:
        score_val, score_at = best_score
        record_block = (
            f"\n\n🏆 <b>Ваш рекорд по этому сценарию:</b> "
            f"{score_val:.1f}/10 (от {score_at.strftime('%d.%m.%Y')})"
        )

    return (
        f"{s.difficulty_emoji} <b>{s.name}</b>\n"
        f"{s.category_emoji} {cat} · {diff} · до {s.max_turns} реплик\n\n"
        f"<b>Задача:</b> {s.description}"
        f"{context_block}"
        f"{tip_block}"
        f"{record_block}\n\n"
        f"<b>Вас оценят по критериям:</b>\n{criteria_lines}\n\n"
        f"Готовы начать?"
    )


@router.callback_query(lambda c: c.data == "menu:train")
async def handle_train(callback: CallbackQuery, state: FSMContext, dialog_service: DialogService) -> None:
    await callback.answer()
    data = await state.get_data()
    dialog_id_str = data.get("dialog_id")
    if dialog_id_str:
        try:
            await dialog_service.abandon_dialog(uuid.UUID(dialog_id_str))
        except Exception:
            pass
        await state.clear()
    scenarios = get_all_scenarios()
    await callback.message.edit_text(  # type: ignore[union-attr]
        scenario_list_text(scenarios),
        parse_mode=ParseMode.HTML,
        reply_markup=scenarios_list_keyboard(scenarios),
    )


@router.callback_query(lambda c: c.data and c.data.startswith("scenario:select:"))
async def handle_scenario_select(
    callback: CallbackQuery, dialog_service: DialogService
) -> None:
    await callback.answer()
    scenario_id = callback.data.split(":", 2)[2]  # type: ignore[union-attr]
    try:
        scenario = get_scenario(scenario_id)
    except KeyError:
        await callback.answer("Сценарий не найден.", show_alert=True)
        return

    best = await dialog_service.get_user_best_score(callback.from_user.id, scenario_id)

    await callback.message.edit_text(  # type: ignore[union-attr]
        scenario_briefing_text(scenario, best_score=best),
        parse_mode=ParseMode.HTML,
        reply_markup=scenario_briefing_keyboard(scenario.id),
    )


@router.callback_query(lambda c: c.data and c.data.startswith("scenario:start:"))
async def handle_scenario_start(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    dialog_service: DialogService,
    user_service: UserService,
    billing_service: BillingService,
) -> None:
    await callback.answer()
    scenario_id = callback.data.split(":", 2)[2]  # type: ignore[union-attr]
    try:
        scenario = get_scenario(scenario_id)
    except KeyError:
        await callback.answer("Сценарий не найден.", show_alert=True)
        return

    user = await user_service.get_user(callback.from_user.id)
    if user is None:
        await callback.answer("Сначала запустите /start.", show_alert=True)
        return

    # Free-tier check: deny if daily quota exhausted
    allowed, info = await billing_service.can_start_dialog(callback.from_user.id)
    if not allowed:
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
        used = info.get("used_today", 0)
        limit = info.get("limit", 3)
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💎 Подключить Premium", callback_data="billing:premium")],
            [InlineKeyboardButton(text="⬅ В меню", callback_data="menu:back")],
        ])
        await callback.message.answer(  # type: ignore[union-attr]
            f"⏸ <b>Вы достигли дневного лимита</b>\n\n"
            f"Сегодня вы провели <b>{used} из {limit}</b> бесплатных диалогов. "
            f"Лимит обновится завтра в полночь.\n\n"
            f"Хотите безлимит прямо сейчас? Подключите Premium.",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    # Abandon any existing active dialog
    existing = await dialog_service.get_active_dialog(callback.from_user.id)
    if existing is not None:
        await dialog_service.abandon_dialog(existing.id)

    dialog = await dialog_service.start_dialog(callback.from_user.id, scenario)

    await state.set_state(DialogStates.active)
    await state.update_data(
        dialog_id=str(dialog.id),
        scenario_id=scenario.id,
    )

    # Remove keyboard from briefing message so old buttons stop working
    try:
        await callback.message.edit_reply_markup(reply_markup=None)  # type: ignore[union-attr]
    except Exception:
        pass

    if scenario.ai_starts_first:
        await callback.message.answer(  # type: ignore[union-attr]
            f"🎬 <b>Диалог начат!</b>\n\n"
            f"<b>Сценарий:</b> {scenario.name}\n"
            f"<b>Реплик:</b> до {scenario.max_turns}\n\n"
            f"Собеседник начинает первым...",
            parse_mode=ParseMode.HTML,
            reply_markup=end_dialog_keyboard(),
        )
        from aiogram.enums import ChatAction
        await bot.send_chat_action(callback.message.chat.id, ChatAction.TYPING)  # type: ignore[union-attr]
        from diplomat_ai.bot.handlers.dialog import stream_opening_to_chat
        await stream_opening_to_chat(
            bot=bot,
            chat_id=callback.message.chat.id,  # type: ignore[union-attr]
            dialog_id=dialog.id,
            turn_num=1,
            max_turns=scenario.max_turns,
            dialog_service=dialog_service,
        )
    else:
        await callback.message.answer(  # type: ignore[union-attr]
            f"🎬 <b>Диалог начат!</b>\n\n"
            f"<b>Сценарий:</b> {scenario.name}\n"
            f"<b>Реплик:</b> до {scenario.max_turns}\n\n"
            f"Напишите своё первое сообщение — и переговоры начнутся. Удачи! 💪",
            parse_mode=ParseMode.HTML,
            reply_markup=end_dialog_keyboard(),
        )
    logger.info(
        "dialog started by user",
        user_id=callback.from_user.id,
        scenario_id=scenario_id,
        dialog_id=str(dialog.id),
    )
