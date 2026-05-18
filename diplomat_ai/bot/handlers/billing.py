"""Telegram Stars payment flow + premium status command + referral link.

Telegram Stars (XTR currency) — native in-app currency, no PSP setup needed.
Flow: invoice → user pays in Telegram → pre_checkout_query (we ack ok=True) →
successful_payment (we grant premium and confirm to user).
"""
from aiogram import Bot, F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from diplomat_ai.config import get_logger, settings
from diplomat_ai.core.services.billing import BillingService
from diplomat_ai.core.services.user_service import UserService

router = Router(name="billing")
logger = get_logger(__name__)


def _premium_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text=f"⭐ Купить Premium — {settings.premium_price_stars} Stars",
                callback_data="billing:buy",
            )],
            [InlineKeyboardButton(text="⬅ В меню", callback_data="menu:back")],
        ]
    )


def _format_premium_pitch() -> str:
    return (
        "💎 <b>ДипломатAI Premium</b>\n\n"
        "<b>Что входит:</b>\n"
        "• Безлимитные диалоги (вместо <b>3 в день</b>)\n"
        "• Приоритет в очереди при пиковой нагрузке\n"
        "• Голосовые ответы (OpenAI TTS)\n"
        "• Все будущие сценарии — без доплаты\n\n"
        f"<b>Цена:</b> {settings.premium_price_stars} ⭐ "
        f"за {settings.premium_duration_days} дней\n\n"
        f"<i>Оплата проходит через Telegram Stars — безопасно и без карт.</i>"
    )


def _format_status(s: dict) -> str:
    if s["premium"]:
        until = s["premium_until"]
        return (
            "💎 <b>У вас активен Premium</b>\n\n"
            f"Действует до: <b>{until.strftime('%d.%m.%Y %H:%M')}</b>\n\n"
            "Спасибо, что поддерживаете проект!"
        )
    used = s["used_today"]
    remaining = s["remaining"]
    return (
        f"🎯 <b>Ваш статус: Free</b>\n\n"
        f"Сегодня использовано: <b>{used}/{s['limit']}</b> диалогов\n"
        f"Осталось бесплатных на сегодня: <b>{remaining}</b>\n\n"
        "Хотите безлимит? Подключите Premium ниже."
    )


# ---------- /premium command + callback ----------

@router.message(Command("premium"))
async def cmd_premium(message: Message, billing_service: BillingService) -> None:
    status = await billing_service.get_status(message.from_user.id)
    text = _format_status(status) + "\n\n" + _format_premium_pitch()
    if status["premium"]:
        # Already premium — no buy button, but allow extending
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=f"⭐ Продлить — {settings.premium_price_stars} Stars",
                callback_data="billing:buy",
            )],
        ])
    else:
        kb = _premium_keyboard()
    await message.answer(text, parse_mode=ParseMode.HTML, reply_markup=kb)


@router.callback_query(F.data == "billing:premium")
async def cb_premium(callback: CallbackQuery, billing_service: BillingService) -> None:
    await callback.answer()
    status = await billing_service.get_status(callback.from_user.id)
    text = _format_status(status) + "\n\n" + _format_premium_pitch()
    try:
        await callback.message.edit_text(  # type: ignore[union-attr]
            text, parse_mode=ParseMode.HTML, reply_markup=_premium_keyboard()
        )
    except Exception:
        await callback.message.answer(  # type: ignore[union-attr]
            text, parse_mode=ParseMode.HTML, reply_markup=_premium_keyboard()
        )


@router.callback_query(F.data == "billing:buy")
async def cb_buy(callback: CallbackQuery, bot: Bot) -> None:
    await callback.answer()
    # Telegram Stars: provider_token must be empty, currency="XTR"
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title="ДипломатAI Premium",
        description=(
            f"Безлимитные диалоги на {settings.premium_duration_days} дней. "
            f"Голосовые ответы. Все будущие сценарии."
        ),
        payload=f"premium:{callback.from_user.id}:{settings.premium_duration_days}",
        provider_token="",  # empty for Stars
        currency="XTR",
        prices=[LabeledPrice(label="Premium 30 дней", amount=settings.premium_price_stars)],
    )


# ---------- payment lifecycle ----------

@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery) -> None:
    """Telegram asks us to confirm the order before charging — always ack."""
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(
    message: Message, billing_service: BillingService
) -> None:
    """Charge succeeded — grant premium and confirm to user."""
    payment = message.successful_payment
    payload = payment.invoice_payload  # "premium:<user_id>:<days>"
    try:
        kind, uid_str, days_str = payload.split(":")
        if kind != "premium":
            raise ValueError(f"unexpected payload kind: {kind}")
        days = int(days_str)
    except (ValueError, AttributeError) as exc:
        logger.error("payment_payload_parse_failed", payload=payload, error=str(exc))
        await message.answer(
            "Платёж получен, но что-то пошло не так с активацией. "
            "Свяжитесь с поддержкой — деньги вернём или активируем вручную."
        )
        return

    new_until = await billing_service.grant_premium(message.from_user.id, days)
    logger.info(
        "payment_succeeded",
        user_id=message.from_user.id,
        amount=payment.total_amount,
        currency=payment.currency,
        until=str(new_until),
    )
    await message.answer(
        f"✨ <b>Premium активирован!</b>\n\n"
        f"Действует до: <b>{new_until.strftime('%d.%m.%Y %H:%M')}</b>\n\n"
        f"Спасибо за поддержку! Теперь вам доступны:\n"
        f"• Безлимитные диалоги\n"
        f"• Голосовые ответы\n"
        f"• Все будущие сценарии",
        parse_mode=ParseMode.HTML,
    )


# ---------- /referral command ----------

@router.message(Command("referral"))
async def cmd_referral(message: Message, bot: Bot, user_service: UserService) -> None:
    user = await user_service.get_user(message.from_user.id)
    if user is None:
        await message.answer("Сначала запустите /start.")
        return

    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
    count = user.referral_count or 0

    text = (
        f"🔗 <b>Ваша реферальная ссылка</b>\n\n"
        f"<code>{link}</code>\n\n"
        f"Когда друг зарегистрируется по вашей ссылке и выберет роль, "
        f"вы оба получаете <b>+{settings.referral_bonus_days} дня Premium</b> бесплатно.\n\n"
        f"Привели друзей: <b>{count}</b>"
    )
    await message.answer(text, parse_mode=ParseMode.HTML)
