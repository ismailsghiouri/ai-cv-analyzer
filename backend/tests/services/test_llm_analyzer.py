from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import anthropic
import httpx2
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import get_settings
from app.models.analysis import (
    INTERVIEW_QUESTION_COUNT,
    InterviewQuestion,
    LLMAnalysis,
    QuestionCategory,
    Recommendation,
    RecommendationPriority,
)
from app.models.match import MatchResult, MatchScoreBreakdown, SectionSubScore, SubScore
from app.models.skill import Skill, SkillCategory
from app.services import llm_analyzer
from app.services.llm_analyzer import (
    MODEL,
    InvalidLLMResponseError,
    LLMAnalyzer,
    LLMServiceError,
    LLMTimeoutError,
    MissingAPIKeyError,
    build_user_message,
    get_llm_analyzer,
    load_system_prompt,
)

CV_TEXT = "Développeur Python, 3 ans chez Acme : API FastAPI, PostgreSQL."
JOB_OFFER_TEXT = "Nous recherchons un développeur backend Python maîtrisant Kubernetes."
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def make_match() -> MatchResult:
    sub_score = SubScore(score=60, weight=0.5)
    return MatchResult(
        score=62,
        breakdown=MatchScoreBreakdown(
            skills_coverage=sub_score,
            semantic_similarity=SubScore(score=70, weight=0.3),
            section_similarity=SectionSubScore(
                score=50, weight=0.2, cv_experience_found=True, job_missions_found=False
            ),
        ),
        matched_skills=[
            Skill(name="Python", category=SkillCategory.PROGRAMMING_LANGUAGES, occurrences=2)
        ],
        missing_skills=[Skill(name="Kubernetes", category=SkillCategory.DEVOPS, occurrences=1)],
    )


def make_analysis() -> LLMAnalysis:
    categories = [QuestionCategory.TECHNICAL] * 4 + [
        QuestionCategory.BEHAVIORAL,
        QuestionCategory.BEHAVIORAL,
        QuestionCategory.WEAKNESS,
        QuestionCategory.WEAKNESS,
    ]
    return LLMAnalysis(
        summary="Profil backend solide. Il manque Kubernetes.",
        strengths=["3 ans d'API FastAPI"],
        recommendations=[
            Recommendation(
                cv_section="Expérience",
                issue="Résultats non chiffrés",
                suggestion="Ajouter [nombre de requêtes par jour] à l'expérience Acme",
                priority=RecommendationPriority.HIGH,
            )
        ],
        interview_questions=[
            InterviewQuestion(category=category, question=f"Question {i}", answer_tip="Conseil")
            for i, category in enumerate(categories)
        ],
    )


def make_response(analysis: LLMAnalysis | None, stop_reason: str = "end_turn") -> Any:
    """Minimal stand-in for `ParsedBetaMessage`: only the attributes the service reads."""
    return SimpleNamespace(parsed_output=analysis, stop_reason=stop_reason)


def validation_error() -> ValidationError:
    try:
        LLMAnalysis.model_validate_json('{"summary": "tronqué')
    except ValidationError as exc:
        return exc
    raise AssertionError("expected a ValidationError")


def make_analyzer(parse: AsyncMock) -> LLMAnalyzer:
    client = anthropic.AsyncAnthropic(api_key="test-key", max_retries=0)
    client.beta.messages.parse = parse  # type: ignore[method-assign]
    return LLMAnalyzer(client)


async def test_analyze_returns_the_parsed_analysis() -> None:
    expected = make_analysis()
    parse = AsyncMock(return_value=make_response(expected))

    result = await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())

    assert result == expected
    parse.assert_awaited_once()
    kwargs = parse.await_args.kwargs
    assert kwargs["model"] == MODEL
    assert kwargs["output_format"] is LLMAnalysis
    assert kwargs["system"] == load_system_prompt()
    assert kwargs["fallbacks"] == "default"


async def test_request_contains_cv_offer_and_match_results() -> None:
    parse = AsyncMock(return_value=make_response(make_analysis()))

    await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())

    content = parse.await_args.kwargs["messages"][0]["content"]
    assert f"<cv>\n{CV_TEXT}\n</cv>" in content
    assert f"<job_offer>\n{JOB_OFFER_TEXT}\n</job_offer>" in content
    assert "Match score: 62/100" in content
    assert "Offer skills missing from the CV: Kubernetes" in content
    assert "Offer skills found in the CV: Python" in content


def test_user_message_handles_empty_skill_lists() -> None:
    match = make_match().model_copy(update={"matched_skills": [], "missing_skills": []})

    message = build_user_message(CV_TEXT, JOB_OFFER_TEXT, match)

    assert "Offer skills found in the CV: (none)" in message
    assert "Offer skills missing from the CV: (none)" in message


def test_system_prompt_forbids_invention_and_sets_the_language() -> None:
    prompt = load_system_prompt()

    assert "Never invent an experience" in prompt
    assert "language the job offer is written in" in prompt


async def test_invalid_json_is_retried_once() -> None:
    expected = make_analysis()
    parse = AsyncMock(side_effect=[validation_error(), make_response(expected)])

    result = await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())

    assert result == expected
    assert parse.await_count == 2


async def test_invalid_json_twice_raises() -> None:
    parse = AsyncMock(side_effect=[validation_error(), validation_error()])

    with pytest.raises(InvalidLLMResponseError):
        await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())
    assert parse.await_count == 2


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
async def test_incomplete_response_is_retried(stop_reason: str) -> None:
    expected = make_analysis()
    parse = AsyncMock(
        side_effect=[make_response(None, stop_reason=stop_reason), make_response(expected)]
    )

    result = await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())

    assert result == expected
    assert parse.await_count == 2


async def test_missing_parsed_output_is_invalid() -> None:
    parse = AsyncMock(return_value=make_response(None))

    with pytest.raises(InvalidLLMResponseError):
        await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())


async def test_timeout_raises_without_retrying() -> None:
    parse = AsyncMock(side_effect=anthropic.APITimeoutError(request=REQUEST))

    with pytest.raises(LLMTimeoutError):
        await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())
    parse.assert_awaited_once()


async def test_api_status_error_raises_service_error() -> None:
    response = httpx2.Response(500, request=REQUEST)
    error = anthropic.InternalServerError("boom", response=response, body=None)
    parse = AsyncMock(side_effect=error)

    with pytest.raises(LLMServiceError):
        await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())


async def test_connection_error_raises_service_error() -> None:
    parse = AsyncMock(side_effect=anthropic.APIConnectionError(request=REQUEST))

    with pytest.raises(LLMServiceError):
        await make_analyzer(parse).analyze(CV_TEXT, JOB_OFFER_TEXT, make_match())


def test_analysis_requires_exactly_eight_questions() -> None:
    data = make_analysis().model_dump()
    data["interview_questions"] = data["interview_questions"][: INTERVIEW_QUESTION_COUNT - 1]

    with pytest.raises(ValidationError):
        LLMAnalysis.model_validate(data)


def test_analysis_requires_every_question_category() -> None:
    data = make_analysis().model_dump()
    for question in data["interview_questions"]:
        question["category"] = QuestionCategory.TECHNICAL

    with pytest.raises(ValidationError, match="behavioral, weakness"):
        LLMAnalysis.model_validate(data)


@pytest.fixture
def clear_settings_cache() -> Any:
    get_settings.cache_clear()
    get_llm_analyzer.cache_clear()
    yield
    get_settings.cache_clear()
    get_llm_analyzer.cache_clear()


@pytest.mark.parametrize("api_key", [None, "", "   "])
def test_missing_api_key_raises(
    monkeypatch: pytest.MonkeyPatch, clear_settings_cache: None, api_key: str | None
) -> None:
    settings = get_settings().model_copy(
        update={"anthropic_api_key": SecretStr(api_key) if api_key is not None else None}
    )
    monkeypatch.setattr(llm_analyzer, "get_settings", lambda: settings)

    with pytest.raises(MissingAPIKeyError):
        get_llm_analyzer()


def test_get_llm_analyzer_uses_the_configured_key(
    monkeypatch: pytest.MonkeyPatch, clear_settings_cache: None
) -> None:
    settings = get_settings().model_copy(
        update={"anthropic_api_key": SecretStr("sk-test"), "llm_timeout_seconds": 30.0}
    )
    monkeypatch.setattr(llm_analyzer, "get_settings", lambda: settings)

    analyzer = get_llm_analyzer()

    assert analyzer is get_llm_analyzer()
