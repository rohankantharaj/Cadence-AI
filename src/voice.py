"""Neural Text-to-Speech (edge-tts with gTTS fallback) and Speech-to-Text helpers."""

from __future__ import annotations

import asyncio
import concurrent.futures
import io
import re

_NEURAL_VOICE_BY_LANG: dict[str, str] = {
    "en": "en-US-AriaNeural",
    "ar": "ar-SA-ZariyahNeural",
    "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural",
    "es": "es-ES-ElviraNeural",
    "hi": "hi-IN-SwaraNeural",
    "zh": "zh-CN-XiaoxiaoNeural",
    "ja": "ja-JP-NanamiNeural",
    "pt": "pt-BR-FranciscaNeural",
    "ur": "ur-PK-UzmaNeural",
}

_GTTS_LANG_MAP: dict[str, str] = {
    "en": "en",
    "ar": "ar",
    "fr": "fr",
    "de": "de",
    "es": "es",
    "hi": "hi",
    "zh": "zh-CN",
    "ja": "ja",
    "pt": "pt",
    "ur": "ur",
}

_STT_LOCALE_MAP: dict[str, str] = {
    "en": "en-US",
    "ar": "ar-SA",
    "fr": "fr-FR",
    "de": "de-DE",
    "es": "es-ES",
    "hi": "hi-IN",
    "zh": "zh-CN",
    "ja": "ja-JP",
    "pt": "pt-BR",
    "ur": "ur-PK",
}


def clean_text_for_speech(text: str) -> str:
    """Strip Markdown formatting, code blocks, and URLs so TTS sounds natural."""
    if not text:
        return ""
    cleaned = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", cleaned)
    cleaned = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", cleaned)
    cleaned = re.sub(r"^[\s>*-]+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


async def _edge_tts_async(spoken: str, voice_name: str) -> bytes:
    """Stream MP3 audio bytes from edge-tts neural voice."""
    import edge_tts

    communicate = edge_tts.Communicate(spoken, voice_name)
    chunks: list[bytes] = []
    async for msg in communicate.stream():
        if msg.get("type") == "audio" and msg.get("data"):
            chunks.append(msg["data"])
    return b"".join(chunks)


def _synthesize_neural(spoken: str, voice_name: str) -> bytes | None:
    """Run edge-tts safely even when called inside Streamlit's active asyncio loop."""
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(asyncio.run, _edge_tts_async(spoken, voice_name))
            audio = future.result(timeout=18)
            return audio if audio else None
    except Exception:
        return None


def synthesize_speech(
    text: str,
    lang_code: str = "en",
    voice_name: str | None = None,
) -> bytes | None:
    """Convert interviewer text to MP3 bytes using natural Neural TTS, falling back to gTTS."""
    spoken = clean_text_for_speech(text)
    if not spoken:
        return None

    target_voice = (
        voice_name
        if (voice_name and lang_code == "en")
        else _NEURAL_VOICE_BY_LANG.get(lang_code, "en-US-AriaNeural")
    )
    neural_audio = _synthesize_neural(spoken, target_voice)
    if neural_audio:
        return neural_audio

    try:
        from gtts import gTTS

        buf = io.BytesIO()
        gtts_lang = _GTTS_LANG_MAP.get(lang_code, "en")
        tld = "co.uk" if lang_code == "en" else "com"
        gTTS(text=spoken, lang=gtts_lang, tld=tld, slow=False).write_to_fp(buf)
        buf.seek(0)
        return buf.read()
    except Exception:
        return None


def transcribe_audio_bytes(
    audio_bytes: bytes,
    lang_code: str = "en",
) -> tuple[str, str | None]:
    """Transcribe WAV audio bytes from st.audio_input using SpeechRecognition."""
    if not audio_bytes:
        return "", "No audio recorded."
    try:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
            audio_data = recognizer.record(source)
        locale = _STT_LOCALE_MAP.get(lang_code, "en-US")
        transcript = recognizer.recognize_google(audio_data, language=locale)
        return transcript.strip(), None
    except Exception as exc:
        err_name = type(exc).__name__
        if err_name == "UnknownValueError":
            return "", "No clear speech detected in the recording. Please speak closer to your mic or type your answer."
        return "", f"Could not transcribe audio ({exc}). Please check your microphone or type your answer."
