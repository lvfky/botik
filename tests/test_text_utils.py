from diplomat_ai.core.utils.text import strip_cjk, strip_cjk_recursive


def test_strip_cjk_removes_chinese():
    # Function removes CJK chars but does not insert spaces in their place.
    assert strip_cjk("Не было明того плана") == "Не былотого плана"


def test_strip_cjk_removes_japanese_hiragana():
    assert strip_cjk("Текст あいう здесь") == "Текст  здесь"


def test_strip_cjk_removes_japanese_katakana():
    assert strip_cjk("Текст カタカナ конец") == "Текст  конец"


def test_strip_cjk_removes_korean_hangul():
    assert strip_cjk("Привет 한국어 мир") == "Привет  мир"


def test_strip_cjk_keeps_cyrillic_intact():
    text = "Полностью русский текст без иероглифов."
    assert strip_cjk(text) == text


def test_strip_cjk_keeps_latin_intact():
    text = "Mixed English и русский text."
    assert strip_cjk(text) == text


def test_strip_cjk_keeps_punctuation():
    text = 'Цитата: "слово" — конец, точка.'
    assert strip_cjk(text) == text


def test_strip_cjk_empty_string():
    assert strip_cjk("") == ""


def test_strip_cjk_only_cjk():
    assert strip_cjk("中文日本語") == ""


def test_strip_cjk_recursive_string():
    assert strip_cjk_recursive("привет中world") == "приветworld"


def test_strip_cjk_recursive_list():
    assert strip_cjk_recursive(["a中", "b文"]) == ["a", "b"]


def test_strip_cjk_recursive_dict():
    inp = {"key": "value中", "other": ["item明", "ok"]}
    assert strip_cjk_recursive(inp) == {"key": "value", "other": ["item", "ok"]}


def test_strip_cjk_recursive_passes_through_non_strings():
    assert strip_cjk_recursive(42) == 42
    assert strip_cjk_recursive(None) is None
    assert strip_cjk_recursive(3.14) == 3.14
    assert strip_cjk_recursive(True) is True


def test_strip_cjk_recursive_nested():
    inp = {"a": {"b": ["c中", {"d": "е文"}]}}
    out = strip_cjk_recursive(inp)
    assert out == {"a": {"b": ["c", {"d": "е"}]}}
