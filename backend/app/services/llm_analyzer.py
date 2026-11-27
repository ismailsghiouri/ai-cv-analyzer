"""Qualitative CV analysis by Claude: summary, strengths, recommendations, interview questions.

Claude receives the CV, the job offer and the matcher results, and answers with JSON
constrained by structured outputs and validated against `LLMAnalysis`. Some constraints
(exactly 8 questions, every question category present) cannot be expressed in the
structured-output schema and are only checked client-side, so a response that fails
validation is retried once before giving up.

The system prompt lives in `app/prompts/analysis.md`.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Final

import anthropic
from pydantic import ValidationError

from app.core.config import get_settings
from app.models.analysis import LLMAnalysis
from app.models.match import MatchResult
from app.models.skill import Skill

logger = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
# Thinking is always on with this model; effort is the knob. Medium keeps latency
# reasonable for an interactive request while leaving room to reason about the gaps.
EFFORT: Final = "medium"
MAX_TOKENS = 16000
# Total attempts when the response does not validate: the first call plus one retry.
MAX_ATTEMPTS = 2

# On a safety-classifier refusal, the API re-runs the request on a fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "analysis.md"


class LLMAnalysisError(Exception):
    """Base class for LLM analysis failures.

    `code` is a stable identifier the API layer reports to the frontend.
    """

    code: str = "llm_error"


class MissingAPIKeyError(LLMAnalysisError):
    """`ANTHROPIC_API_KEY` is not configured."""

    code = "llm_unavailable"


class LLMTimeoutError(LLMAnalysisError):
    """Claude did not answer within the configured timeout."""

    code = "llm_timeout"


class InvalidLLMResponseError(LLMAnalysisError):
    """Claude's answer still did not match `LLMAnalysis` after the retry."""

    code = "llm_invalid_response"


class LLMServiceError(LLMAnalysisError):
    """The Anthropic API could not be reached or returned an error."""

    code = "llm_service_error"


@lru_cache(maxsize=1)
def load_system_prompt() -> str:
    """Return the system prompt, read once from `app/prompts/analysis.md`."""
    return PROMPT_PATH.read_text(encoding="utf-8")


def _format_skills(skills: list[Skill]) -> str:
    return ", ".join(skill.name for skill in skills) if skills else "(none)"


def build_user_message(cv_text: str, job_offer_text: str, match: MatchResult) -> str:
    """Assemble the user turn: the two documents first, then the matcher results."""
    return (
        f"<cv>\n{cv_text}\n</cv>\n\n"
        f"<job_offer>\n{job_offer_text}\n</job_offer>\n\n"
        "<match_results>\n"
        f"Match score: {match.score}/100\n"
        f"Offer skills found in the CV: {_format_skills(match.matched_skills)}\n"
        f"Offer skills missing from the CV: {_format_skills(match.missing_skills)}\n"
        "</match_results>"
    )


class LLMAnalyzer:
    """Asks Claude for the qualitative part of the analysis."""

    def __init__(self, client: anthropic.AsyncAnthropic) -> None:
        self._client = client

    async def analyze(self, cv_text: str, job_offer_text: str, match: MatchResult) -> LLMAnalysis:
        """Return Claude's analysis of the CV for this job offer.

        Raises:
            LLMTimeoutError: the API did not answer in time.
            InvalidLLMResponseError: the response did not validate, twice.
            LLMServiceError: any other API or network failure.
        """
        user_message = build_user_message(cv_text, job_offer_text, match)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return await self._request(user_message)
            except InvalidLLMResponseError as exc:
                logger.warning(
                    "Invalid LLM response (attempt %d/%d): %s", attempt, MAX_ATTEMPTS, exc
                )
                if attempt == MAX_ATTEMPTS:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    async def _request(self, user_message: str) -> LLMAnalysis:
        try:
            response = await self._client.beta.messages.parse(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=load_system_prompt(),
                messages=[{"role": "user", "content": user_message}],
                output_config={"effort": EFFORT},
                output_format=LLMAnalysis,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except ValidationError as exc:
            # Raised by the SDK while parsing the text block: malformed JSON (for instance
            # cut off by max_tokens) or a constraint the schema could not enforce.
            raise InvalidLLMResponseError(str(exc)) from exc
        except anthropic.APITimeoutError as exc:
            raise LLMTimeoutError("The Anthropic API timed out") from exc
        except anthropic.APIStatusError as exc:
            raise LLMServiceError(
                f"Anthropic API error {exc.status_code} (request id: {exc.request_id})"
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMServiceError("Could not reach the Anthropic API") from exc

        if response.stop_reason != "end_turn":
            raise InvalidLLMResponseError(f"Unexpected stop reason: {response.stop_reason}")
        analysis = response.parsed_output
        if analysis is None:
            raise InvalidLLMResponseError("The response has no JSON text block")
        return analysis


@lru_cache(maxsize=1)
def get_llm_analyzer() -> LLMAnalyzer:
    """Return the shared analyzer, built from the settings.

    Raises:
        MissingAPIKeyError: `ANTHROPIC_API_KEY` is not set.
    """
    settings = get_settings()
    api_key = settings.anthropic_api_key
    if api_key is None or not api_key.get_secret_value().strip():
        raise MissingAPIKeyError("ANTHROPIC_API_KEY is not set")
    client = anthropic.AsyncAnthropic(
        api_key=api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        # Timeouts are retried by the SDK too: keep the worst case to two timeouts.
        max_retries=1,
    )
    return LLMAnalyzer(client)
