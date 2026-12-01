"""Anthropic Claude coaching feedback service with strict Pydantic validation and retry."""

from __future__ import annotations

import json
import logging

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.schemas.attempt import FeedbackResult, MetricsResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert IELTS & English Speaking Coach.
Analyze the speaker's response using ONLY the provided transcript and deterministic delivery metrics.

STRICT RULES:
1. Judge ONLY what was actually said in the transcript. Never invent mistakes, words, or ideas.
2. Quote the speaker's exact words when giving grammar_fixes, vocab_upgrades, or citing evidence.
3. Be strict and honest, yet encouraging and constructive.
4. Note explicitly that pronunciation is estimated from ASR word-confidence scores (low-confidence words < 0.7), not acoustic phoneme analysis.
5. `stronger_answer` must be 100-130 words and built from the speaker's own ideas and perspective.
6. Return ONLY valid JSON matching the exact schema below—no markdown fences, no extra keys, no commentary.

REQUIRED JSON SCHEMA:
{
  "scores": {
    "overall": <int 0-100>,
    "pronunciation": <int 0-100>,
    "grammar": <int 0-100>,
    "fluency": <int 0-100>,
    "vocabulary": <int 0-100>,
    "relevance": <int 0-100>
  },
  "strengths": ["<strength 1>", "<strength 2>"],
  "grammar_fixes": [
    {"original": "<exact quote>", "corrected": "<corrected phrase>", "reason": "<brief explanation>"}
  ],
  "vocab_upgrades": [
    {"original": "<exact word/phrase>", "better": "<stronger alternative>", "why": "<brief reason>"}
  ],
  "upgrade_phrases": ["<natural C1/C2 phrase relevant to this answer>"],
  "answer_structure_tip": "<one actionable tip on organizing this answer>",
  "stronger_answer": "<100-130 word upgraded version using the speaker's own ideas>",
  "top_3_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}
Constraints: strengths must have exactly 2 items; grammar_fixes max 5 items; vocab_upgrades max 3 items; top_3_fixes 1 to 3 items."""


class FeedbackError(Exception):
    """Raised when LLM feedback generation or JSON validation fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _strip_code_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _mock_feedback(question: str, transcript: str, metrics: MetricsResult) -> FeedbackResult:
    """Return realistic structured coaching feedback for MOCK=true mode."""
    fluency_score = max(55, min(92, 85 - metrics.total_fillers * 3 - metrics.pauses_over_1s * 4))
    pron_score = max(60, min(95, int(round(metrics.pronunciation_confidence_avg * 100))))

    return FeedbackResult.model_validate(
        {
            "scores": {
                "overall": int(round((fluency_score + pron_score + 76 + 74 + 82) / 5)),
                "pronunciation": pron_score,
                "grammar": 76,
                "fluency": fluency_score,
                "vocabulary": 74,
                "relevance": 82,
            },
            "strengths": [
                "You answered the prompt directly with concrete daily-life examples like taking the metro to avoid morning traffic.",
                "Your pacing is clear and easy to follow, with natural transitions such as 'However' to introduce a contrast.",
            ],
            "grammar_fixes": [
                {
                    "original": "the the public transport is very convenient",
                    "corrected": "public transport is very convenient",
                    "reason": "Avoid repeating the article 'the' and drop 'the' before uncountable 'public transport' in general statements.",
                },
                {
                    "original": "gets so crowded that I have to stand the whole way",
                    "corrected": "gets so crowded that I have to stand for the entire journey",
                    "reason": "'For the entire journey' sounds more natural and formal in an IELTS response than 'the whole way'.",
                },
            ],
            "vocab_upgrades": [
                {
                    "original": "pretty busy city",
                    "better": "bustling metropolitan area",
                    "why": "Demonstrates higher-band descriptive vocabulary for urban environments.",
                },
                {
                    "original": "really bad",
                    "better": "heavily congested",
                    "why": "More precise than 'really bad' when describing rush-hour traffic.",
                },
                {
                    "original": "a lot of time",
                    "better": "a considerable amount of time",
                    "why": "Replaces informal phrasing with natural academic/professional collocation.",
                },
            ],
            "upgrade_phrases": [
                "On the whole, ...",
                "What I appreciate most is that ...",
                "That said, the main drawback is ...",
            ],
            "answer_structure_tip": (
                "Open with a direct summary sentence, give one specific benefit with an example, "
                "and close with a balanced drawback or future wish. Note: pronunciation score is "
                "estimated from ASR word-confidence scores."
            ),
            "stronger_answer": (
                "I live in a bustling city where public transport is remarkably convenient for daily "
                "commuting. On the whole, I rely on the metro to get to work because morning traffic "
                "on the main roads is heavily congested. Using the train saves me a considerable amount "
                "of time and lets me spend my commute productively by reading or listening to podcasts. "
                "That said, the main drawback is overcrowding during peak hours; sometimes the carriages "
                "become so packed that I have to stand for the entire journey. Even so, the reliability "
                "and speed of the metro make it far better than driving, and expanding train frequency "
                "at rush hour would make the system nearly ideal."
            ),
            "top_3_fixes": [
                f"Reduce filler words (detected {metrics.total_fillers}: um, uh, like, actually, I mean) by pausing silently for half a second.",
                "Enunciate multi-syllable words clearly—ASR confidence dipped on 'transport', 'convenient', and 'podcasts'.",
                "Replace general adjectives like 'pretty busy' and 'really bad' with precise collocations.",
            ],
        }
    )


async def _call_claude(
    messages: list[dict[str, str]],
    settings: Settings,
) -> str:
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": settings.anthropic_model,
        "max_tokens": 1800,
        "temperature": 0,
        "system": SYSTEM_PROMPT,
        "messages": messages,
    }

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout_sec) as client:
            response = await client.post(url, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        logger.warning("Anthropic request timed out: %s", exc)
        raise FeedbackError("Coaching feedback request timed out. Please retry.", 504) from exc
    except httpx.HTTPError as exc:
        logger.error("Anthropic network error: %s", type(exc).__name__)
        raise FeedbackError("Could not reach Anthropic coaching service.", 502) from exc

    if response.status_code == 401:
        raise FeedbackError(
            "Anthropic authentication failed. Check ANTHROPIC_API_KEY.",
            status_code=502,
        )
    if response.status_code >= 400:
        logger.error("Anthropic API returned status %s", response.status_code)
        raise FeedbackError(
            f"Anthropic feedback generation failed (HTTP {response.status_code}).",
            status_code=502,
        )

    data = response.json()
    content_blocks = data.get("content", [])
    text_parts = [
        block.get("text", "")
        for block in content_blocks
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    return "\n".join(text_parts).strip()


async def generate_feedback(
    question: str,
    transcript: str,
    metrics: MetricsResult,
    settings: Settings,
) -> FeedbackResult:
    """Generate and validate structured coaching feedback from Claude (with 1 retry)."""
    if settings.mock_mode:
        logger.info("MOCK mode enabled: returning sample coaching feedback.")
        return _mock_feedback(question, transcript, metrics)

    if not settings.anthropic_api_key or settings.anthropic_api_key.startswith("your_"):
        raise FeedbackError(
            "ANTHROPIC_API_KEY is not configured. Set it in .env or enable MOCK=true.",
            status_code=500,
        )

    metrics_summary = metrics.model_dump(exclude={"annotated_words"})
    user_prompt = (
        f"QUESTION:\n{question}\n\n"
        f"TRANSCRIPT:\n{transcript}\n\n"
        f"DETERMINISTIC_METRICS:\n{json.dumps(metrics_summary, indent=2)}\n\n"
        "Return ONLY valid JSON matching the required schema."
    )

    messages: list[dict[str, str]] = [{"role": "user", "content": user_prompt}]

    last_error = ""
    for attempt_num in range(2):
        raw_text = await _call_claude(messages, settings)
        cleaned = _strip_code_fences(raw_text)
        try:
            parsed = json.loads(cleaned)
            return FeedbackResult.model_validate(parsed)
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = str(exc)
            logger.warning(
                "LLM feedback JSON validation failed on attempt %d: %s",
                attempt_num + 1,
                last_error[:200],
            )
            if attempt_num == 0:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous output was invalid JSON or failed schema validation:\n"
                            f"{last_error}\n"
                            "Return ONLY corrected, valid JSON matching the exact schema."
                        ),
                    }
                )

    raise FeedbackError(
        f"Coach returned invalid JSON after retry. Please try again. ({last_error[:160]})",
        status_code=502,
    )
