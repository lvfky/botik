from datetime import datetime, timedelta, timezone

from diplomat_ai.core.services.billing import is_premium_active


def test_is_premium_active_none():
    assert is_premium_active(None) is False


def test_is_premium_active_past():
    past = datetime.now(timezone.utc) - timedelta(days=1)
    assert is_premium_active(past) is False


def test_is_premium_active_future():
    future = datetime.now(timezone.utc) + timedelta(days=1)
    assert is_premium_active(future) is True


def test_is_premium_active_far_future():
    far = datetime.now(timezone.utc) + timedelta(days=365)
    assert is_premium_active(far) is True
