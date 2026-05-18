from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvaluationCriterion:
    name: str
    description: str


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    category: str          # sales | negotiation | hr
    difficulty: str        # easy | medium | hard
    max_turns: int
    system_prompt: str
    user_context: str = ""
    tip: str = ""
    ai_starts_first: bool = False
    evaluation_criteria: tuple[EvaluationCriterion, ...] = field(default_factory=tuple)

    @property
    def difficulty_emoji(self) -> str:
        return {"easy": "🟢", "medium": "🟡", "hard": "🔴"}.get(self.difficulty, "⚪")

    @property
    def category_emoji(self) -> str:
        return {"sales": "💼", "negotiation": "🤝", "hr": "👥"}.get(self.category, "📋")
