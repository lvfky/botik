import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from diplomat_ai.bot.handlers import create_main_router
from diplomat_ai.bot.middlewares import (
    AuthMiddleware,
    ErrorHandlerMiddleware,
    RateLimitMiddleware,
)
from diplomat_ai.config import get_logger, settings, setup_logging
from diplomat_ai.core.services import (
    AdminService,
    BillingService,
    DialogService,
    FeedbackService,
    ReminderService,
    UserService,
)
from diplomat_ai.infrastructure.cache import RedisCache
from diplomat_ai.infrastructure.database.session import async_session_factory, engine
from diplomat_ai.infrastructure.llm import create_llm_provider

logger = get_logger(__name__)


async def _build_storage(cache: RedisCache):
    """Use RedisStorage if Redis is reachable, else fall back to MemoryStorage."""
    if await cache.ping():
        try:
            from aiogram.fsm.storage.redis import RedisStorage
            storage = RedisStorage.from_url(settings.redis_url)
            logger.info("fsm_storage", backend="redis")
            return storage
        except Exception as exc:
            logger.warning("redis_storage_init_failed", error=str(exc))

    logger.warning("fsm_storage", backend="memory", reason="redis_unavailable")
    return MemoryStorage()


async def _check_db(session_factory) -> None:
    """Verify database connectivity at startup."""
    from sqlalchemy import text
    async with session_factory() as session:
        await session.execute(text("SELECT 1"))
    logger.info("database_connection", status="ok")


async def _run_migrations() -> None:
    """Run alembic upgrade head before the bot serves traffic.

    Uses a subprocess instead of in-process alembic.command.upgrade because
    the latter intermittently deadlocks when invoked from inside the bot's
    asyncio event loop (via to_thread). A clean subprocess avoids that.
    """
    proc = await asyncio.create_subprocess_exec(
        "alembic", "upgrade", "head",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("alembic upgrade head timed out after 60s")

    if proc.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed (rc={proc.returncode}): "
            f"{stderr.decode(errors='replace')[:500]}"
        )
    logger.info("migrations_applied", target="head", output=stdout.decode(errors='replace').strip()[:200])


async def _cleanup_loop(dialog_service: DialogService) -> None:
    """Periodically abandon dialogs left in_progress past the stale threshold."""
    interval = settings.cleanup_interval_minutes * 60
    while True:
        try:
            await dialog_service.cleanup_stale_dialogs(settings.stale_dialog_hours)
        except Exception as exc:
            logger.warning("cleanup_loop_iteration_failed", error=str(exc))
        await asyncio.sleep(interval)


async def _reminders_loop(bot: Bot, reminder_service: ReminderService) -> None:
    """Wake up every hour, fire reminders if it's the configured UTC hour."""
    from datetime import datetime, timezone

    last_fired_date = None
    while True:
        try:
            now = datetime.now(timezone.utc)
            if now.hour == settings.reminder_hour_utc and last_fired_date != now.date():
                logger.info("reminders_window_hit", hour_utc=now.hour)
                await reminder_service.send_due_reminders(bot)
                last_fired_date = now.date()
        except Exception as exc:
            logger.warning("reminders_loop_iteration_failed", error=str(exc))
        await asyncio.sleep(60 * 30)  # check twice an hour, hits the window cleanly


async def _daily_digest_loop(bot: Bot, admin_service) -> None:
    """Send a daily digest to admin at settings.daily_digest_hour_utc (UTC), once per day."""
    from datetime import datetime, timezone

    last_fired_date = None
    while True:
        try:
            now = datetime.now(timezone.utc)
            if now.hour == settings.daily_digest_hour_utc and last_fired_date != now.date():
                logger.info("daily_digest_window_hit", hour_utc=now.hour)
                if settings.admin_telegram_id:
                    digest = await admin_service.daily_digest()
                    text = _format_digest(digest, now)
                    await bot.send_message(settings.admin_telegram_id, text, parse_mode="HTML")
                    logger.info("daily_digest_sent")
                last_fired_date = now.date()
        except Exception as exc:
            logger.warning("daily_digest_loop_iteration_failed", error=str(exc))
        await asyncio.sleep(60 * 30)


def _format_digest(d: dict, now) -> str:
    from diplomat_ai.config import settings as s
    f = d["funnel"]
    tokens = d["tokens_today"]
    total_tok = tokens.get("total", 0)

    def fmt_tok(n: int) -> str:
        if n >= 1_000_000:
            return f"{n / 1_000_000:.2f}M"
        if n >= 1_000:
            return f"{n / 1_000:.1f}k"
        return str(n)

    paid_line = f"\n💎 <b>Premium-пользователей:</b> {d['premium_users']}"
    paid_pct = f"{d['premium_users'] * 100 / f['registered']:.1f}%" if f["registered"] else "0%"
    conversion_line = f" (конверсия {paid_pct} от регистраций)"

    avg = f"{d['avg_score_today']:.1f}/10" if d.get("avg_score_today") is not None else "—"

    return (
        f"📊 <b>Дневной дайджест ДипломатAI</b> · {now.strftime('%d.%m.%Y')}\n\n"
        f"👥 <b>Пользователей всего:</b> {f['registered']}\n"
        f"   ✨ Новых сегодня: {d['new_today']}\n"
        f"   📈 Активных за 7д: {d['active_7d']}\n"
        f"{paid_line}{conversion_line}\n\n"
        f"💬 <b>Диалогов сегодня:</b> {d['today_dialogs_total']}\n"
        f"   ✅ Завершено: {d['today_completed']}\n"
        f"   ⭐ Средняя оценка: {avg}\n\n"
        f"🪙 <b>Токены сегодня:</b> {fmt_tok(total_tok)}\n\n"
        f"🔘 Воронка: "
        f"{f['registered']} → {f['activated']} → {f['completed_first']} → {f['habitual']} → {f.get('paid', 0)}"
    )


async def main() -> None:
    setup_logging(level="INFO")

    _model_map = {
        "openai": settings.openai_model,
        "anthropic": settings.anthropic_model,
        "gemini": settings.gemini_model,
        "groq": settings.groq_model,
    }
    logger.info(
        "starting_diplomat_ai",
        llm_provider=settings.llm_provider,
        model=_model_map.get(settings.llm_provider, "unknown"),
    )

    # --- Infrastructure ---
    cache = RedisCache()
    llm = create_llm_provider()

    try:
        await _check_db(async_session_factory)
    except Exception as exc:
        logger.error("database_unavailable", error=str(exc))
        raise SystemExit(1) from exc

    try:
        await _run_migrations()
    except Exception as exc:
        logger.error("migrations_failed", error=str(exc))
        raise SystemExit(1) from exc

    # --- Services ---
    user_service = UserService(async_session_factory)
    dialog_service = DialogService(async_session_factory, llm)
    feedback_service = FeedbackService(async_session_factory, llm)
    admin_service = AdminService(async_session_factory)
    billing_service = BillingService(async_session_factory)
    reminder_service = ReminderService(async_session_factory)

    # --- Telegram ---
    storage = await _build_storage(cache)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=storage)

    # --- Dependency injection via workflow_data ---
    dp["user_service"] = user_service
    dp["dialog_service"] = dialog_service
    dp["feedback_service"] = feedback_service
    dp["admin_service"] = admin_service
    dp["billing_service"] = billing_service
    dp["reminder_service"] = reminder_service

    # --- Middlewares (first registered = outermost) ---
    dp.update.outer_middleware(ErrorHandlerMiddleware())
    dp.update.outer_middleware(RateLimitMiddleware(cache))
    dp.update.outer_middleware(AuthMiddleware())

    # --- Routers ---
    dp.include_router(create_main_router())

    health_runner, _ = await _run_health_server()

    # Run cleanup once at startup, then schedule periodic loop
    try:
        cleaned = await dialog_service.cleanup_stale_dialogs(settings.stale_dialog_hours)
        logger.info("startup_cleanup_done", cleaned=cleaned)
    except Exception as exc:
        logger.warning("startup_cleanup_failed", error=str(exc))
    cleanup_task = asyncio.create_task(_cleanup_loop(dialog_service))
    reminders_task = asyncio.create_task(_reminders_loop(bot, reminder_service))
    digest_task = asyncio.create_task(_daily_digest_loop(bot, admin_service))

    await _notify_admin(bot, f"✅ ДипломатAI запущен\nПровайдер: {settings.llm_provider}")

    try:
        if settings.webhook_url:
            await _run_webhook(bot, dp, cache, storage)
        else:
            logger.info("bot_ready", mode="polling")
            try:
                await dp.start_polling(
                    bot,
                    allowed_updates=dp.resolve_used_update_types(),
                    drop_pending_updates=True,
                )
            finally:
                await _shutdown(bot, cache, storage)
    except Exception as exc:
        logger.critical("bot_crashed", error=str(exc))
        await _notify_admin(bot, f"❌ ДипломатAI упал!\nОшибка: {exc}")
        raise
    finally:
        for task in (cleanup_task, reminders_task, digest_task):
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        await health_runner.cleanup()


async def _notify_admin(bot: Bot, text: str) -> None:
    if not settings.admin_telegram_id:
        return
    try:
        await bot.send_message(settings.admin_telegram_id, text)
    except Exception as exc:
        logger.warning("admin_notify_failed", error=str(exc))


async def _run_health_server() -> tuple:
    """Run a minimal HTTP health check on /health (always, regardless of mode)."""
    from aiohttp import web

    async def health(_request):
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=settings.health_port)
    await site.start()
    logger.info("health_server_started", port=settings.health_port)
    return runner, site


async def _run_webhook(bot: Bot, dp: Dispatcher, cache: RedisCache, storage) -> None:
    from aiohttp import web
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

    webhook_path = f"/webhook/{settings.bot_token}"
    full_url = settings.webhook_url.rstrip("/") + webhook_path

    app = web.Application()
    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=settings.webhook_secret or None,
    ).register(app, path=webhook_path)
    setup_application(app, dp, bot=bot)

    await bot.set_webhook(
        url=full_url,
        secret_token=settings.webhook_secret or None,
        drop_pending_updates=True,
    )
    logger.info("bot_ready", mode="webhook", url=full_url, port=settings.webhook_port)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=settings.webhook_port)
    await site.start()

    try:
        await asyncio.Event().wait()
    finally:
        await bot.delete_webhook()
        await runner.cleanup()
        await _shutdown(bot, cache, storage)


async def _shutdown(bot: Bot, cache: RedisCache, storage) -> None:
    logger.info("shutdown_initiated")
    try:
        await bot.session.close()
    except Exception:
        pass
    try:
        await cache.close()
    except Exception:
        pass
    try:
        await engine.dispose()
    except Exception:
        pass
    try:
        if hasattr(storage, "close"):
            await storage.close()
    except Exception:
        pass
    logger.info("shutdown_complete")


if __name__ == "__main__":
    # Suppress asyncio cancel noise on Ctrl+C
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.getLogger(__name__).info("bot stopped")
