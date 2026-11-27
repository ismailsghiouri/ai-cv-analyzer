import logging
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from app.models.analyze import CVFormat, LLMErrorCode
from app.services.analysis_pipeline import AnalysisPipeline
from app.services.document_parser import UnsupportedFormatError
from app.services.llm_analyzer import (
    LLMAnalysisError,
    LLMAnalyzer,
    LLMTimeoutError,
    MissingAPIKeyError,
)
from app.services.matcher import Matcher
from app.services.skill_extractor import get_skill_extractor
from tests.services.test_llm_analyzer import make_analysis
from tests.services.test_matcher import BagOfWordsEmbedder

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"
JOB_OFFER_TEXT = (FIXTURES_DIR / "sample_job_offer.txt").read_text(encoding="utf-8")


def make_pipeline(
    analyzer: Mock | None = None, *, factory_error: Exception | None = None
) -> AnalysisPipeline:
    if analyzer is None:
        analyzer = Mock(spec=LLMAnalyzer)
        analyzer.analyze = AsyncMock(return_value=make_analysis())

    def factory() -> LLMAnalyzer:
        if factory_error is not None:
            raise factory_error
        return analyzer

    extractor = get_skill_extractor()
    return AnalysisPipeline(extractor, Matcher(BagOfWordsEmbedder(), extractor), factory)


@pytest.fixture(scope="module")
def cv_pdf() -> bytes:
    return (FIXTURES_DIR / "cv.pdf").read_bytes()


async def test_full_analysis(cv_pdf: bytes) -> None:
    result = await make_pipeline().analyze(cv_pdf, JOB_OFFER_TEXT)

    assert result.document.format is CVFormat.PDF
    assert result.document.character_count > 0
    assert result.skills.cv_skills
    assert result.skills.job_offer_skills
    offer_skill_names = {skill.name for skill in result.skills.job_offer_skills}
    match_names = {s.name for s in result.match.matched_skills + result.match.missing_skills}
    assert match_names == offer_skill_names
    assert result.llm_analysis == make_analysis()
    assert result.llm_error is None


async def test_processing_times_cover_every_step(cv_pdf: bytes) -> None:
    times = (await make_pipeline().analyze(cv_pdf, JOB_OFFER_TEXT)).processing_times

    steps = [times.parsing_ms, times.skill_extraction_ms, times.matching_ms, times.llm_analysis_ms]
    assert all(step >= 0 for step in steps)
    # Rounding each step to 0.1 ms can make their sum slightly exceed the total.
    assert times.total_ms >= sum(steps) - 0.5


async def test_llm_receives_the_extracted_text_and_the_match(cv_pdf: bytes) -> None:
    analyzer = Mock(spec=LLMAnalyzer)
    analyzer.analyze = AsyncMock(return_value=make_analysis())

    result = await make_pipeline(analyzer).analyze(cv_pdf, JOB_OFFER_TEXT)

    call = analyzer.analyze.await_args
    assert call is not None
    cv_text, offer_text, match = call.args
    assert len(cv_text) == result.document.character_count
    assert offer_text == JOB_OFFER_TEXT
    assert match == result.match


async def test_llm_failure_keeps_the_deterministic_results(cv_pdf: bytes) -> None:
    analyzer = Mock(spec=LLMAnalyzer)
    analyzer.analyze = AsyncMock(side_effect=LLMTimeoutError("timed out"))

    result = await make_pipeline(analyzer).analyze(cv_pdf, JOB_OFFER_TEXT)

    assert result.llm_analysis is None
    assert result.llm_error is LLMErrorCode.TIMEOUT
    assert result.match.matched_skills


async def test_missing_api_key_only_fails_the_llm_step(cv_pdf: bytes) -> None:
    pipeline = make_pipeline(factory_error=MissingAPIKeyError("no key"))

    result = await pipeline.analyze(cv_pdf, JOB_OFFER_TEXT)

    assert result.llm_analysis is None
    assert result.llm_error is LLMErrorCode.UNAVAILABLE


async def test_unknown_llm_error_is_reported_as_a_service_error(cv_pdf: bytes) -> None:
    analyzer = Mock(spec=LLMAnalyzer)
    analyzer.analyze = AsyncMock(side_effect=LLMAnalysisError("generic"))

    result = await make_pipeline(analyzer).analyze(cv_pdf, JOB_OFFER_TEXT)

    assert result.llm_error is LLMErrorCode.SERVICE_ERROR


async def test_parsing_error_stops_the_pipeline() -> None:
    analyzer = Mock(spec=LLMAnalyzer)
    analyzer.analyze = AsyncMock(return_value=make_analysis())

    with pytest.raises(UnsupportedFormatError):
        await make_pipeline(analyzer).analyze(b"plain text, not a CV file", JOB_OFFER_TEXT)

    analyzer.analyze.assert_not_awaited()


async def test_steps_are_logged_without_document_content(
    cv_pdf: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app")

    result = await make_pipeline().analyze(cv_pdf, JOB_OFFER_TEXT)

    logged_steps = [
        getattr(r, "step", None) for r in caplog.records if r.getMessage() == "analysis step done"
    ]
    assert logged_steps == ["parsing", "skill_extraction", "matching", "llm_analysis"]
    summary = next(r for r in caplog.records if r.getMessage() == "analysis completed")
    assert getattr(summary, "match_score", None) == result.match.score
    first_offer_line = JOB_OFFER_TEXT.strip().splitlines()[0]
    assert all(first_offer_line not in str(vars(record)) for record in caplog.records)
