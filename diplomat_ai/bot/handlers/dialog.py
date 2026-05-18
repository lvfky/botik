import asyncio
import re
import time
import uuid

import openai
from aiogram import Bot, F, Router
from aiogram.enums import ChatAction, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from diplomat_ai.bot.handlers.feedback import send_feedback
from diplomat_ai.bot.keyboards.dialog import end_dialog_keyboard
from diplomat_ai.bot.states.states import DialogStates
from diplomat_ai.config import get_logger, settings
from diplomat_ai.core.services.dialog_service import DialogService
from diplomat_ai.core.services.feedback_service import FeedbackService
from diplomat_ai.core.services.scenario_loader import get_scenario
from diplomat_ai.core.utils import markdown_to_html, split_for_telegram, truncate_for_telegram

router = Router(name="dialog")
logger = get_logger(__name__)


async def stream_opening_to_chat(
    bot: Bot,
    chat_id: int,
    dialog_id: uuid.UUID,
    turn_num: int,
    max_turns: int,
    dialog_service: DialogService,
) -> None:
    """Stream AI's opening line (for ai_starts_first scenarios)."""
    placeholder = await bot.send_message(chat_id, "▌")
    accumulated = ""
    chars_since_edit = 0
    last_edit_at = 0.0

    try:
        async def _do_stream() -> None:
            nonlocal accumulated, chars_since_edit, last_edit_at
            async for chunk in dialog_service.stream_ai_opening(dialog_id):
                accumulated += chunk
                chars_since_edit += len(chunk)
                now = time.monotonic()
                if (now - last_edit_at) >= settings.streaming_update_interval and chars_since_edit >= (settings.streaming_min_tokens * 4):
                    try:
                        await bot.edit_message_text(accumulated + "▌", chat_id=chat_id, message_id=placeholder.message_id)
                        last_edit_at = now
                        chars_since_edit = 0
                    except (TelegramBadRequest, TelegramRetryAfter):
                        pass

        await asyncio.wait_for(_do_stream(), timeout=settings.llm_timeout_seconds)
        await _finalize_text_response(
            bot=bot,
            chat_id=chat_id,
            placeholder_id=placeholder.message_id,
            raw_text=accumulated,
            turn_num=turn_num,
            max_turns=max_turns,
        )
    except Exception as exc:
        logger.error("ai opening stream failed", error=str(exc))
        try:
            await bot.edit_message_text("Произошла ошибка при старте диалога. Попробуйте снова.", chat_id=chat_id, message_id=placeholder.message_id)
        except TelegramBadRequest:
            pass


async def _finalize_text_response(
    bot: Bot,
    chat_id: int,
    placeholder_id: int,
    raw_text: str,
    turn_num: int,
    max_turns: int,
) -> None:
    """Edit placeholder with the cleaned/truncated AI reply; spill overflow as new messages."""
    safe_body = markdown_to_html(raw_text)
    header = f"💬 <b>Реплика {turn_num}/{max_turns}</b>\n\n"

    chunks = split_for_telegram(safe_body)
    first = header + chunks[0]
    overflow = chunks[1:]

    # Last message gets the keyboard; others stand alone.
    if not overflow:
        await bot.edit_message_text(
            text=truncate_for_telegram(first),
            chat_id=chat_id,
            message_id=placeholder_id,
            parse_mode=ParseMode.HTML,
            reply_markup=end_dialog_keyboard(),
        )
        return

    await bot.edit_message_text(
        text=truncate_for_telegram(first),
        chat_id=chat_id,
        message_id=placeholder_id,
        parse_mode=ParseMode.HTML,
    )
    for i, part in enumerate(overflow):
        is_last = i == len(overflow) - 1
        await bot.send_message(
            chat_id=chat_id,
            text=truncate_for_telegram(part),
            parse_mode=ParseMode.HTML,
            reply_markup=end_dialog_keyboard() if is_last else None,
        )


def _rate_limit_message(exc: openai.RateLimitError) -> str:
    match = re.search(r"try again in ([0-9hms. ]+)\.", str(exc))
    wait = match.group(1).strip() if match else "несколько минут"
    return (
        f"⏳ Сервис временно недоступен — исчерпан дневной лимит запросов.\n"
        f"Попробуйте через <b>{wait}</b>."
    )


async def _stream_response(
    bot: Bot,
    chat_id: int,
    dialog_id: uuid.UUID,
    user_text: str,
    turn_num: int,
    max_turns: int,
    dialog_service: DialogService,
) -> str:
    """
    Stream AI response to a Telegram message.
    Returns the full accumulated response text.
    """
    placeholder = await bot.send_message(chat_id, "▌")

    accumulated = ""
    chars_since_edit = 0
    last_edit_at = 0.0

    async def _do_stream() -> None:
        nonlocal accumulated, chars_since_edit, last_edit_at
        async for chunk in dialog_service.stream_ai_response(dialog_id, user_text):
            accumulated += chunk
            chars_since_edit += len(chunk)

            now = time.monotonic()
            time_ok = (now - last_edit_at) >= settings.streaming_update_interval
            tokens_ok = chars_since_edit >= (settings.streaming_min_tokens * 4)

            if time_ok and tokens_ok and accumulated:
                try:
                    await bot.edit_message_text(
                        text=accumulated + "▌",
                        chat_id=chat_id,
                        message_id=placeholder.message_id,
                    )
                    last_edit_at = now
                    chars_since_edit = 0
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after)
                except TelegramBadRequest:
                    pass

    try:
        await asyncio.wait_for(_do_stream(), timeout=settings.llm_timeout_seconds)
        await _finalize_text_response(
            bot=bot,
            chat_id=chat_id,
            placeholder_id=placeholder.message_id,
            raw_text=accumulated,
            turn_num=turn_num,
            max_turns=max_turns,
        )

    except asyncio.TimeoutError:
        logger.error("streaming timeout", dialog_id=str(dialog_id), timeout=settings.llm_timeout_seconds)
        timeout_text = (
            accumulated
            or "⏱ ИИ не успел ответить за отведённое время. Попробуйте ещё раз — обычно это разовый сбой."
        )
        try:
            await bot.edit_message_text(
                text=timeout_text,
                chat_id=chat_id,
                message_id=placeholder.message_id,
                reply_markup=end_dialog_keyboard() if accumulated else None,
            )
        except TelegramBadRequest:
            await bot.send_message(chat_id, timeout_text)

    except openai.RateLimitError as exc:
        logger.error("streaming rate limit", dialog_id=str(dialog_id))
        msg = _rate_limit_message(exc)
        try:
            await bot.edit_message_text(
                text=msg, chat_id=chat_id, message_id=placeholder.message_id,
                parse_mode=ParseMode.HTML,
            )
        except TelegramBadRequest:
            await bot.send_message(chat_id, msg, parse_mode=ParseMode.HTML)

    except Exception as exc:
        logger.error("streaming failed", error=str(exc), dialog_id=str(dialog_id))
        fallback_text = accumulated or "Произошла ошибка. Попробуйте ещё раз."
        try:
            await bot.edit_message_text(
                text=fallback_text,
                chat_id=chat_id,
                message_id=placeholder.message_id,
                reply_markup=end_dialog_keyboard() if accumulated else None,
            )
        except TelegramBadRequest:
            await bot.send_message(
                chat_id,
                fallback_text,
                reply_markup=end_dialog_keyboard() if accumulated else None,
            )

    return accumulated


async def _voice_response(
    bot: Bot,
    chat_id: int,
    dialog_id: uuid.UUID,
    user_text: str,
    turn_num: int,
    max_turns: int,
    scenario_id: str,
    dialog_service: DialogService,
) -> str:
    """Collect full AI response silently, then send as voice message."""
    from aiogram.types import BufferedInputFile

    from diplomat_ai.infrastructure.voice.tts import synthesize

    parts: list[str] = []

    async def _collect() -> None:
        async for chunk in dialog_service.stream_ai_response(dialog_id, user_text):
            parts.append(chunk)

    try:
        await asyncio.wait_for(_collect(), timeout=settings.llm_timeout_seconds)
    except asyncio.TimeoutError:
        logger.error("voice response timeout", dialog_id=str(dialog_id))
        await bot.send_message(
            chat_id,
            "⏱ ИИ не успел ответить. Попробуйте ещё раз или напишите текстом.",
        )
        return ""
    except openai.RateLimitError as exc:
        logger.error("voice response rate limit", dialog_id=str(dialog_id))
        await bot.send_message(chat_id, _rate_limit_message(exc), parse_mode=ParseMode.HTML)
        return ""
    except Exception as exc:
        logger.error("voice response failed", error=str(exc))
        await bot.send_message(chat_id, "Произошла ошибка. Попробуйте ещё раз.")
        return ""

    full_response = "".join(parts)
    if not full_response:
        return ""

    try:
        audio_bytes = await synthesize(full_response, scenario_id)
        caption = f"🎙 Реплика {turn_num}/{max_turns}"
        await bot.send_voice(
            chat_id,
            BufferedInputFile(audio_bytes, "response.mp3"),
            caption=caption,
            reply_markup=end_dialog_keyboard(),
        )
    except Exception as exc:
        logger.error("tts failed, falling back to text", error=str(exc))
        header = f"💬 <b>Реплика {turn_num}/{max_turns}</b>\n\n"
        safe_body = markdown_to_html(full_response)
        chunks = split_for_telegram(safe_body)
        await bot.send_message(
            chat_id,
            truncate_for_telegram(header + chunks[0]),
            parse_mode=ParseMode.HTML,
            reply_markup=end_dialog_keyboard() if len(chunks) == 1 else None,
        )
        for i, part in enumerate(chunks[1:]):
            is_last = i == len(chunks) - 2
            await bot.send_message(
                chat_id,
                truncate_for_telegram(part),
                parse_mode=ParseMode.HTML,
                reply_markup=end_dialog_keyboard() if is_last else None,
            )

    return full_response


@router.message(DialogStates.active, F.voice)
async def handle_voice_dialog_message(
    message: Message,
    state: FSMContext,
    bot: Bot,
    dialog_service: DialogService,
    feedback_service: FeedbackService,
) -> None:
    from diplomat_ai.infrastructure.voice.stt import transcribe_audio

    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)

    voice_file = await bot.get_file(message.voice.file_id)  # type: ignore[union-attr]
    downloaded = await bot.download_file(voice_file.file_path)  # type: ignore[union-attr]
    audio_bytes = downloaded.read()  # type: ignore[union-attr]

    try:
        user_text = await transcribe_audio(audio_bytes, settings.groq_api_key)
    except Exception as exc:
        logger.error("transcription failed", error=str(exc))
        await message.answer(
            "⚠️ Не удалось распознать голос. Попробуйте ещё раз или напишите текстом."
        )
        return

    if not user_text:
        await message.answer("⚠️ Не удалось распознать речь. Говорите чётче или напишите текстом.")
        return

    await message.answer(f"🎙 <i>{user_text}</i>", parse_mode=ParseMode.HTML)

    data = await state.get_data()
    dialog_id = uuid.UUID(data["dialog_id"])
    scenario_id = data["scenario_id"]
    scenario = get_scenario(scenario_id)

    turns_before = await dialog_service.count_user_turns(dialog_id)
    turn_num = turns_before + 1

    await bot.send_chat_action(message.chat.id, ChatAction.RECORD_VOICE)

    await _voice_response(
        bot=bot,
        chat_id=message.chat.id,
        dialog_id=dialog_id,
        user_text=user_text,
        turn_num=turn_num,
        max_turns=scenario.max_turns,
        scenario_id=scenario_id,
        dialog_service=dialog_service,
    )

    if turn_num >= scenario.max_turns:
        await asyncio.sleep(1)
        await message.answer(
            f"🏁 Диалог завершён — достигнуто максимальное количество реплик ({scenario.max_turns})."
        )
        await _finish_dialog(
            bot=bot,
            chat_id=message.chat.id,
            state=state,
            dialog_id=dialog_id,
            scenario_id=scenario_id,
            dialog_service=dialog_service,
            feedback_service=feedback_service,
        )


@router.message(DialogStates.active, F.text)
async def handle_dialog_message(
    message: Message,
    state: FSMContext,
    bot: Bot,
    dialog_service: DialogService,
    feedback_service: FeedbackService,
) -> None:
    user_text = (message.text or "").strip()

    if len(user_text) > settings.max_message_length:
        await message.answer(
            f"⚠️ Сообщение слишком длинное. Максимум {settings.max_message_length} символов."
        )
        return

    data = await state.get_data()
    dialog_id = uuid.UUID(data["dialog_id"])
    scenario_id = data["scenario_id"]
    scenario = get_scenario(scenario_id)

    turns_before = await dialog_service.count_user_turns(dialog_id)
    turn_num = turns_before + 1

    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)

    await _stream_response(
        bot=bot,
        chat_id=message.chat.id,
        dialog_id=dialog_id,
        user_text=user_text,
        turn_num=turn_num,
        max_turns=scenario.max_turns,
        dialog_service=dialog_service,
    )

    if turn_num >= scenario.max_turns:
        await asyncio.sleep(1)
        await message.answer(
            f"🏁 Диалог завершён — достигнуто максимальное количество реплик ({scenario.max_turns})."
        )
        await _finish_dialog(
            bot=bot,
            chat_id=message.chat.id,
            state=state,
            dialog_id=dialog_id,
            scenario_id=scenario_id,
            dialog_service=dialog_service,
            feedback_service=feedback_service,
        )


@router.callback_query(DialogStates.active, F.data == "dialog:end")
async def handle_end_dialog(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    dialog_service: DialogService,
    feedback_service: FeedbackService,
) -> None:
    await callback.answer()

    data = await state.get_data()
    dialog_id = uuid.UUID(data["dialog_id"])
    scenario_id = data["scenario_id"]

    turns = await dialog_service.count_user_turns(dialog_id)
    if turns == 0:
        await dialog_service.abandon_dialog(dialog_id)
        await state.clear()
        from diplomat_ai.bot.keyboards.main_menu import main_menu_keyboard
        await callback.message.answer(  # type: ignore[union-attr]
            "Диалог отменён — вы ещё не отправили ни одного сообщения.",
            reply_markup=main_menu_keyboard(),
        )
        return

    await _finish_dialog(
        bot=bot,
        chat_id=callback.message.chat.id,  # type: ignore[union-attr]
        state=state,
        dialog_id=dialog_id,
        scenario_id=scenario_id,
        dialog_service=dialog_service,
        feedback_service=feedback_service,
    )


_FEEDBACK_PROGRESS_STAGES: list[tuple[str, float]] = [
    ("🔍 Считываю реплики...", 1.5),
    ("⚖️ Оцениваю аргументы и тактику...", 2.5),
    ("📋 Сверяюсь с критериями сценария...", 3.0),
    ("💡 Формулирую рекомендации...", 3.5),
    ("📝 Собираю итоговый разбор...", 5.0),
]


async def _animate_feedback_progress(bot: Bot, chat_id: int, message_id: int) -> None:
    """Run an in-place progress animation while feedback is generating.

    Designed to be cancelled by the caller as soon as feedback is ready.
    Each stage *appends* to the message so the user sees progress accumulate.
    """
    accumulated = "📊 <b>Готовлю разбор переговоров</b>\n"
    for text, delay in _FEEDBACK_PROGRESS_STAGES:
        accumulated += f"\n<i>{text}</i>"
        try:
            await bot.edit_message_text(
                accumulated,
                chat_id=chat_id,
                message_id=message_id,
                parse_mode=ParseMode.HTML,
            )
        except (TelegramBadRequest, TelegramRetryAfter):
            pass
        await asyncio.sleep(delay)
    # If LLM is still going past all stages, keep the last message and idle.
    while True:
        await asyncio.sleep(5)


async def _finish_dialog(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    dialog_id: uuid.UUID,
    scenario_id: str,
    dialog_service: DialogService,
    feedback_service: FeedbackService,
) -> None:
    """Generate feedback (with animated progress), clear state, display results."""
    await state.clear()
    scenario = get_scenario(scenario_id)

    await bot.send_chat_action(chat_id, ChatAction.TYPING)

    progress_msg = await bot.send_message(
        chat_id,
        "📊 <b>Готовлю разбор переговоров</b>\n\n<i>🔍 Считываю реплики...</i>",
        parse_mode=ParseMode.HTML,
    )
    progress_task = asyncio.create_task(
        _animate_feedback_progress(bot, chat_id, progress_msg.message_id)
    )

    try:
        feedback = await feedback_service.generate_and_save(dialog_id, scenario)
    finally:
        progress_task.cancel()
        try:
            await progress_task
        except (asyncio.CancelledError, Exception):
            pass
        try:
            await bot.delete_message(chat_id, progress_msg.message_id)
        except TelegramBadRequest:
            pass

    await send_feedback(bot=bot, chat_id=chat_id, feedback=feedback, scenario_id=scenario_id)
