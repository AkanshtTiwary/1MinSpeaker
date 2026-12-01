"""Pydantic v2 schemas for transcription, metrics, LLM feedback, and API payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class QuestionItem(BaseModel):
    """An IELTS-style speaking prompt."""

    id: int
    part: str
    topic: str
    question: str


class TranscriptWord(BaseModel):
    """Word-level ASR token with timing and confidence metadata."""

    word: str
    punctuated_word: str
    start: float
    end: float
    confidence: float
    is_filler: bool = False
    is_low_confidence: bool = False


class MetricsResult(BaseModel):
    """Deterministic delivery metrics computed in Python."""

    total_words: int = Field(ge=0)
    duration_sec: float = Field(ge=0.0)
    words_per_minute: float = Field(ge=0.0)
    wpm_verdict: Literal["slow", "good", "fast"]
    filler_sounds: dict[str, int] = Field(default_factory=dict)
    filler_phrases: dict[str, int] = Field(default_factory=dict)
    total_fillers: int = Field(ge=0)
    repeated_phrases: list[str] = Field(default_factory=list)
    false_starts: list[str] = Field(default_factory=list)
    pauses_over_1s: int = Field(ge=0)
    longest_pause_sec: float = Field(ge=0.0)
    low_confidence_words: list[str] = Field(default_factory=list)
    low_confidence_count: int = Field(ge=0)
    pronunciation_confidence_avg: float = Field(ge=0.0, le=1.0)
    annotated_words: list[TranscriptWord] = Field(default_factory=list)


class FeedbackScores(BaseModel):
    """Subscores returned by the LLM coach (0-100)."""

    overall: int = Field(ge=0, le=100)
    pronunciation: int = Field(ge=0, le=100)
    grammar: int = Field(ge=0, le=100)
    fluency: int = Field(ge=0, le=100)
    vocabulary: int = Field(ge=0, le=100)
    relevance: int = Field(ge=0, le=100)


class GrammarFix(BaseModel):
    """A specific grammar correction grounded in the speaker's transcript."""

    original: str
    corrected: str
    reason: str


class VocabUpgrade(BaseModel):
    """A vocabulary upgrade suggestion based on a word/phrase the speaker used."""

    original: str
    better: str
    why: str


class FeedbackResult(BaseModel):
    """Strict structured coaching feedback returned by the LLM."""

    scores: FeedbackScores
    strengths: list[str] = Field(min_length=2, max_length=2)
    grammar_fixes: list[GrammarFix] = Field(default_factory=list, max_length=5)
    vocab_upgrades: list[VocabUpgrade] = Field(default_factory=list, max_length=3)
    upgrade_phrases: list[str] = Field(default_factory=list)
    answer_structure_tip: str
    stronger_answer: str
    top_3_fixes: list[str] = Field(min_length=1, max_length=3)

    @field_validator("strengths")
    @classmethod
    def _non_empty_strengths(cls, items: list[str]) -> list[str]:
        if any(not item.strip() for item in items):
            raise ValueError("strengths must not contain empty strings")
        return items


class ComparisonResult(BaseModel):
    """Delta comparison against the immediately preceding attempt."""

    previous_attempt_id: int
    overall_delta: int
    score_deltas: dict[str, int]
    wpm_delta: float
    wpm_improved: bool
    fillers_delta: int
    fillers_improved: bool


class AttemptListItem(BaseModel):
    """Summary row for the History view."""

    id: int
    created_at: datetime
    question: str
    duration_sec: float
    overall_score: int
    scores: FeedbackScores
    words_per_minute: float
    total_fillers: int


class AttemptDetailResponse(BaseModel):
    """Full attempt payload returned by POST /api/analyze and GET /api/attempts/{id}."""

    id: int
    created_at: datetime
    question: str
    duration_sec: float
    transcript: str
    metrics: MetricsResult
    feedback: FeedbackResult
    overall_score: int
    comparison: ComparisonResult | None = None
