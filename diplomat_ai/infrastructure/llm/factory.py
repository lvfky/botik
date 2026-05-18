from diplomat_ai.config import settings
from diplomat_ai.infrastructure.llm.base import LLMProvider


def create_llm_provider() -> LLMProvider:
    """Instantiate the LLM provider configured in settings."""
    provider = settings.llm_provider.lower()

    if provider == "openai":
        from diplomat_ai.infrastructure.llm.openai_provider import OpenAIProvider
        return OpenAIProvider()

    if provider == "anthropic":
        from diplomat_ai.infrastructure.llm.anthropic_provider import AnthropicProvider
        return AnthropicProvider()

    if provider == "groq":
        from diplomat_ai.infrastructure.llm.openai_provider import OpenAIProvider
        return OpenAIProvider(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            base_url="https://api.groq.com/openai/v1",
        )

    if provider == "gemini":
        from diplomat_ai.infrastructure.llm.gemini_provider import GeminiProvider
        return GeminiProvider()

    raise ValueError(f"Unknown LLM provider: {provider!r}. Choose openai / anthropic / gemini.")
