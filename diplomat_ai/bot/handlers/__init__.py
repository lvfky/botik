from aiogram import Router

from diplomat_ai.bot.handlers import (
    admin,
    billing,
    dialog,
    feedback,
    profile,
    scenario,
    start,
)


def create_main_router() -> Router:
    """Assemble all handler routers into one root router."""
    root = Router(name="root")
    root.include_router(admin.router)
    root.include_router(billing.router)
    root.include_router(start.router)
    root.include_router(scenario.router)
    root.include_router(dialog.router)
    root.include_router(feedback.router)
    root.include_router(profile.router)
    return root
