from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass


@dataclass
class LLMMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class LLMResponse:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMProvider(ABC):
    """Abstract base for all LLM provider implementations."""

    @abstractmethod
    async def complete(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Return a full response in one shot."""

    @abstractmethod
    async def stream(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 1024,
        usage_out: dict | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield response text chunk by chunk.

        If `usage_out` is provided, after the stream finishes it is populated
        with keys "prompt_tokens" and "completion_tokens". This avoids changing
        the yielded value's shape while still surfacing token usage.
        """
