from diplomat_ai.core.utils.text import (
    SAFE_MESSAGE_LIMIT,
    markdown_to_html,
    split_for_telegram,
    truncate_for_telegram,
)


# ---------- markdown_to_html ----------

def test_markdown_bold():
    assert markdown_to_html("это **жирно** ок") == "это <b>жирно</b> ок"


def test_markdown_italic():
    assert markdown_to_html("это *курсив* ок") == "это <i>курсив</i> ок"


def test_markdown_code():
    assert markdown_to_html("вот `код` тут") == "вот <code>код</code> тут"


def test_markdown_header():
    assert markdown_to_html("## Заголовок") == "<b>Заголовок</b>"


def test_markdown_no_markdown_kept_intact():
    text = "Просто текст без формата."
    assert markdown_to_html(text) == text


def test_markdown_bold_does_not_eat_italic():
    """Italic regex should not greedily consume parts of bold."""
    result = markdown_to_html("**bold** and *ital*")
    assert "<b>bold</b>" in result
    assert "<i>ital</i>" in result


def test_markdown_multiple_bold():
    result = markdown_to_html("**a** then **b**")
    assert result == "<b>a</b> then <b>b</b>"


def test_markdown_does_not_match_lone_asterisk():
    """A single * surrounded by spaces (e.g. bullet list) should NOT become italic."""
    text = "пункт * не должен"
    assert markdown_to_html(text) == text


# ---------- truncate_for_telegram ----------

def test_truncate_short_text_unchanged():
    assert truncate_for_telegram("короткий") == "короткий"


def test_truncate_long_text():
    long = "a" * (SAFE_MESSAGE_LIMIT + 100)
    out = truncate_for_telegram(long)
    assert len(out) == SAFE_MESSAGE_LIMIT
    assert out.endswith("…")


def test_truncate_custom_limit():
    out = truncate_for_telegram("a" * 50, limit=10)
    assert len(out) == 10
    assert out.endswith("…")


# ---------- split_for_telegram ----------

def test_split_short_returns_single_chunk():
    assert split_for_telegram("привет") == ["привет"]


def test_split_long_returns_multiple_chunks():
    long = "a" * (SAFE_MESSAGE_LIMIT * 2 + 50)
    chunks = split_for_telegram(long)
    assert len(chunks) >= 2
    for c in chunks:
        assert len(c) <= SAFE_MESSAGE_LIMIT


def test_split_prefers_paragraph_break():
    half = "a" * 2000
    # Two paragraphs of 2000 chars separated — should split between them
    text = half + "\n\n" + half
    chunks = split_for_telegram(text, limit=2500)
    assert len(chunks) == 2
    assert chunks[0].rstrip() == half
    assert chunks[1].lstrip() == half


def test_split_falls_back_to_sentence():
    chunk1 = "a" * 1500 + ". "
    chunk2 = "b" * 1500
    chunks = split_for_telegram(chunk1 + chunk2, limit=2000)
    assert len(chunks) == 2


def test_split_respects_limit_exactly():
    long = "x" * 5000
    chunks = split_for_telegram(long, limit=1000)
    for c in chunks:
        assert len(c) <= 1000
    # Concatenation should preserve content (modulo whitespace strip)
    assert "".join(chunks).replace(" ", "") == long.replace(" ", "")
