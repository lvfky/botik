import pytest

from diplomat_ai.core.services.scenario_loader import (
    format_feedback_user_prompt,
    get_all_scenarios,
    get_feedback_prompt,
    get_scenario,
)


def test_get_all_scenarios_not_empty():
    scenarios = get_all_scenarios()
    assert len(scenarios) > 0


def test_scenarios_sorted_by_difficulty():
    scenarios = get_all_scenarios()
    order = {"easy": 0, "medium": 1, "hard": 2}
    nums = [order.get(s.difficulty, 9) for s in scenarios]
    assert nums == sorted(nums)


def test_scenario_has_required_fields():
    scenarios = get_all_scenarios()
    for s in scenarios:
        assert s.id
        assert s.name
        assert s.system_prompt
        assert s.difficulty in ("easy", "medium", "hard")
        assert 1 <= s.max_turns <= 30


def test_get_scenario_by_id():
    scenarios = get_all_scenarios()
    first = scenarios[0]
    found = get_scenario(first.id)
    assert found.id == first.id
    assert found.name == first.name


def test_get_scenario_unknown_raises_key_error():
    with pytest.raises(KeyError):
        get_scenario("this_scenario_does_not_exist")


def test_feedback_prompt_has_required_keys():
    prompt = get_feedback_prompt()
    assert "system" in prompt
    assert "user_template" in prompt
    assert len(prompt["system"]) > 50


def test_format_feedback_user_prompt_contains_scenario_data():
    scenario = get_all_scenarios()[0]
    dialog_text = "Пользователь: Добрый день\nАссистент: Здравствуйте"
    result = format_feedback_user_prompt(scenario, dialog_text)
    assert scenario.name in result
    assert "Добрый день" in result


def test_format_feedback_user_prompt_includes_criteria():
    scenario = get_all_scenarios()[0]
    if not scenario.evaluation_criteria:
        pytest.skip("Scenario has no criteria")
    result = format_feedback_user_prompt(scenario, "test dialog")
    for criterion in scenario.evaluation_criteria:
        assert criterion.name in result
