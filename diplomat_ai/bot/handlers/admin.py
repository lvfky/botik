import html
import uuid

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from diplomat_ai.bot.filters.admin import AdminFilter
from diplomat_ai.bot.keyboards.admin import (
    admin_back_keyboard,
    admin_overview_keyboard,
    admin_transcript_keyboard,
    admin_user_detail_keyboard,
    admin_users_keyboard,
)
from diplomat_ai.config import get_logger, settings
from diplomat_ai.core.services.admin_service import AdminService
from diplomat_ai.core.services.scenario_loader import get_scenario
from diplomat_ai.core.utils import split_for_telegram, truncate_for_telegram

router = Router(name="admin")
logger = get_logger(__name__)

_ROLE_LABEL = {
    "sales_manager": "Менеджер по продажам",
    "entrepreneur": "Предприниматель",
    "freelancer": "Фрилансер",
    "hr": "HR-специалист",
    "other": "Другое",
}

_PROVIDER_MODEL = {
    "openai": settings.openai_model,
    "anthropic": settings.anthropic_model,
    "gemini": settings.gemini_model,
    "groq": settings.groq_model,
}

# Approximate USD per 1M tokens (input+output blended). Used only for the
# admin dashboard cost estimate — not a billing source of truth.
_PROVIDER_PRICE_PER_1M = {
    "openai": 1.0,        # gpt-4o-mini ≈ $0.15/$0.60 in/out, blended ≈ $1
    "anthropic": 6.0,     # Sonnet 4 ≈ $3/$15
    "gemini": 0.4,        # Flash 2 ≈ $0.075/$0.30
    "groq": 0.0,          # free tier
}

# Groq free tier cap
_GROQ_DAILY_TOKEN_BUDGET = 100_000


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def _estimate_cost_usd(total_tokens: int) -> float:
    rate = _PROVIDER_PRICE_PER_1M.get(settings.llm_provider, 0.0)
    return total_tokens * rate / 1_000_000


def _scenario_name(scenario_id: str) -> str:
    try:
        return get_scenario(scenario_id).name
    except KeyError:
        return scenario_id


def _fmt_score(score: float | None) -> str:
    return f"{score:.2f}" if score is not None else "—"


def _fmt_date(dt) -> str:
    return dt.strftime("%d.%m.%Y") if dt else "—"


def _fmt_datetime(dt) -> str:
    return dt.strftime("%d.%m.%Y %H:%M") if dt else "—"


def _status_emoji(status: str) -> str:
    return {"completed": "✅", "abandoned": "🚪", "in_progress": "🏃"}.get(status, "•")


def _format_overview(o: dict) -> str:
    dc = o["dialog_counts"]
    tc = o["today_counts"]
    avg = _fmt_score(o["avg_score_overall"])

    roles_str = ""
    if o["roles"]:
        parts = [f"{_ROLE_LABEL.get(r, r)}: {n}" for r, n in o["roles"].items()]
        roles_str = "\n   " + " · ".join(parts)

    streaks_str = ""
    if o["top_streaks"]:
        items = [f"{u['name']} ({u['streak']}🔥)" for u in o["top_streaks"]]
        streaks_str = "\n🔥 <b>Топ стрики:</b> " + " · ".join(items)

    completion_pct = o["completion_rate"]

    tt = o["tokens_today"]["total"]
    tot = o["tokens_total"]["total"]
    tokens_block = (
        f"\n\n🪙 <b>Токены (LLM):</b>\n"
        f"   Сегодня: {_fmt_tokens(tt)} (вход {_fmt_tokens(o['tokens_today']['prompt_tokens'])} · выход {_fmt_tokens(o['tokens_today']['completion_tokens'])})\n"
        f"   Всего: {_fmt_tokens(tot)}"
    )
    if settings.llm_provider == "groq":
        pct = (tt / _GROQ_DAILY_TOKEN_BUDGET * 100) if _GROQ_DAILY_TOKEN_BUDGET else 0
        warn = " ⚠️" if pct >= 80 else ""
        tokens_block += f"\n   Groq дневной лимит: {pct:.0f}% от {_fmt_tokens(_GROQ_DAILY_TOKEN_BUDGET)}{warn}"
    else:
        cost = _estimate_cost_usd(tot)
        if cost > 0:
            tokens_block += f"\n   Оценка стоимости: ≈ ${cost:.3f}"

    return (
        f"🔧 <b>Админ-панель ДипломатAI</b>\n\n"
        f"👥 <b>Пользователей:</b> {o['total_users']}{roles_str}\n"
        f"   📈 Активных за 7д: {o['active_7d']}\n"
        f"   📈 Активных за 30д: {o['active_30d']}\n"
        f"   ✨ Новых сегодня: {o['new_today']}\n\n"
        f"💬 <b>Диалогов:</b> {o['total_dialogs']}\n"
        f"   ✅ Завершено: {dc.get('completed', 0)} ({completion_pct:.0f}%)\n"
        f"   🏃 В процессе: {dc.get('in_progress', 0)}\n"
        f"   🚪 Брошено: {dc.get('abandoned', 0)}\n"
        f"   📅 Сегодня: {o['today_total']} (✅ {tc.get('completed', 0)} · 🚪 {tc.get('abandoned', 0)} · 🏃 {tc.get('in_progress', 0)})\n\n"
        f"⭐ <b>Средняя оценка:</b> {avg}/10"
        f"{streaks_str}"
        f"{tokens_block}\n\n"
        f"⚙️ <b>LLM:</b> {settings.llm_provider} · {_PROVIDER_MODEL.get(settings.llm_provider, '?')}\n"
        f"🎤 <b>TTS:</b> {'OpenAI tts-1' if settings.openai_tts_api_key else 'отключён'}"
    )


def _format_users_page(p: dict) -> str:
    if not p["users"]:
        return "📭 Нет пользователей."

    lines = [f"👥 <b>Пользователи</b> · стр. {p['page'] + 1}/{p['total_pages']} · всего: {p['total']}\n"]
    for i, u in enumerate(p["users"], start=p["page"] * 10 + 1):
        avg = _fmt_score(u["average_score"])
        streak = f" · 🔥{u['streak']}" if u["streak"] else ""
        username = f" @{u['username']}" if u["username"] else ""
        last = _fmt_date(u["last_activity"])
        lines.append(
            f"<b>{i}.</b> {u['name']}{username}\n"
            f"   💬 {u['dialogs_count']} · ⭐ {avg}{streak} · 🕐 {last}"
        )
    return "\n".join(lines)


def _format_user_detail(d: dict) -> str:
    sc_lines = []
    for sb in d["scenario_breakdown"]:
        avg = _fmt_score(sb["avg_score"])
        sc_lines.append(f"   • {_scenario_name(sb['scenario_id'])}: {sb['total']} (avg {avg})")
    sc_block = "\n".join(sc_lines) if sc_lines else "   —"

    rec_lines = []
    for rd in d["recent_dialogs"]:
        emoji = _status_emoji(rd["status"])
        score = f" · {rd['score']:.1f}" if rd["score"] is not None else ""
        rec_lines.append(
            f"   {emoji} {_fmt_datetime(rd['started_at'])} · {_scenario_name(rd['scenario_id'])}{score} · {rd['messages_count']} сообщ."
        )
    rec_block = "\n".join(rec_lines) if rec_lines else "   —"

    sc = d["status_counts"]
    avg = _fmt_score(d["average_score"])
    streak = f"🔥 {d['streak']} дней" if d["streak"] else "—"
    username = f" (@{d['username']})" if d["username"] else ""

    tk = d.get("tokens", {"prompt_tokens": 0, "completion_tokens": 0, "total": 0})
    cost = _estimate_cost_usd(tk["total"])
    cost_str = f" · ≈ ${cost:.3f}" if cost > 0 else ""
    tokens_line = (
        f"   🪙 Токены: {_fmt_tokens(tk['total'])} "
        f"(in {_fmt_tokens(tk['prompt_tokens'])} · out {_fmt_tokens(tk['completion_tokens'])}){cost_str}"
    )

    premium_until = d.get("premium_until")
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    if premium_until and premium_until > now:
        premium_line = f"\n   💎 Premium до: {_fmt_datetime(premium_until)}"
    else:
        premium_line = ""

    referral_line = ""
    if d.get("referral_count"):
        referral_line = f"\n   🔗 Рефералов: {d['referral_count']}"
    if d.get("referred_by"):
        referral_line += f" · пришёл по реф. от <code>{d['referred_by']}</code>"

    return (
        f"👤 <b>{d['name']}</b>{username}\n"
        f"<code>ID: {d['id']}</code>\n"
        f"🏷️ Роль: {_ROLE_LABEL.get(d['role'], d['role'])}\n"
        f"📅 Регистрация: {_fmt_date(d['created_at'])}\n"
        f"🕐 Последняя активность: {_fmt_date(d['last_activity'])}\n\n"
        f"📊 <b>Статистика</b>\n"
        f"   💬 Диалогов: {d['dialogs_count']} (✅ {sc.get('completed', 0)} · 🚪 {sc.get('abandoned', 0)} · 🏃 {sc.get('in_progress', 0)})\n"
        f"   ⭐ Средняя оценка: {avg}/10\n"
        f"   🔥 Стрик: {streak}"
        f"{premium_line}"
        f"{referral_line}\n"
        f"{tokens_line}\n\n"
        f"🎬 <b>По сценариям:</b>\n{sc_block}\n\n"
        f"📋 <b>Последние диалоги:</b>\n{rec_block}"
    )


def _format_scenarios(scenarios: list[dict]) -> str:
    if not scenarios:
        return "📭 Ещё нет данных по сценариям."

    sorted_sc = sorted(scenarios, key=lambda x: -x["total"])
    lines = ["🎬 <b>Статистика по сценариям</b>\n"]
    for s in sorted_sc:
        completion = (s["completed"] / s["total"] * 100) if s["total"] else 0.0
        avg = _fmt_score(s["avg_score"])
        lines.append(
            f"<b>{_scenario_name(s['scenario_id'])}</b>\n"
            f"   Запусков: {s['total']} · Завершено: {s['completed']} ({completion:.0f}%) · Avg: {avg}/10"
        )
    return "\n\n".join(lines)


def _format_funnel(data: dict) -> str:
    f = data["funnel"]
    c = data["cohort"]
    registered = f["registered"] or 1  # avoid div-by-zero

    def pct(n: int) -> str:
        return f"{n * 100 / registered:.1f}%" if registered else "0%"

    activated_pct = pct(f["activated"])
    completed_pct = pct(f["completed_first"])
    returned_pct = pct(f["returned"])
    habitual_pct = pct(f["habitual"])

    cohort_block = ""
    if c["cohort_size"]:
        cohort_block = (
            f"\n\n📅 <b>Когорта последних 30 дней</b> ({c['cohort_size']} юзеров)\n"
            f"   D1 retention: {c['d1']['count']} ({c['d1']['pct']:.1f}%)\n"
            f"   D7 retention: {c['d7']['count']} ({c['d7']['pct']:.1f}%)\n"
            f"   D30 retention: {c['d30']['count']} ({c['d30']['pct']:.1f}%)"
        )
    else:
        cohort_block = "\n\n📅 Когорта последних 30 дней: пусто"

    paid_pct = pct(f.get("paid", 0))

    return (
        f"📈 <b>Воронка активации</b>\n\n"
        f"1️⃣ <b>Зарегистрировались:</b> {f['registered']} (100%)\n"
        f"2️⃣ <b>Начали диалог:</b> {f['activated']} ({activated_pct})\n"
        f"3️⃣ <b>Завершили первый:</b> {f['completed_first']} ({completed_pct})\n"
        f"4️⃣ <b>Вернулись на 2-й день:</b> {f['returned']} ({returned_pct})\n"
        f"5️⃣ <b>Стали постоянными (3+ диалога):</b> {f['habitual']} ({habitual_pct})\n"
        f"6️⃣ <b>Оплатили Premium:</b> {f.get('paid', 0)} ({paid_pct})"
        f"{cohort_block}\n\n"
        f"<i>Узкое горло — там где самый большой провал между шагами. "
        f"Сейчас в первую очередь смотри 1→2 (онбординг) и 3→4 (повод вернуться).</i>"
    )


def _format_transcript(t: dict) -> str:
    """Render full dialog transcript (header + replies + brief feedback summary)."""
    score = f"{t['score']:.1f}/10" if t.get("score") is not None else "—"
    status_emoji = _status_emoji(t["status"])
    duration = ""
    if t.get("finished_at"):
        delta = t["finished_at"] - t["started_at"]
        mins = int(delta.total_seconds() // 60)
        duration = f" · ⏱ {mins} мин"
    tokens = t["prompt_tokens"] + t["completion_tokens"]
    tokens_line = f" · 🪙 {_fmt_tokens(tokens)}" if tokens else ""

    header = (
        f"📋 <b>Диалог</b>\n\n"
        f"👤 {html.escape(t['user_name'])} (<code>{t['user_id']}</code>)\n"
        f"🎬 {_scenario_name(t['scenario_id'])}\n"
        f"📅 {_fmt_datetime(t['started_at'])}{duration}\n"
        f"{status_emoji} Статус: {t['status']} · ⭐ {score}{tokens_line}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
    )

    body_parts: list[str] = []
    for m in t["messages"]:
        who = "👤 <b>Пользователь</b>" if m["role"] == "user" else "🤖 <b>AI</b>"
        time_str = m["created_at"].strftime("%H:%M:%S")
        content = html.escape(m["content"])
        body_parts.append(f"{who} <i>({time_str})</i>\n{content}")
    body = "\n\n".join(body_parts) if body_parts else "<i>Нет сообщений</i>"

    fb = t.get("feedback_json")
    fb_block = ""
    if fb:
        comment = html.escape(fb.get("overall_comment", ""))[:200]
        fb_block = f"\n\n━━━━━━━━━━━━━━━━━━\n💬 <i>{comment}</i>"

    return header + body + fb_block


def _format_today(t: dict) -> str:
    tc = t["today_counts"]
    avg = _fmt_score(t["avg_score_today"])

    users_block = ""
    if t["new_users"]:
        lines = [f"   • {u['name']} в {u['created_at'].strftime('%H:%M')}" for u in t["new_users"]]
        users_block = "\n" + "\n".join(lines)

    tokens = t.get("tokens_today", {"prompt_tokens": 0, "completion_tokens": 0, "total": 0})
    tokens_line = (
        f"\n\n🪙 <b>Токены сегодня:</b> {_fmt_tokens(tokens['total'])} "
        f"(in {_fmt_tokens(tokens['prompt_tokens'])} · out {_fmt_tokens(tokens['completion_tokens'])})"
    )
    if settings.llm_provider == "groq" and tokens["total"]:
        pct = tokens["total"] / _GROQ_DAILY_TOKEN_BUDGET * 100
        warn = " ⚠️" if pct >= 80 else ""
        tokens_line += f"\n   {pct:.0f}% дневного лимита Groq{warn}"

    return (
        f"📅 <b>Активность сегодня</b>\n\n"
        f"✨ <b>Новых пользователей:</b> {len(t['new_users'])}{users_block}\n\n"
        f"💬 <b>Диалогов:</b> {t['today_total']}\n"
        f"   ✅ Завершено: {tc.get('completed', 0)}\n"
        f"   🏃 В процессе: {tc.get('in_progress', 0)}\n"
        f"   🚪 Брошено: {tc.get('abandoned', 0)}\n\n"
        f"⭐ <b>Средняя оценка сегодня:</b> {avg}/10"
        f"{tokens_line}"
    )


# ------------------------ Handlers ------------------------

@router.message(Command("admin"), AdminFilter())
async def cmd_admin(message: Message, admin_service: AdminService) -> None:
    overview = await admin_service.overview()
    await message.answer(
        _format_overview(overview),
        parse_mode=ParseMode.HTML,
        reply_markup=admin_overview_keyboard(),
    )


async def _safe_edit(callback: CallbackQuery, text: str, markup) -> None:
    try:
        await callback.message.edit_text(  # type: ignore[union-attr]
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    except TelegramBadRequest:
        await callback.message.answer(  # type: ignore[union-attr]
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )


@router.callback_query(AdminFilter(), F.data == "admin:overview")
async def cb_overview(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    overview = await admin_service.overview()
    await _safe_edit(callback, _format_overview(overview), admin_overview_keyboard())


@router.callback_query(AdminFilter(), F.data == "admin:funnel")
async def cb_funnel(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    data = await admin_service.funnel()
    await _safe_edit(callback, _format_funnel(data), admin_back_keyboard())


@router.callback_query(AdminFilter(), F.data == "admin:scenarios")
async def cb_scenarios(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    scenarios = await admin_service.scenarios()
    await _safe_edit(callback, _format_scenarios(scenarios), admin_back_keyboard())


@router.callback_query(AdminFilter(), F.data == "admin:today")
async def cb_today(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    today = await admin_service.today()
    await _safe_edit(callback, _format_today(today), admin_back_keyboard())


@router.callback_query(AdminFilter(), F.data.startswith("admin:users:"))
async def cb_users(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    try:
        page = int(callback.data.split(":")[2])  # type: ignore[union-attr]
    except (ValueError, IndexError):
        page = 0
    page = max(0, page)
    p = await admin_service.users_page(page)
    user_ids = [u["id"] for u in p["users"]]
    await _safe_edit(
        callback,
        _format_users_page(p),
        admin_users_keyboard(p["page"], p["total_pages"], user_ids),
    )


@router.callback_query(AdminFilter(), F.data.startswith("admin:user:"))
async def cb_user_detail(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    try:
        user_id = int(callback.data.split(":")[2])  # type: ignore[union-attr]
    except (ValueError, IndexError):
        await callback.answer("Неверный ID.", show_alert=True)
        return
    detail = await admin_service.user_detail(user_id)
    if detail is None:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return
    await _safe_edit(
        callback,
        _format_user_detail(detail),
        admin_user_detail_keyboard(0, recent_dialogs=detail.get("recent_dialogs")),
    )


@router.callback_query(AdminFilter(), F.data.startswith("admin:dialog:"))
async def cb_dialog_transcript(callback: CallbackQuery, admin_service: AdminService) -> None:
    await callback.answer()
    try:
        dialog_id = uuid.UUID(callback.data.split(":", 2)[2])  # type: ignore[union-attr]
    except (ValueError, IndexError):
        await callback.answer("Неверный ID диалога.", show_alert=True)
        return
    transcript = await admin_service.dialog_transcript(dialog_id)
    if transcript is None:
        await callback.answer("Диалог не найден.", show_alert=True)
        return

    text = _format_transcript(transcript)
    user_id = transcript["user_id"]

    # Telegram caps at 4096 chars; long transcripts are split into multiple messages.
    chunks = split_for_telegram(text)
    if len(chunks) == 1:
        await _safe_edit(callback, chunks[0], admin_transcript_keyboard(user_id))
        return

    await _safe_edit(callback, truncate_for_telegram(chunks[0]), None)
    bot = callback.bot
    chat_id = callback.message.chat.id  # type: ignore[union-attr]
    for i, part in enumerate(chunks[1:]):
        is_last = i == len(chunks) - 2
        await bot.send_message(
            chat_id=chat_id,
            text=truncate_for_telegram(part),
            parse_mode=ParseMode.HTML,
            reply_markup=admin_transcript_keyboard(user_id) if is_last else None,
        )


@router.callback_query(AdminFilter(), F.data == "admin:noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()
