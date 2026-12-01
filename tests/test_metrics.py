"""Unit tests for deterministic speech delivery metrics."""

from __future__ import annotations

from app.schemas.attempt import TranscriptWord
from app.services.metrics import compute_metrics


def _make_word(
    text: str,
    start: float,
    end: float,
    confidence: float = 0.98,
    punctuated: str | None = None,
) -> TranscriptWord:
    return TranscriptWord(
        word=text,
        punctuated_word=punctuated or text,
        start=start,
        end=end,
        confidence=confidence,
    )


def test_empty_transcript_edge_case() -> None:
    result = compute_metrics(transcript="", duration_sec=0.0, words=[])
    assert result.total_words == 0
    assert result.duration_sec == 0.0
    assert result.words_per_minute == 0.0
    assert result.wpm_verdict == "slow"
    assert result.total_fillers == 0
    assert result.repeated_phrases == []
    assert result.false_starts == []
    assert result.pauses_over_1s == 0
    assert result.low_confidence_words == []
    assert result.pronunciation_confidence_avg == 0.0


def test_no_fillers_and_good_wpm() -> None:
    # 13 words in 6 seconds => 130 WPM ("good")
    text = "I enjoy reading science fiction novels because they spark creativity and curiosity."
    result = compute_metrics(transcript=text, duration_sec=6.0)
    assert result.total_words == 12
    assert result.words_per_minute == 120.0
    assert result.wpm_verdict == "good"
    assert result.total_fillers == 0
    assert result.filler_sounds == {}
    assert result.filler_phrases == {}
    assert result.repeated_phrases == []


def test_wpm_verdicts_slow_and_fast() -> None:
    slow = compute_metrics(transcript="one two three four five", duration_sec=10.0)
    assert slow.words_per_minute == 30.0
    assert slow.wpm_verdict == "slow"

    fast = compute_metrics(
        transcript=" ".join(["word"] * 30),
        duration_sec=10.0,
    )
    assert fast.words_per_minute == 180.0
    assert fast.wpm_verdict == "fast"


def test_filler_sounds_and_phrases_without_double_counting() -> None:
    transcript = "Um, I actually think, you know, like, uh, I mean it is basically er hmm fine so."
    result = compute_metrics(transcript=transcript, duration_sec=12.0)

    assert result.filler_sounds == {"um": 1, "uh": 1, "er": 1, "hmm": 1}
    assert result.filler_phrases == {
        "actually": 1,
        "you know": 1,
        "like": 1,
        "i mean": 1,
        "basically": 1,
        "so": 1,
    }
    assert result.total_fillers == 10
    filler_tokens = [w for w in result.annotated_words if w.is_filler]
    # "you know" (2) + "i mean" (2) + 8 single-word fillers = 12 tokens
    assert len(filler_tokens) == 12


def test_repeated_words_and_phrases() -> None:
    transcript = "The the city is very clean and I think I think we should protect it."
    result = compute_metrics(transcript=transcript, duration_sec=10.0)
    assert "the" in result.repeated_phrases
    assert "i think" in result.repeated_phrases


def test_false_starts_detection() -> None:
    words = [
        _make_word("I", 0.0, 0.2, punctuated="I—"),
        _make_word("I", 0.3, 0.4),
        _make_word("went", 0.45, 0.7),
        _make_word("we", 0.8, 0.9),
        _make_word("we're", 0.95, 1.2),
        _make_word("ready", 1.25, 1.6),
    ]
    result = compute_metrics(
        transcript="I— I went we we're ready",
        duration_sec=2.0,
        words=words,
    )
    assert "I— I" in result.false_starts
    assert "we we're" in result.false_starts


def test_pauses_and_low_confidence_words() -> None:
    words = [
        _make_word("Public", 0.1, 0.5, confidence=0.95),
        _make_word("transportation", 0.55, 1.1, confidence=0.62),
        _make_word("is", 2.4, 2.6, confidence=0.99),  # 1.3s pause
        _make_word("convenient", 4.1, 4.7, confidence=0.68),  # 1.5s pause
    ]
    result = compute_metrics(
        transcript="Public transportation is convenient",
        duration_sec=5.0,
        words=words,
    )
    assert result.pauses_over_1s == 2
    assert result.longest_pause_sec == 1.5
    assert result.low_confidence_words == ["transportation", "convenient"]
    assert result.low_confidence_count == 2
    assert result.annotated_words[1].is_low_confidence is True
    assert result.annotated_words[3].is_low_confidence is True
