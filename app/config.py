"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the AI English Speaking Coach."""

    deepgram_api_key: str
    anthropic_api_key: str
    mock_mode: bool
    deepgram_model: str
    anthropic_model: str
    database_url: str
    audio_dir: Path
    questions_path: Path
    max_audio_bytes: int
    http_timeout_sec: float
    log_level: str


def get_settings() -> Settings:
    """Build settings from environment variables with safe defaults."""
    audio_dir_raw = os.getenv("AUDIO_DIR", str(BASE_DIR / "data" / "audio"))
    audio_dir = Path(audio_dir_raw)
    if not audio_dir.is_absolute():
        audio_dir = (BASE_DIR / audio_dir).resolve()

    db_url = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'coach.db'}")

    return Settings(
        deepgram_api_key=os.getenv("DEEPGRAM_API_KEY", "").strip(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        mock_mode=_parse_bool(os.getenv("MOCK"), default=False),
        deepgram_model=os.getenv("DEEPGRAM_MODEL", "nova-2").strip() or "nova-2",
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest").strip()
        or "claude-3-5-sonnet-latest",
        database_url=db_url,
        audio_dir=audio_dir,
        questions_path=BASE_DIR / "data" / "questions.json",
        max_audio_bytes=10 * 1024 * 1024,  # 10 MB
        http_timeout_sec=45.0,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )


def configure_logging(level: str = "INFO") -> None:
    """Configure application logging without leaking secrets."""
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    # Prevent httpx from logging full headers or request URLs with query params if any
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
