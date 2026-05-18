from collections.abc import AsyncGenerator

import anthropic
from tenacity import retry, stop_after_attempt, wait_exponential

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.llm.base import LLMMessage, LLMProvider, LLMResponse

logger = get_logger(__name__)


class AnthropicProvider(LLMProvider):
    """Anthropic Claude provider with streaming and retry logic."""

    def __init__(self) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key,
            timeout=settings.llm_timeout_seconds,
        )
        self._model = settings.anthropic_model

    def _split_messages(
        self, messages: list[LLMMessage]
    ) -> tuple[str, list[dict]]:
        """Separate system prompt from the conversation turns."""
        system = ""
        turns: list[dict] = []
        for m in messages:
            if m.role == "system":
                system = m.content
            else:
                turns.append({"role": m.role, "content": m.content})
        return system, turns

    @retry(
        stop=stop_after_attempt(settings.llm_max_retries),
        wait=wait_exponential(multiplier=1, min=1, max=4),
        reraise=True,
    )
    async def complete(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        system, turns = self._split_messages(messages)
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            messages=turns,  # type: ignore[arg-type]
            temperature=temperature,
        )
        text = "".join(
            block.text for block in response.content if hasattr(block, "text")
        )
        return LLMResponse(
            content=text,
            prompt_tokens=response.usage.input_tokens,
            completion_tokens=response.usage.output_tokens,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 1024,
        usage_out: dict | None = None,
    ) -> AsyncGenerator[str, None]:
        system, turns = self._split_messages(messages)
        attempt = 0
        last_exc: Exception | None = None

        while attempt < settings.llm_max_retries:
            attempt += 1
            try:
                async with self._client.messages.stream(
                    model=self._model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=turns,  # type: ignore[arg-type]
                    temperature=temperature,
                ) as stream:
                    async for chunk in stream.text_stream:
                        yield chunk
                return
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Anthropic stream attempt failed",
                    attempt=attempt,
                    error=str(exc),
                )
                if attempt >= settings.llm_max_retries:
                    break
                import asyncio
                await asyncio.sleep(2 ** (attempt - 1))

        raise last_exc or RuntimeError("Anthropic stream failed after retries")
