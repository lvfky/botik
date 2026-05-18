from datetime import date, timedelta

from diplomat_ai.infrastructure.database.repositories.user_repo import calculate_new_streak

TODAY = date(2026, 5, 7)
YESTERDAY = TODAY - timedelta(days=1)
TWO_DAYS_AGO = TODAY - timedelta(days=2)


def test_first_ever_activity_starts_streak_at_one():
    assert calculate_new_streak(current_streak=0, last_activity=None, today=TODAY) == 1


def test_already_counted_today_returns_none():
    assert calculate_new_streak(current_streak=5, last_activity=TODAY, today=TODAY) is None


def test_yesterday_increments_streak():
    assert calculate_new_streak(current_streak=3, last_activity=YESTERDAY, today=TODAY) == 4


def test_yesterday_with_zero_streak_becomes_one():
    """Edge case: defensive against NULL/0 current_streak with yesterday activity."""
    assert calculate_new_streak(current_streak=0, last_activity=YESTERDAY, today=TODAY) == 1


def test_gap_resets_streak_to_one():
    assert calculate_new_streak(current_streak=10, last_activity=TWO_DAYS_AGO, today=TODAY) == 1


def test_long_gap_resets_streak_to_one():
    long_ago = TODAY - timedelta(days=30)
    assert calculate_new_streak(current_streak=99, last_activity=long_ago, today=TODAY) == 1


def test_consecutive_days_chain():
    """Simulate a 5-day streak built day-by-day."""
    streak = 0
    last = None
    for i in range(5):
        today = date(2026, 5, 1) + timedelta(days=i)
        new = calculate_new_streak(streak, last, today)
        assert new == i + 1
        streak = new
        last = today
    assert streak == 5


def test_gap_in_middle_resets():
    """5 days in a row, then a 2-day gap, then resume — should restart at 1."""
    streak = 5
    last = date(2026, 5, 5)
    today = date(2026, 5, 8)  # 3-day gap
    assert calculate_new_streak(streak, last, today) == 1
