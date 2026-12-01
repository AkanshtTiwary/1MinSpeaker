"""Deepgram Nova-2 async transcription service with MOCK mode support."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.config import Settings
from app.schemas.attempt import TranscriptWord

logger = logging.getLogger(__name__)


class TranscriptionError(Exception):
    """Raised when audio transcription fails or returns no speech."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class TranscriptionOutput:
    """Normalized transcription result returned to the analysis pipeline."""

    transcript: str
    duration_sec: float
    words: list[TranscriptWord]


def _mock_transcription() -> TranscriptionOutput:
    """Return a realistic sample transcription for MOCK=true mode."""
    sample_tokens = [
        ("Well", 0.2, 0.5, 0.98),
        ("um", 0.6, 0.9, 0.85),
        ("I", 1.0, 1.15, 0.99),
        ("actually", 1.2, 1.6, 0.96),
        ("live", 1.65, 1.9, 0.97),
        ("in", 1.92, 2.05, 0.99),
        ("a", 2.08, 2.15, 0.99),
        ("pretty", 2.2, 2.5, 0.95),
        ("busy", 2.55, 2.85, 0.94),
        ("city", 2.9, 3.25, 0.97),
        ("and", 3.3, 3.45, 0.98),
        ("like", 3.5, 3.75, 0.92),
        ("the", 3.8, 3.92, 0.99),
        ("the", 3.95, 4.1, 0.91),
        ("public", 4.15, 4.5, 0.96),
        ("transport", 4.55, 5.05, 0.64),
        ("is", 5.1, 5.25, 0.98),
        ("very", 5.3, 5.55, 0.97),
        ("convenient.", 5.6, 6.2, 0.68),
        ("You", 7.45, 7.6, 0.95),  # 1.25s pause before this
        ("know", 7.62, 7.85, 0.94),
        ("I", 7.9, 8.05, 0.99),
        ("usually", 8.1, 8.5, 0.93),
        ("take", 8.55, 8.8, 0.97),
        ("the", 8.82, 8.95, 0.99),
        ("metro", 9.0, 9.4, 0.91),
        ("to", 9.42, 9.55, 0.99),
        ("work", 9.6, 9.9, 0.98),
        ("uh", 10.0, 10.25, 0.86),
        ("because", 10.3, 10.7, 0.96),
        ("traffic", 10.75, 11.2, 0.95),
        ("is", 11.25, 11.4, 0.99),
        ("really", 11.45, 11.8, 0.96),
        ("bad", 11.85, 12.15, 0.97),
        ("in", 12.2, 12.35, 0.99),
        ("the", 12.38, 12.5, 0.99),
        ("morning.", 12.55, 13.0, 0.97),
        ("I", 13.1, 13.25, 0.99),
        ("mean", 13.28, 13.55, 0.95),
        ("it", 13.6, 13.75, 0.98),
        ("saves", 13.8, 14.15, 0.94),
        ("me", 14.2, 14.35, 0.99),
        ("a", 14.4, 14.5, 0.99),
        ("lot", 14.55, 14.8, 0.98),
        ("of", 14.82, 14.95, 0.99),
        ("time", 15.0, 15.35, 0.98),
        ("and", 15.4, 15.55, 0.98),
        ("I", 15.6, 15.72, 0.99),
        ("can", 15.75, 15.95, 0.98),
        ("read", 16.0, 16.3, 0.97),
        ("or", 16.35, 16.5, 0.98),
        ("listen", 16.55, 16.9, 0.96),
        ("to", 16.92, 17.05, 0.99),
        ("podcasts.", 17.1, 17.7, 0.66),
        ("However,", 18.9, 19.35, 0.95),  # 1.2s pause before this
        ("sometimes", 19.4, 19.9, 0.96),
        ("it", 19.95, 20.1, 0.99),
        ("gets", 20.15, 20.4, 0.97),
        ("so", 20.45, 20.65, 0.94),
        ("crowded", 20.7, 21.15, 0.92),
        ("that", 21.2, 21.4, 0.98),
        ("I", 21.45, 21.6, 0.99),
        ("have", 21.65, 21.9, 0.98),
        ("to", 21.92, 22.05, 0.99),
        ("stand", 22.1, 22.5, 0.96),
        ("the", 22.55, 22.7, 0.99),
        ("whole", 22.75, 23.05, 0.95),
        ("way.", 23.1, 23.5, 0.96),
    ]

    words = [
        TranscriptWord(
            word=punctuated.rstrip(".,!?").lower(),
            punctuated_word=punctuated,
            start=start,
            end=end,
            confidence=conf,
        )
        for punctuated, start, end, conf in sample_tokens
    ]
    transcript = " ".join(w.punctuated_word for w in words)
    return TranscriptionOutput(transcript=transcript, duration_sec=24.0, words=words)


async def transcribe_audio(
    audio_bytes: bytes,
    content_type: str,
    settings: Settings,
) -> TranscriptionOutput:
    """Transcribe audio using Deepgram Nova-2 (or return mock data in MOCK mode)."""
    if not audio_bytes:
        raise TranscriptionError("Uploaded audio file is empty.", status_code=400)

    if settings.mock_mode:
        logger.info("MOCK mode enabled: returning sample transcription.")
        return _mock_transcription()

    if not settings.deepgram_api_key or settings.deepgram_api_key.startswith("your_"):
        raise TranscriptionError(
            "DEEPGRAM_API_KEY is not configured. Set it in .env or enable MOCK=true.",
            status_code=500,
        )

    url = "https://api.deepgram.com/v1/listen"
    params = {
        "model": settings.deepgram_model,
        "filler_words": "true",
        "punctuate": "true",
        "smart_format": "false",
    }
    headers = {
        "Authorization": f"Token {settings.deepgram_api_key}",
        "Content-Type": content_type or "audio/webm",
    }

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout_sec) as client:
            response = await client.post(url, params=params, headers=headers, content=audio_bytes)
    except httpx.TimeoutException as exc:
        logger.warning("Deepgram request timed out: %s", exc)
        raise TranscriptionError(
            "Transcription timed out. Please try a shorter recording or retry.",
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("Deepgram network error: %s", type(exc).__name__)
        raise TranscriptionError(
            "Could not reach Deepgram transcription service.",
            status_code=502,
        ) from exc

    if response.status_code == 401:
        raise TranscriptionError(
            "Deepgram authentication failed. Check DEEPGRAM_API_KEY.",
            status_code=502,
        )
    if response.status_code >= 400:
        logger.error("Deepgram API returned status %s", response.status_code)
        raise TranscriptionError(
            f"Deepgram transcription failed (HTTP {response.status_code}).",
            status_code=502,
        )

    payload = response.json()
    metadata = payload.get("metadata", {})
    duration_sec = float(metadata.get("duration") or 0.0)

    channels = payload.get("results", {}).get("channels", [])
    if not channels:
        raise TranscriptionError(
            "No speech detected in the recording. Please speak clearly and try again.",
            status_code=422,
        )

    alternatives = channels[0].get("alternatives", [])
    if not alternatives:
        raise TranscriptionError(
            "No speech detected in the recording. Please speak clearly and try again.",
            status_code=422,
        )

    best = alternatives[0]
    transcript = str(best.get("transcript") or "").strip()
    raw_words = best.get("words") or []

    if not transcript or not raw_words:
        raise TranscriptionError(
            "Recording appears silent or unclear. Please speak closer to the microphone.",
            status_code=422,
        )

    words = [
        TranscriptWord(
            word=str(item.get("word", "")).strip(),
            punctuated_word=str(item.get("punctuated_word") or item.get("word") or "").strip(),
            start=float(item.get("start", 0.0)),
            end=float(item.get("end", 0.0)),
            confidence=float(item.get("confidence", 1.0)),
        )
        for item in raw_words
        if str(item.get("word", "")).strip()
    ]

    if duration_sec <= 0.0 and words:
        duration_sec = max(0.0, words[-1].end - words[0].start)

    return TranscriptionOutput(
        transcript=transcript,
        duration_sec=round(duration_sec, 2),
        words=words,
    )
