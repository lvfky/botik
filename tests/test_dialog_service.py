from unittest.mock import MagicMock

from diplomat_ai.infrastructure.database.models import Message, MessageRole
from diplomat_ai.infrastructure.llm.base import LLMMessage
from diplomat_ai.core.services.dialog_service import DialogService


def _make_message(role: MessageRole, content: str) -> Message:
    msg = MagicMock(spec=Message)
    msg.role = role
    msg.content = content
    return msg


def test_build_llm_context_converts_roles():
    service = DialogService(session_factory=MagicMock(), llm_provider=MagicMock())
    messages = [
        _make_message(MessageRole.system, "System prompt"),
        _make_message(MessageRole.user, "Hello"),
        _make_message(MessageRole.assistant, "Hi there"),
    ]
    result = service.build_llm_context(messages)
    assert len(result) == 3
    assert all(isinstance(m, LLMMessage) for m in result)
    assert result[0].role == "system"
    assert result[1].role == "user"
    assert result[2].role == "assistant"


def test_build_llm_context_preserves_content():
    service = DialogService(session_factory=MagicMock(), llm_provider=MagicMock())
    messages = [_make_message(MessageRole.user, "Тестовое сообщение")]
    result = service.build_llm_context(messages)
    assert result[0].content == "Тестовое сообщение"


def test_build_llm_context_empty_list():
    service = DialogService(session_factory=MagicMock(), llm_provider=MagicMock())
    result = service.build_llm_context([])
    assert result == []


async def test_count_user_turns_only_counts_user_messages():
    import uuid
    from unittest.mock import AsyncMock, patch

    messages = [
        _make_message(MessageRole.system, "Prompt"),
        _make_message(MessageRole.user, "Msg 1"),
        _make_message(MessageRole.assistant, "Reply 1"),
        _make_message(MessageRole.user, "Msg 2"),
        _make_message(MessageRole.assistant, "Reply 2"),
    ]

    service = DialogService(session_factory=MagicMock(), llm_provider=MagicMock())
    with patch.object(service, "get_messages", new=AsyncMock(return_value=messages)):
        count = await service.count_user_turns(uuid.uuid4())

    assert count == 2
