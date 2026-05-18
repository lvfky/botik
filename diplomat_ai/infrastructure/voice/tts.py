import openai

from diplomat_ai.config import get_logger, settings

logger = get_logger(__name__)

# Voice per scenario — matched to the character's gender/tone
# OpenAI voices: alloy, echo, fable, onyx, nova, shimmer
_SCENARIO_VOICE: dict[str, str] = {
    "cold_call": "echo",           # Максим Ильин — мужчина, деловой
    "hr_interview": "fable",       # Алексей Воронов — мужчина, немного скептичный
    "investor_pitch": "onyx",      # Сергей Белов — мужчина, авторитетный
    "price_negotiation": "onyx",   # Дмитрий Захаров — мужчина, жёсткий
    "objection_handling": "nova",  # Марина Соколова — женщина, деловая
}
_DEFAULT_VOICE = "echo"


async def synthesize(text: str, scenario_id: str = "") -> bytes:
    """Convert text to MP3 audio bytes using OpenAI TTS.

    Falls back silently to empty bytes if TTS key is not configured,
    so the caller can fall back to text response.
    """
    if not settings.openai_tts_api_key:
        raise RuntimeError("OpenAI TTS API key not configured")

    voice = _SCENARIO_VOICE.get(scenario_id, _DEFAULT_VOICE)
    client = openai.AsyncOpenAI(api_key=settings.openai_tts_api_key)

    response = await client.audio.speech.create(
        model="tts-1",
        voice=voice,  # type: ignore[arg-type]
        input=text,
        response_format="mp3",
    )
    audio_bytes = response.content
    logger.info("tts synthesized", voice=voice, scenario_id=scenario_id, audio_bytes=len(audio_bytes))
    return audio_bytes
