from diplomat_ai.core.services.feedback_service import _repair_json


def test_repair_complete_json_works():
    raw = '{"a": 1, "b": "ok"}'
    assert _repair_json(raw) == {"a": 1, "b": "ok"}


def test_repair_truncated_object():
    raw = '{"score": 7, "comment": "good"'
    assert _repair_json(raw) == {"score": 7, "comment": "good"}


def test_repair_truncated_nested_object():
    raw = '{"a": {"b": {"c": 1'
    assert _repair_json(raw) == {"a": {"b": {"c": 1}}}


def test_repair_truncated_array():
    raw = '{"items": [1, 2, 3'
    assert _repair_json(raw) == {"items": [1, 2, 3]}


def test_repair_trailing_comma():
    raw = '{"a": 1, "b": 2,'
    assert _repair_json(raw) == {"a": 1, "b": 2}


def test_repair_truncated_array_of_objects():
    raw = '{"strengths": ["one", "two"], "improvements": [{"name": "x"}'
    out = _repair_json(raw)
    assert out["strengths"] == ["one", "two"]
    assert out["improvements"] == [{"name": "x"}]


def test_repair_handles_brackets_in_strings():
    """Braces/brackets inside string literals must NOT count toward the stack."""
    raw = '{"text": "use {curly} and [square]", "n": 1'
    assert _repair_json(raw) == {"text": "use {curly} and [square]", "n": 1}


def test_repair_handles_escaped_quotes():
    raw = '{"q": "say \\"hi\\""'
    assert _repair_json(raw) == {"q": 'say "hi"'}


def test_repair_returns_none_for_garbage():
    assert _repair_json("this is not json at all 12345") is None


def test_repair_empty_string_returns_none():
    assert _repair_json("") is None
