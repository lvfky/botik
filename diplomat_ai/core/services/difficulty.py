"""Adaptive difficulty: appends an instruction block to the AI's system prompt
based on the user's experience level. Pure functions, no side effects."""

DIFFICULTY_BEGINNER = "beginner"
DIFFICULTY_INTERMEDIATE = "intermediate"
DIFFICULTY_ADVANCED = "advanced"


def classify_user(dialogs_count: int, average_score: float | None) -> str:
    """Bucket user into beginner / intermediate / advanced."""
    if dialogs_count < 3:
        return DIFFICULTY_BEGINNER
    if average_score is None:
        return DIFFICULTY_INTERMEDIATE
    if average_score < 4.0:
        return DIFFICULTY_BEGINNER
    if dialogs_count >= 5 and average_score >= 7.0:
        return DIFFICULTY_ADVANCED
    return DIFFICULTY_INTERMEDIATE


_BEGINNER_BLOCK = (
    "\n\n[АДАПТАЦИЯ ПОД ПОЛЬЗОВАТЕЛЯ]\n"
    "Это начинающий — у него мало опыта переговоров. Веди себя чуть мягче обычного: "
    "когда он применяет правильную технику или задаёт удачный вопрос — давай заметную "
    "позитивную реакцию, чтобы человек понял, что это сработало. При этом не сдавайся "
    "слишком рано и не превращай разговор в фарс — просто опусти порог сопротивления "
    "на одну ступень относительно твоего обычного поведения."
)

_ADVANCED_BLOCK = (
    "\n\n[АДАПТАЦИЯ ПОД ПОЛЬЗОВАТЕЛЯ]\n"
    "Это опытный переговорщик с историей сильных диалогов — подними планку. Задавай "
    "неудобные уточняющие вопросы, давай больше возражений, требуй конкретику и цифры. "
    "Не уступай, пока не услышишь действительно сильный аргумент. Стандартные техники "
    "(SPIN, активное слушание, отзеркаливание, базовая работа с возражениями) для тебя "
    "лишь минимум — этого недостаточно, чтобы переубедить тебя."
)


def build_difficulty_modifier(
    dialogs_count: int, average_score: float | None
) -> str:
    """Return system-prompt addendum for the user's level. Empty for intermediate."""
    level = classify_user(dialogs_count, average_score)
    if level == DIFFICULTY_BEGINNER:
        return _BEGINNER_BLOCK
    if level == DIFFICULTY_ADVANCED:
        return _ADVANCED_BLOCK
    return ""
