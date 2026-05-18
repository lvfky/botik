from collections.abc import AsyncGenerator

from tenacity import retry, stop_after_attempt, wait_exponential

from diplomat_ai.config import get_logger, settings
from diplomat_ai.infrastructure.llm.base import LLMMessage, LLMProvider, LLMResponse

logger = get_logger(__name__)


class GeminiProvider(LLMProvider):
    """Google Gemini provider with streaming and retry logic."""

    def __init__(self) -> None:
        import google.generativeai as genai

        genai.configure(api_key=settings.gemini_api_key)
        self._genai = genai
        self._model_name = settings.gemini_model

    def _build_history(
        self, messages: list[LLMMessage]
    ) -> tuple[str, list[dict]]:
        """Return (system_instruction, chat_history) for Gemini."""
        system = ""
        history: list[dict] = []
        for m in messages:
            if m.role == "system":
                system = m.content
            elif m.role == "user":
                history.append({"role": "user", "parts": [m.content]})
            elif m.role == "assistant":
                history.append({"role": "model", "parts": [m.content]})
        return system, history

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
        import asyncio

        system, history = self._build_history(messages)
        model = self._genai.GenerativeModel(
            self._model_name,
            system_instruction=system or None,
            generation_config=self._genai.GenerationConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
            ),
        )
        last_user = history.pop() if history and history[-1]["role"] == "user" else None
        chat = model.start_chat(history=history)
        prompt = last_user["parts"][0] if last_user else ""
        response = await asyncio.to_thread(chat.send_message, prompt)
        return LLMResponse(content=response.text)

    async def stream(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.8,
        max_tokens: int = 1024,
        usage_out: dict | None = None,
    ) -> AsyncGenerator[str, None]:
        import asyncio

        system, history = self._build_history(messages)
        model = self._genai.GenerativeModel(
            self._model_name,
            system_instruction=system or None,
            generation_config=self._genai.GenerationConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
            ),
        )
        last_user = history.pop() if history and history[-1]["role"] == "user" else None
        chat = model.start_chat(history=history)
        prompt = last_user["parts"][0] if last_user else ""

        attempt = 0
        last_exc: Exception | None = None

        while attempt < settings.llm_max_retries:
            attempt += 1
            try:
                response = await asyncio.to_thread(
                    chat.send_message, prompt, stream=True
                )
                for chunk in response:
                    if chunk.text:
                        yield chunk.text
                return
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Gemini stream attempt failed",
                    attempt=attempt,
                    error=str(exc),
                )
                if attempt >= settings.llm_max_retries:
                    break
                await asyncio.sleep(2 ** (attempt - 1))

        raise last_exc or RuntimeError("Gemini stream failed after retries")
