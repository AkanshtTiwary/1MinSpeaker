"""Speech-to-text transcription service."""

from app.services.transcription import TranscriptionError, TranscriptionOutput, transcribe_audio

__all__ = ["TranscriptionError", "TranscriptionOutput", "transcribe_audio"]
