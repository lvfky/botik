from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Telegram
    bot_token: str

    # LLM
    llm_provider: str = "openai"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Database
    database_url: str = "postgresql+asyncpg://diplomat:diplomat@localhost:5432/diplomat_ai"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # TTS (OpenAI)
    openai_tts_api_key: str = ""  # отдельный ключ для TTS; если пусто — TTS отключён

    # Limits
    max_message_length: int = 2000
    max_turns_per_dialog: int = 15
    rate_limit_per_minute: int = 30
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 3

    # Streaming
    streaming_update_interval: float = 0.7
    streaming_min_tokens: int = 15

    # Cleanup
    stale_dialog_hours: int = 6
    cleanup_interval_minutes: int = 60

    # Monetization
    free_tier_daily_dialogs: int = 3
    premium_price_stars: int = 199  # ≈ $4 / month
    premium_duration_days: int = 30

    # Reminders
    reminder_inactive_days: int = 3
    reminder_cooldown_days: int = 4
    reminder_hour_utc: int = 16  # 19:00 МСК

    # Webhook (leave empty to use long polling)
    webhook_url: str = ""
    webhook_secret: str = ""
    webhook_port: int = 8080

    # Referral
    referral_bonus_days: int = 3  # premium days awarded to both referrer and new user

    # Daily digest
    daily_digest_hour_utc: int = 22  # 01:00 МСК

    # Monitoring
    admin_telegram_id: int = 0  # set to your Telegram ID to receive alerts
    health_port: int = 9090

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def _validate_provider_key(self) -> "Settings":
        """Fail fast at startup if the chosen LLM provider has no API key.

        Catches the silent-failure case where LLM_PROVIDER is set but the
        matching key was forgotten in .env — without this, the bot starts
        cleanly but every dialog call errors out with a confusing message.
        """
        provider = self.llm_provider.lower()
        key_map = {
            "openai": ("openai_api_key", "OPENAI_API_KEY"),
            "anthropic": ("anthropic_api_key", "ANTHROPIC_API_KEY"),
            "gemini": ("gemini_api_key", "GEMINI_API_KEY"),
            "groq": ("groq_api_key", "GROQ_API_KEY"),
        }
        if provider not in key_map:
            raise ValueError(
                f"Unknown LLM_PROVIDER={provider!r}. "
                f"Choose one of: {', '.join(key_map)}"
            )
        attr, env_name = key_map[provider]
        if not getattr(self, attr):
            raise ValueError(
                f"LLM_PROVIDER={provider} requires {env_name} to be set in .env"
            )
        return self


settings = Settings()  # type: ignore[call-arg]
