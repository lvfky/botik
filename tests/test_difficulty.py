from diplomat_ai.core.services.difficulty import (
    DIFFICULTY_ADVANCED,
    DIFFICULTY_BEGINNER,
    DIFFICULTY_INTERMEDIATE,
    build_difficulty_modifier,
    classify_user,
)


def test_brand_new_user_is_beginner():
    assert classify_user(dialogs_count=0, average_score=None) == DIFFICULTY_BEGINNER


def test_few_dialogs_is_beginner():
    assert classify_user(dialogs_count=2, average_score=8.0) == DIFFICULTY_BEGINNER


def test_low_score_is_beginner_even_with_history():
    assert classify_user(dialogs_count=10, average_score=3.5) == DIFFICULTY_BEGINNER


def test_intermediate_user():
    assert classify_user(dialogs_count=4, average_score=5.5) == DIFFICULTY_INTERMEDIATE


def test_intermediate_user_no_score():
    """Has dialogs but no average_score yet (e.g. all abandoned) — intermediate."""
    assert classify_user(dialogs_count=5, average_score=None) == DIFFICULTY_INTERMEDIATE


def test_high_score_few_dialogs_is_intermediate():
    """High score but only 4 dialogs — not yet advanced."""
    assert classify_user(dialogs_count=4, average_score=8.5) == DIFFICULTY_INTERMEDIATE


def test_advanced_user():
    assert classify_user(dialogs_count=10, average_score=7.5) == DIFFICULTY_ADVANCED


def test_boundary_advanced():
    """Exact boundary: 5 dialogs and 7.0 score."""
    assert classify_user(dialogs_count=5, average_score=7.0) == DIFFICULTY_ADVANCED


def test_modifier_empty_for_intermediate():
    assert build_difficulty_modifier(dialogs_count=4, average_score=5.0) == ""


def test_modifier_nonempty_for_beginner():
    mod = build_difficulty_modifier(dialogs_count=0, average_score=None)
    assert mod
    assert "АДАПТАЦИЯ" in mod
    assert "мягче" in mod or "опуст" in mod  # softer behavior keywords


def test_modifier_nonempty_for_advanced():
    mod = build_difficulty_modifier(dialogs_count=20, average_score=8.5)
    assert mod
    assert "АДАПТАЦИЯ" in mod
    assert "опытный" in mod  # clearly advanced-only wording


def test_beginner_and_advanced_modifiers_differ():
    beginner = build_difficulty_modifier(dialogs_count=0, average_score=None)
    advanced = build_difficulty_modifier(dialogs_count=20, average_score=9.0)
    assert beginner != advanced
