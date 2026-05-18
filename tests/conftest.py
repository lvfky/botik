import os

# Set required env vars before any diplomat_ai import so pydantic-settings
# can instantiate Settings() without reading the real .env file.
os.environ.setdefault("BOT_TOKEN", "1234567890:AATestTokenForTestingOnlyDoNotUse")
os.environ.setdefault("LLM_PROVIDER", "openai")
os.environ.setdefault("OPENAI_API_KEY", "sk-test")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
