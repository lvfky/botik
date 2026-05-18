from pathlib import Path

import yaml

from diplomat_ai.core.models.scenario import EvaluationCriterion, Scenario

_SCENARIOS_DIR = Path(__file__).parent.parent.parent / "prompts" / "scenarios"
_FEEDBACK_PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "feedback_prompt.yaml"

# Module-level cache — loaded once on first access
_cache: dict[str, Scenario] = {}
_feedback_cache: dict[str, str] | None = None


def _load_all() -> dict[str, Scenario]:
    scenarios: dict[str, Scenario] = {}
    for path in sorted(_SCENARIOS_DIR.glob("*.yaml")):
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)

        criteria = tuple(
            EvaluationCriterion(
                name=c["name"],
                description=c["description"],
            )
            for c in data.get("evaluation_criteria", [])
        )

        scenario = Scenario(
            id=data["id"],
            name=data["name"],
            description=data["description"],
            category=data["category"],
            difficulty=data["difficulty"],
            max_turns=data.get("max_turns", 15),
            system_prompt=data["system_prompt"],
            user_context=data.get("user_context", ""),
            tip=data.get("tip", ""),
            ai_starts_first=data.get("ai_starts_first", False),
            evaluation_criteria=criteria,
        )
        scenarios[scenario.id] = scenario

    return scenarios


def get_all_scenarios() -> list[Scenario]:
    """Return all scenarios sorted by difficulty (easy → medium → hard)."""
    global _cache
    if not _cache:
        _cache = _load_all()
    order = {"easy": 0, "medium": 1, "hard": 2}
    return sorted(_cache.values(), key=lambda s: order.get(s.difficulty, 9))


def get_scenario(scenario_id: str) -> Scenario:
    """Return a scenario by ID. Raises KeyError if not found."""
    global _cache
    if not _cache:
        _cache = _load_all()
    return _cache[scenario_id]


def get_feedback_prompt() -> dict[str, str]:
    """Return the feedback prompt templates (system + user_template)."""
    global _feedback_cache
    if _feedback_cache is None:
        with _FEEDBACK_PROMPT_PATH.open(encoding="utf-8") as f:
            _feedback_cache = yaml.safe_load(f)
    return _feedback_cache  # type: ignore[return-value]


def format_feedback_user_prompt(scenario: Scenario, dialog_text: str) -> str:
    """Fill the feedback user_template with scenario data and dialog."""
    template = get_feedback_prompt()["user_template"]
    criteria_lines = "\n".join(
        f"- {c.name}: {c.description}" for c in scenario.evaluation_criteria
    )
    return template.format(
        scenario_name=scenario.name,
        scenario_description=scenario.description,
        evaluation_criteria=criteria_lines,
        dialog_text=dialog_text,
    )
