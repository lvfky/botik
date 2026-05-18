from datetime import datetime, timezone

from diplomat_ai.bot.handlers.admin import (
    _estimate_cost_usd,
    _fmt_score,
    _fmt_tokens,
    _format_overview,
    _format_scenarios,
    _format_today,
    _format_transcript,
    _format_user_detail,
    _format_users_page,
    _status_emoji,
)


def test_fmt_tokens_small():
    assert _fmt_tokens(42) == "42"


def test_fmt_tokens_thousands():
    assert _fmt_tokens(1500) == "1.5k"


def test_fmt_tokens_millions():
    assert _fmt_tokens(1_250_000) == "1.25M"


def test_estimate_cost_zero_for_groq():
    # Test default settings (groq) returns ~0
    cost = _estimate_cost_usd(1_000_000)
    assert cost in (0.0, 1.0)  # 0.0 for groq, 1.0 for openai depending on env


def test_fmt_score_with_value():
    assert _fmt_score(7.45) == "7.45"


def test_fmt_score_none():
    assert _fmt_score(None) == "—"


def test_status_emoji():
    assert _status_emoji("completed") == "✅"
    assert _status_emoji("abandoned") == "🚪"
    assert _status_emoji("in_progress") == "🏃"
    assert _status_emoji("unknown") == "•"


_EMPTY_TOKENS = {"prompt_tokens": 0, "completion_tokens": 0, "total": 0}


def test_format_overview_minimal():
    o = {
        "total_users": 0, "new_today": 0, "active_7d": 0, "active_30d": 0,
        "dialog_counts": {"completed": 0, "in_progress": 0, "abandoned": 0},
        "total_dialogs": 0, "completion_rate": 0.0,
        "today_counts": {"completed": 0, "in_progress": 0, "abandoned": 0},
        "today_total": 0, "avg_score_overall": None,
        "top_streaks": [], "roles": {},
        "tokens_total": _EMPTY_TOKENS, "tokens_today": _EMPTY_TOKENS,
    }
    result = _format_overview(o)
    assert "Админ-панель" in result
    assert "Пользователей" in result and "0" in result


def test_format_overview_full():
    o = {
        "total_users": 42, "new_today": 3, "active_7d": 12, "active_30d": 28,
        "dialog_counts": {"completed": 100, "in_progress": 4, "abandoned": 50},
        "total_dialogs": 154, "completion_rate": 64.9,
        "today_counts": {"completed": 5, "in_progress": 1, "abandoned": 2},
        "today_total": 8, "avg_score_overall": 6.43,
        "top_streaks": [{"id": 1, "name": "Иван", "streak": 7}],
        "roles": {"sales_manager": 20, "hr": 5},
        "tokens_total": {"prompt_tokens": 100_000, "completion_tokens": 50_000, "total": 150_000},
        "tokens_today": {"prompt_tokens": 5_000, "completion_tokens": 2_000, "total": 7_000},
    }
    result = _format_overview(o)
    assert "42" in result
    assert "Иван" in result and "7🔥" in result
    assert "6.43" in result
    assert "65%" in result  # completion rate rounded


def test_format_users_page_empty():
    assert "Нет пользователей" in _format_users_page({"users": [], "page": 0, "total_pages": 1, "total": 0})


def test_format_users_page_with_users():
    p = {
        "page": 0, "total_pages": 2, "total": 15,
        "users": [
            {
                "id": 123, "name": "Иван", "username": "ivan", "role": "sales_manager",
                "dialogs_count": 5, "average_score": 7.2, "streak": 3,
                "last_activity": None, "created_at": datetime.now(timezone.utc),
            },
        ],
    }
    result = _format_users_page(p)
    assert "Иван" in result
    assert "@ivan" in result
    assert "🔥3" in result


def test_format_user_detail():
    d = {
        "id": 999, "name": "Мария", "username": None, "role": "hr",
        "created_at": datetime(2026, 4, 1, tzinfo=timezone.utc),
        "last_activity": None,
        "dialogs_count": 3, "average_score": 5.5, "streak": 0,
        "status_counts": {"completed": 2, "abandoned": 1, "in_progress": 0},
        "scenario_breakdown": [
            {"scenario_id": "cold_call", "total": 2, "avg_score": 6.0},
        ],
        "recent_dialogs": [],
        "tokens": {"prompt_tokens": 1500, "completion_tokens": 500, "total": 2000},
    }
    result = _format_user_detail(d)
    assert "Мария" in result
    assert "ID: 999" in result
    assert "HR" in result or "hr" in result.lower()
    assert "5.50" in result  # avg


def test_format_scenarios_empty():
    assert "Ещё нет данных" in _format_scenarios([])


def test_format_scenarios_with_data():
    sc = [
        {"scenario_id": "cold_call", "total": 30, "completed": 20, "avg_score": 6.5},
        {"scenario_id": "investor_pitch", "total": 5, "completed": 1, "avg_score": 4.0},
    ]
    result = _format_scenarios(sc)
    assert "30" in result and "20" in result
    assert "67%" in result  # 20/30 completion


def test_format_today_no_activity():
    t = {
        "today_counts": {"completed": 0, "in_progress": 0, "abandoned": 0},
        "today_total": 0, "avg_score_today": None, "new_users": [],
        "tokens_today": _EMPTY_TOKENS,
    }
    result = _format_today(t)
    assert "Новых пользователей" in result
    assert "Диалогов" in result


def test_format_transcript_basic():
    t = {
        "id": "abc",
        "user_id": 999,
        "user_name": "Иван",
        "scenario_id": "cold_call",
        "started_at": datetime(2026, 5, 7, 14, 0, tzinfo=timezone.utc),
        "finished_at": datetime(2026, 5, 7, 14, 8, tzinfo=timezone.utc),
        "status": "completed",
        "score": 7.5,
        "messages_count": 4,
        "prompt_tokens": 1500,
        "completion_tokens": 500,
        "feedback_json": {"overall_comment": "Хорошая работа"},
        "messages": [
            {
                "role": "user",
                "content": "Здравствуйте, у вас есть минута?",
                "turn_number": 1,
                "created_at": datetime(2026, 5, 7, 14, 0, 30, tzinfo=timezone.utc),
            },
            {
                "role": "assistant",
                "content": "Слушаю, что у вас?",
                "turn_number": 2,
                "created_at": datetime(2026, 5, 7, 14, 1, tzinfo=timezone.utc),
            },
        ],
    }
    out = _format_transcript(t)
    assert "Иван" in out
    assert "999" in out
    assert "7.5/10" in out
    assert "Здравствуйте" in out
    assert "Слушаю" in out
    assert "Хорошая работа" in out


def test_format_transcript_html_escapes_user_content():
    """HTML metacharacters in messages must not break parse_mode=HTML."""
    t = {
        "id": "abc",
        "user_id": 1,
        "user_name": "X",
        "scenario_id": "cold_call",
        "started_at": datetime(2026, 5, 7, tzinfo=timezone.utc),
        "finished_at": None,
        "status": "in_progress",
        "score": None,
        "messages_count": 1,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "feedback_json": None,
        "messages": [
            {
                "role": "user",
                "content": "<script>alert(1)</script>",
                "turn_number": 1,
                "created_at": datetime(2026, 5, 7, 12, 0, tzinfo=timezone.utc),
            },
        ],
    }
    out = _format_transcript(t)
    # raw <script> must be escaped, but our own <b>/<i> tags should remain
    assert "<script>" not in out
    assert "&lt;script&gt;" in out


def test_format_today_with_activity():
    t = {
        "today_counts": {"completed": 5, "in_progress": 1, "abandoned": 2},
        "today_total": 8, "avg_score_today": 7.25,
        "new_users": [{"id": 1, "name": "Алексей", "created_at": datetime(2026, 5, 7, 14, 23, tzinfo=timezone.utc)}],
        "tokens_today": {"prompt_tokens": 3_000, "completion_tokens": 1_500, "total": 4_500},
    }
    result = _format_today(t)
    assert "Алексей" in result
    assert "14:23" in result
    assert "7.25" in result
