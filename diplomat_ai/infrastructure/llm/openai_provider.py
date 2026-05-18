from collections.abc import AsyncGenerator

import openai
from tenacity import retry, stop_after_attempt, wait_exponential

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.llm.base import LLMMessage, LLMProvider, LLMResponse

logger = get_logger(__name__)


class OpenAIProvider(LLMProvider):
    """OpenAI-compatible ChatCompletion provider (OpenAI, Groq, etc.)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self._client = openai.AsyncOpenAI(
            api_key=api_key or settings.openai_api_key,
            base_url=base_url,
            timeout=settings.llm_timeout_seconds,
        )
        self._model = model or settings.openai_model

    def _to_openai_messages(self, messages: list[LLMMessage]) -> list[dict]:
        return [{"role": m.role, "content": m.content} for m in messages]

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
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=self._to_openai_messages(messages),  # type: ignore[arg-type]
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
        )
        choice = response.choices[0]
        usage = response.usage
        return LLMResponse(
            content=choice.message.content or "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 700,
        usage_out: dict | None = None,
    ) -> AsyncGenerator[str, None]:
        import asyncio

        attempt = 0
        last_exc: Exception | None = None

        while attempt < settings.llm_max_retries:
            attempt += 1
            try:
                response = await self._client.chat.completions.create(
                    model=self._model,
                    messages=self._to_openai_messages(messages),  # type: ignore[arg-type]
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=True,
                    stream_options={"include_usage": True},
                )
                async for chunk in response:
                    if chunk.choices and chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content
                    # The final chunk in OpenAI-compatible APIs has empty choices
                    # but a populated usage block.
                    if usage_out is not None and getattr(chunk, "usage", None):
                        usage_out["prompt_tokens"] = chunk.usage.prompt_tokens or 0
                        usage_out["completion_tokens"] = chunk.usage.completion_tokens or 0
                return
            except openai.RateLimitError as exc:
                # Daily/minute token limit — retrying immediately won't help
                logger.error("LLM rate limit exceeded", error=str(exc))
                raise
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "LLM stream attempt failed",
                    attempt=attempt,
                    error=str(exc),
                )
                if attempt >= settings.llm_max_retries:
                    break
                await asyncio.sleep(2 ** (attempt - 1))

        raise last_exc or RuntimeError("LLM stream failed after retries")
