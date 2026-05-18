from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def admin_overview_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👥 Пользователи", callback_data="admin:users:0"),
                InlineKeyboardButton(text="🎬 Сценарии", callback_data="admin:scenarios"),
            ],
            [
                InlineKeyboardButton(text="📅 Сегодня", callback_data="admin:today"),
                InlineKeyboardButton(text="📈 Воронка", callback_data="admin:funnel"),
            ],
            [InlineKeyboardButton(text="↻ Обновить", callback_data="admin:overview")],
        ]
    )


def admin_users_keyboard(
    page: int,
    total_pages: int,
    user_ids_on_page: list[int],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    # One row per user — clickable to detail
    for i, uid in enumerate(user_ids_on_page, start=1):
        rows.append([
            InlineKeyboardButton(
                text=f"#{(page * 10) + i} → детали",
                callback_data=f"admin:user:{uid}",
            )
        ])

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀", callback_data=f"admin:users:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="admin:noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton(text="▶", callback_data=f"admin:users:{page + 1}"))
    rows.append(nav)

    rows.append([InlineKeyboardButton(text="⬅ В админку", callback_data="admin:overview")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅ В админку", callback_data="admin:overview")],
        ]
    )


def admin_user_detail_keyboard(
    page_back: int = 0,
    recent_dialogs: list[dict] | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if recent_dialogs:
        for i, d in enumerate(recent_dialogs[:5], start=1):
            score = f" · {d['score']:.1f}" if d.get("score") is not None else ""
            label = f"📋 #{i} {d['started_at'].strftime('%d.%m %H:%M')}{score}"
            rows.append([
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"admin:dialog:{d['id']}",
                )
            ])

    rows.append([
        InlineKeyboardButton(text="⬅ К списку", callback_data=f"admin:users:{page_back}"),
        InlineKeyboardButton(text="🏠 Главная", callback_data="admin:overview"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_transcript_keyboard(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅ К пользователю", callback_data=f"admin:user:{user_id}"),
                InlineKeyboardButton(text="🏠 Главная", callback_data="admin:overview"),
            ],
        ]
    )
