"""Deterministic speech delivery metrics computed in Python."""

from __future__ import annotations

import re
from typing import Literal

from app.schemas.attempt import MetricsResult, TranscriptWord

FILLER_SOUNDS = ("um", "uh", "er", "hmm")
SINGLE_FILLER_PHRASES = ("like", "so", "actually", "basically")
MULTI_FILLER_PHRASES = (("you", "know"), ("i", "mean"))
LOW_CONFIDENCE_THRESHOLD = 0.7
PAUSE_THRESHOLD_SEC = 1.0

_STRIP_PUNCT_RE = re.compile(r"^[^\w']+|[^\w']+$")


def _normalize_token(text: str) -> str:
    """Lowercase and strip surrounding punctuation while preserving apostrophes."""
    return _STRIP_PUNCT_RE.sub("", text.lower())


def _canonical_filler_sound(token: str) -> str | None:
    """Map elongated filler sounds (e.g. 'umm', 'uhh') to canonical keys."""
    if re.fullmatch(r"u+m+", token):
        return "um"
    if re.fullmatch(r"u+h+", token):
        return "uh"
    if re.fullmatch(r"e+r+m*", token):
        return "er"
    if re.fullmatch(r"h+m+", token):
        return "hmm"
    return None


def _wpm_verdict(wpm: float) -> Literal["slow", "good", "fast"]:
    if wpm < 110.0:
        return "slow"
    if wpm <= 160.0:
        return "good"
    return "fast"


def _detect_repeated_phrases(norm_words: list[str]) -> list[str]:
    """Detect consecutive repeated single words and 2- to 3-word phrases."""
    repeats: list[str] = []
    seen: set[str] = set()
    n = len(norm_words)
    i = 0
    while i < n:
        matched = False
        for size in (3, 2, 1):
            if i + 2 * size <= n:
                chunk_a = norm_words[i : i + size]
                chunk_b = norm_words[i + size : i + 2 * size]
                if all(chunk_a) and chunk_a == chunk_b:
                    phrase = " ".join(chunk_a)
                    if phrase not in seen:
                        repeats.append(phrase)
                        seen.add(phrase)
                    i += 2 * size
                    matched = True
                    break
        if not matched:
            i += 1
    return repeats


def _detect_false_starts(words: list[TranscriptWord], norm_words: list[str]) -> list[str]:
    """Detect self-corrections and false starts from punctuation dashes and restarts."""
    false_starts: list[str] = []
    seen: set[str] = set()

    for idx, word in enumerate(words):
        pw = word.punctuated_word
        # Dash-marked self-corrections (e.g., "I— I went" or "we-")
        if ("—" in pw or "--" in pw or pw.endswith("-")) and idx + 1 < len(words):
            snippet = f"{pw} {words[idx + 1].punctuated_word}".strip()
            if snippet not in seen:
                false_starts.append(snippet)
                seen.add(snippet)

    # Pronoun/auxiliary contraction restarts (e.g., "I I'm", "it it's", "we we're")
    for idx in range(len(norm_words) - 1):
        cur, nxt = norm_words[idx], norm_words[idx + 1]
        if cur and nxt.startswith(f"{cur}'"):
            snippet = f"{words[idx].punctuated_word} {words[idx + 1].punctuated_word}"
            if snippet not in seen:
                false_starts.append(snippet)
                seen.add(snippet)

    return false_starts


def compute_metrics(
    transcript: str,
    duration_sec: float,
    words: list[TranscriptWord] | None = None,
) -> MetricsResult:
    """Compute all deterministic speech delivery metrics from transcript and word timestamps."""
    word_list = [w.model_copy() for w in (words or [])]

    # Fallback if only raw transcript text is provided (e.g. unit tests)
    if not word_list and transcript.strip():
        word_list = [
            TranscriptWord(
                word=_normalize_token(tok),
                punctuated_word=tok,
                start=0.0,
                end=0.0,
                confidence=1.0,
            )
            for tok in transcript.split()
            if _normalize_token(tok)
        ]

    norm_words = [_normalize_token(w.word or w.punctuated_word) for w in word_list]
    valid_indices = [i for i, tok in enumerate(norm_words) if tok]
    total_words = len(valid_indices)

    effective_duration = float(duration_sec)
    if effective_duration <= 0.0 and len(word_list) >= 2:
        effective_duration = max(0.0, word_list[-1].end - word_list[0].start)

    wpm = round((total_words / effective_duration) * 60.0, 1) if effective_duration > 0 else 0.0
    verdict = _wpm_verdict(wpm)

    filler_sounds: dict[str, int] = {}
    filler_phrases: dict[str, int] = {}

    # Scan multi-word filler phrases first so they are not double-counted
    i = 0
    while i < len(word_list):
        tok = norm_words[i]
        if not tok:
            i += 1
            continue

        matched_multi = False
        if i + 1 < len(word_list):
            pair = (tok, norm_words[i + 1])
            if pair in MULTI_FILLER_PHRASES:
                phrase = f"{pair[0]} {pair[1]}"
                filler_phrases[phrase] = filler_phrases.get(phrase, 0) + 1
                word_list[i].is_filler = True
                word_list[i + 1].is_filler = True
                i += 2
                matched_multi = True
        if matched_multi:
            continue

        sound = _canonical_filler_sound(tok)
        if sound in FILLER_SOUNDS:
            filler_sounds[sound] = filler_sounds.get(sound, 0) + 1
            word_list[i].is_filler = True
        elif tok in SINGLE_FILLER_PHRASES:
            filler_phrases[tok] = filler_phrases.get(tok, 0) + 1
            word_list[i].is_filler = True

        i += 1

    total_fillers = sum(filler_sounds.values()) + sum(filler_phrases.values())

    clean_norm_words = [norm_words[idx] for idx in valid_indices]
    repeated_phrases = _detect_repeated_phrases(clean_norm_words)
    false_starts = _detect_false_starts(word_list, norm_words)

    pauses_over_1s = 0
    longest_pause_sec = 0.0
    for idx in range(len(word_list) - 1):
        gap = word_list[idx + 1].start - word_list[idx].end
        if gap > PAUSE_THRESHOLD_SEC:
            pauses_over_1s += 1
            if gap > longest_pause_sec:
                longest_pause_sec = gap

    low_confidence_words: list[str] = []
    confidences: list[float] = []
    for idx in valid_indices:
        w = word_list[idx]
        confidences.append(w.confidence)
        if w.confidence < LOW_CONFIDENCE_THRESHOLD:
            w.is_low_confidence = True
            low_confidence_words.append(norm_words[idx])

    avg_conf = round(sum(confidences) / len(confidences), 3) if confidences else 0.0

    return MetricsResult(
        total_words=total_words,
        duration_sec=round(effective_duration, 2),
        words_per_minute=wpm,
        wpm_verdict=verdict,
        filler_sounds=filler_sounds,
        filler_phrases=filler_phrases,
        total_fillers=total_fillers,
        repeated_phrases=repeated_phrases,
        false_starts=false_starts,
        pauses_over_1s=pauses_over_1s,
        longest_pause_sec=round(longest_pause_sec, 2),
        low_confidence_words=low_confidence_words,
        low_confidence_count=len(low_confidence_words),
        pronunciation_confidence_avg=avg_conf,
        annotated_words=word_list,
    )
