import re

# Telegram hard limit per message
TELEGRAM_MESSAGE_LIMIT = 4096
# Safe budget leaving room for prefixes/suffixes (e.g. "💬 <b>Реплика 5/15</b>\n\n…")
SAFE_MESSAGE_LIMIT = 3900

# Unified CJK Unicode coverage:
#   U+2E80-U+9FFF  — Radicals, Kangxi, CJK Symbols, Hiragana, Katakana,
#                    Bopomofo, Hangul Jamo, CJK Ext A, CJK Unified Ideographs
#   U+AC00-U+D7AF  — Hangul Syllables
#   U+F900-U+FAFF  — CJK Compatibility Ideographs
#   U+FE30-U+FE4F  — CJK Compatibility Forms
_CJK_RE = re.compile(r"[⺀-鿿가-힯豈-﫿︰-﹏]+")


def strip_cjk(text: str) -> str:
    """Remove CJK (Chinese / Japanese / Korean) characters from text."""
    return _CJK_RE.sub("", text)


def strip_cjk_recursive(obj: object) -> object:
    """Recursively strip CJK from every string inside a nested dict/list/value."""
    if isinstance(obj, str):
        return strip_cjk(obj)
    if isinstance(obj, list):
        return [strip_cjk_recursive(item) for item in obj]
    if isinstance(obj, dict):
        return {k: strip_cjk_recursive(v) for k, v in obj.items()}
    return obj


# Markdown → safe HTML conversion. We use ParseMode.HTML in Telegram,
# but LLMs sometimes output Markdown. Convert known patterns; strip the rest
# so Telegram doesn't show literal asterisks/backticks.
_MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_MD_ITALIC_RE = re.compile(r"(?<![\*\w])\*(?!\s)([^\*\n]+?)(?<!\s)\*(?![\*\w])")
_MD_CODE_RE = re.compile(r"`([^`\n]+?)`")
_MD_HEADER_RE = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)


def markdown_to_html(text: str) -> str:
    """Best-effort Markdown → Telegram HTML conversion.

    Handles **bold**, *italic*, `code`, and # headers. Anything else is left
    untouched. Designed to make stray Markdown from LLMs render correctly
    instead of showing raw asterisks to the user.
    """
    text = _MD_BOLD_RE.sub(r"<b>\1</b>", text)
    text = _MD_HEADER_RE.sub(r"<b>\1</b>", text)
    text = _MD_ITALIC_RE.sub(r"<i>\1</i>", text)
    text = _MD_CODE_RE.sub(r"<code>\1</code>", text)
    return text


def truncate_for_telegram(text: str, limit: int = SAFE_MESSAGE_LIMIT) -> str:
    """Truncate text to fit a single Telegram message, with an ellipsis suffix."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def split_for_telegram(text: str, limit: int = SAFE_MESSAGE_LIMIT) -> list[str]:
    """Split a long string into chunks that each fit in a Telegram message.

    Tries to break at paragraph boundaries first, then sentences, then characters.
    """
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        # Prefer splitting on the last paragraph break before the limit
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(". ", 0, limit)
            if cut > 0:
                cut += 1  # keep period in left chunk
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks
