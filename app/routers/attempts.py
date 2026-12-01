"""Comparison helper and history endpoints (GET /api/attempts, GET /api/attempts/{id})."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.attempt import Attempt
from app.schemas.attempt import (
    AttemptDetailResponse,
    AttemptListItem,
    ComparisonResult,
    FeedbackResult,
    MetricsResult,
)

router = APIRouter(prefix="/api", tags=["attempts"])


def _wpm_distance_from_ideal(wpm: float) -> float:
    """Distance from the ideal 110-160 WPM band (0 inside band)."""
    if wpm < 110.0:
        return 110.0 - wpm
    if wpm > 160.0:
        return wpm - 160.0
    return 0.0


def build_comparison(
    current_metrics: MetricsResult,
    current_feedback: FeedbackResult,
    prev_attempt: Attempt | None,
) -> ComparisonResult | None:
    """Compare current attempt against the immediately preceding attempt."""
    if prev_attempt is None:
        return None

    prev_metrics = MetricsResult.model_validate_json(prev_attempt.metrics_json)
    prev_feedback = FeedbackResult.model_validate_json(prev_attempt.feedback_json)

    cur_scores = current_feedback.scores.model_dump()
    prev_scores = prev_feedback.scores.model_dump()
    score_deltas = {k: int(cur_scores[k]) - int(prev_scores[k]) for k in cur_scores}

    wpm_delta = round(current_metrics.words_per_minute - prev_metrics.words_per_minute, 1)
    cur_dist = _wpm_distance_from_ideal(current_metrics.words_per_minute)
    prev_dist = _wpm_distance_from_ideal(prev_metrics.words_per_minute)
    if cur_dist != prev_dist:
        wpm_improved = cur_dist < prev_dist
    else:
        # Both inside [110, 160]: closer to 135 WPM midpoint is slightly better
        wpm_improved = abs(current_metrics.words_per_minute - 135.0) <= abs(
            prev_metrics.words_per_minute - 135.0
        )

    fillers_delta = current_metrics.total_fillers - prev_metrics.total_fillers
    fillers_improved = fillers_delta < 0

    return ComparisonResult(
        previous_attempt_id=prev_attempt.id,
        overall_delta=score_deltas["overall"],
        score_deltas=score_deltas,
        wpm_delta=wpm_delta,
        wpm_improved=wpm_improved,
        fillers_delta=fillers_delta,
        fillers_improved=fillers_improved,
    )


@router.get("/attempts", response_model=list[AttemptListItem])
def list_attempts(db: Session = Depends(get_db)) -> list[AttemptListItem]:
    """Return all saved speaking attempts ordered newest first."""
    rows = db.query(Attempt).order_by(desc(Attempt.created_at), desc(Attempt.id)).all()
    items: list[AttemptListItem] = []
    for row in rows:
        metrics_dict = json.loads(row.metrics_json)
        feedback = FeedbackResult.model_validate_json(row.feedback_json)
        items.append(
            AttemptListItem(
                id=row.id,
                created_at=row.created_at,
                question=row.question,
                duration_sec=row.duration_sec,
                overall_score=row.overall_score,
                scores=feedback.scores,
                words_per_minute=float(metrics_dict.get("words_per_minute", 0.0)),
                total_fillers=int(metrics_dict.get("total_fillers", 0)),
            )
        )
    return items


@router.get("/attempts/{attempt_id}", response_model=AttemptDetailResponse)
def get_attempt(attempt_id: int, db: Session = Depends(get_db)) -> AttemptDetailResponse:
    """Return full analysis details for a single attempt, including comparison."""
    row = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Attempt not found.")

    metrics = MetricsResult.model_validate_json(row.metrics_json)
    feedback = FeedbackResult.model_validate_json(row.feedback_json)

    prev_row = (
        db.query(Attempt)
        .filter(Attempt.id < row.id)
        .order_by(desc(Attempt.id))
        .first()
    )
    comparison = build_comparison(metrics, feedback, prev_row)

    return AttemptDetailResponse(
        id=row.id,
        created_at=row.created_at,
        question=row.question,
        duration_sec=row.duration_sec,
        transcript=row.transcript,
        metrics=metrics,
        feedback=feedback,
        overall_score=row.overall_score,
        comparison=comparison,
    )
