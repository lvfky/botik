import io

import openai

from diplomat_ai.config import get_logger

logger = get_logger(__name__)


async def transcribe_audio(audio_bytes: bytes, api_key: str) -> str:
    """Transcribe voice message using Groq Whisper API."""
    client = openai.AsyncOpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
    )
    audio_file = ("voice.ogg", io.BytesIO(audio_bytes), "audio/ogg")
    transcription = await client.audio.transcriptions.create(
        model="whisper-large-v3",
        file=audio_file,
        language="ru",
        prompt="Деловой разговор, переговоры, продажи. Человек говорит на русском языке.",
    )
    text = transcription.text.strip()
    logger.info("audio transcribed", length=len(text))
    return text
