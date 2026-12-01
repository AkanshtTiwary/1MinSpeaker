"""Analysis and question bank endpoints (POST /api/analyze, GET /api/questions)."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models.attempt import Attempt
from app.routers.attempts import build_comparison
from app.schemas.attempt import AttemptDetailResponse, QuestionItem
from app.services.feedback import FeedbackError, generate_feedback
from app.services.metrics import compute_metrics
from app.services.transcription import TranscriptionError, transcribe_audio

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["analyze"])

ALLOWED_EXTENSIONS = {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".mp4", ".mpeg", ".aac"}
ALLOWED_MIME_PREFIXES = ("audio/", "video/webm", "video/mp4")
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _sanitize_filename(original_name: str | None) -> str:
    """Produce a safe, unique filename with an allowed audio extension."""
    raw_name = Path(original_name or "recording.webm").name
    cleaned = _SAFE_FILENAME_RE.sub("_", raw_name).strip("._") or "recording.webm"
    ext = Path(cleaned).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".webm"
        cleaned = f"{Path(cleaned).stem}{ext}"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]
    return f"{stamp}_{token}_{cleaned}"


def _validate_audio_upload(upload: UploadFile) -> str:
    """Validate uploaded audio MIME type and file extension."""
    ext = Path(upload.filename or "").suffix.lower()
    content_type = (upload.content_type or "").split(";")[0].strip().lower()

    mime_ok = any(content_type.startswith(prefix) for prefix in ALLOWED_MIME_PREFIXES)
    ext_ok = ext in ALLOWED_EXTENSIONS

    if not mime_ok and not ext_ok:
        raise HTTPException(
            status_code=415,
            detail=(
                "Unsupported audio format. Please upload WEBM, WAV, MP3, M4A, or OGG audio."
            ),
        )
    return content_type or "audio/webm"


@router.get("/questions", response_model=list[QuestionItem])
def get_questions(settings: Settings = Depends(get_settings)) -> list[QuestionItem]:
    """Return the IELTS-style question bank."""
    if not settings.questions_path.exists():
        raise HTTPException(status_code=500, detail="Question bank file not found.")
    with settings.questions_path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return [QuestionItem.model_validate(item) for item in raw]


@router.post("/analyze", response_model=AttemptDetailResponse)
async def analyze_speaking(
    question: str = Form(...),
    audio: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AttemptDetailResponse:
    """Transcribe audio, compute delivery metrics, generate LLM feedback, and save attempt."""
    clean_question = question.strip()
    if not clean_question:
        raise HTTPException(status_code=400, detail="Please enter or select a question.")

    content_type = _validate_audio_upload(audio)

    # Read up to max_audio_bytes + 1 to enforce the 10 MB limit safely.
    audio_bytes = await audio.read(settings.max_audio_bytes + 1)
    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded audio file is empty. Please record your answer and try again.",
        )
    if len(audio_bytes) > settings.max_audio_bytes:
        raise HTTPException(
            status_code=413,
            detail="Audio file exceeds the 10 MB limit. Please keep recordings under 2 minutes.",
        )

    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _sanitize_filename(audio.filename)
    audio_file_path = settings.audio_dir / safe_name
    audio_file_path.write_bytes(audio_bytes)
    logger.info("Saved audio upload (%d bytes) to %s", len(audio_bytes), safe_name)

    try:
        transcription = await transcribe_audio(audio_bytes, content_type, settings)
    except TranscriptionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    metrics = compute_metrics(
        transcript=transcription.transcript,
        duration_sec=transcription.duration_sec,
        words=transcription.words,
    )

    try:
        feedback = await generate_feedback(
            question=clean_question,
            transcript=transcription.transcript,
            metrics=metrics,
            settings=settings,
        )
    except FeedbackError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    prev_attempt = db.query(Attempt).order_by(desc(Attempt.id)).first()
    comparison = build_comparison(metrics, feedback, prev_attempt)

    attempt = Attempt(
        question=clean_question,
        audio_path=str(audio_file_path),
        duration_sec=metrics.duration_sec,
        transcript=transcription.transcript,
        metrics_json=metrics.model_dump_json(),
        feedback_json=feedback.model_dump_json(),
        overall_score=feedback.scores.overall,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    return AttemptDetailResponse(
        id=attempt.id,
        created_at=attempt.created_at,
        question=attempt.question,
        duration_sec=attempt.duration_sec,
        transcript=attempt.transcript,
        metrics=metrics,
        feedback=feedback,
        overall_score=attempt.overall_score,
        comparison=comparison,
    )
