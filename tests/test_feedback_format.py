from diplomat_ai.bot.handlers.feedback import _format_feedback, _score_emoji


def test_score_emoji_trophy():
    assert _score_emoji(10) == "🏆"
    assert _score_emoji(8) == "🏆"


def test_score_emoji_thumbs_up():
    assert _score_emoji(7.9) == "👍"
    assert _score_emoji(6) == "👍"


def test_score_emoji_growth():
    assert _score_emoji(5.9) == "📈"
    assert _score_emoji(4) == "📈"


def test_score_emoji_muscle():
    assert _score_emoji(3.9) == "💪"
    assert _score_emoji(0) == "💪"


def test_format_feedback_contains_score():
    fb = {"overall_score": 8, "overall_comment": "Отличная работа"}
    result = _format_feedback(fb, "test")
    assert "8/10" in result
    assert "Отличная работа" in result


def test_format_feedback_strengths_section():
    fb = {
        "overall_score": 7,
        "overall_comment": "Хорошо",
        "strengths": ["Уверенный тон", "Чёткие аргументы"],
    }
    result = _format_feedback(fb, "test")
    assert "Что хорошо" in result
    assert "Уверенный тон" in result
    assert "Чёткие аргументы" in result


def test_format_feedback_improvements_section():
    fb = {
        "overall_score": 5,
        "overall_comment": "Норм",
        "improvements": ["Больше конкретики"],
    }
    result = _format_feedback(fb, "test")
    assert "Что улучшить" in result
    assert "Больше конкретики" in result


def test_format_feedback_criteria_section():
    fb = {
        "overall_score": 6,
        "overall_comment": "Норм",
        "criteria_scores": [
            {"name": "Убеждение", "score": 7, "comment": "Неплохо"},
            {"name": "Эмпатия", "score": 5, "comment": "Слабовато"},
        ],
    }
    result = _format_feedback(fb, "test")
    assert "По критериям" in result
    assert "Убеждение" in result
    assert "7/10" in result
    assert "Эмпатия" in result


def test_format_feedback_key_moment():
    fb = {
        "overall_score": 9,
        "overall_comment": "Супер",
        "key_moment": "Момент с возражением по цене был переломным",
    }
    result = _format_feedback(fb, "test")
    assert "Ключевой момент" in result
    assert "переломным" in result


def test_format_feedback_empty_optional_fields():
    fb = {"overall_score": 5, "overall_comment": "Нормально"}
    result = _format_feedback(fb, "test")
    assert "5/10" in result
    assert "Что хорошо" not in result
    assert "Что улучшить" not in result
    assert "Рекомендации" not in result
    assert "По критериям" not in result
    assert "Ключевой момент" not in result
