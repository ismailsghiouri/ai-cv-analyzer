"""Full CV analysis: parsing, skill extraction, matching, then the LLM analysis.

Every step works on in-memory data: the CV bytes are never written to disk. The
CPU-bound steps run in a worker thread so they do not block the event loop.

The LLM step is the only one that depends on an external service. When it fails, the
deterministic results are still returned, with `llm_error` set.
"""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache

from starlette.concurrency import run_in_threadpool

from app.models.analysis import LLMAnalysis
from app.models.analyze import (
    AnalyzeResponse,
    CVDocumentInfo,
    CVFormat,
    LLMErrorCode,
    ProcessingTimes,
)
from app.models.match import MatchResult
from app.models.skill import SkillExtractionResult
from app.services.document_parser import parse_document
from app.services.llm_analyzer import LLMAnalysisError, LLMAnalyzer, get_llm_analyzer
from app.services.matcher import Matcher, get_matcher
from app.services.skill_extractor import SkillExtractor, get_skill_extractor

logger = logging.getLogger(__name__)


class StepTimer:
    """Measures the duration of named steps, in milliseconds."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self.durations_ms: dict[str, float] = {}

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            duration_ms = _elapsed_ms(start)
            self.durations_ms[name] = duration_ms
            logger.info("analysis step done", extra={"step": name, "duration_ms": duration_ms})

    def total_ms(self) -> float:
        return _elapsed_ms(self._start)


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


class AnalysisPipeline:
    """Runs the four analysis steps. Build once and reuse: it holds the NLP models."""

    def __init__(
        self,
        skill_extractor: SkillExtractor,
        matcher: Matcher,
        llm_analyzer_factory: Callable[[], LLMAnalyzer],
    ) -> None:
        self._skill_extractor = skill_extractor
        self._matcher = matcher
        # A factory, so that a missing API key only fails the LLM step.
        self._llm_analyzer_factory = llm_analyzer_factory

    async def analyze(self, cv_content: bytes, job_offer_text: str) -> AnalyzeResponse:
        """Analyze a CV file against a job offer.

        Raises:
            DocumentParsingError: the CV is too large, empty, unsupported or unreadable.
        """
        timer = StepTimer()

        with timer.step("parsing"):
            document = await run_in_threadpool(parse_document, cv_content)
        cv_text = document.text

        with timer.step("skill_extraction"):
            skills = await run_in_threadpool(self._extract_skills, cv_text, job_offer_text)

        with timer.step("matching"):
            match = await run_in_threadpool(
                lambda: self._matcher.match(cv_text, job_offer_text, skills=skills)
            )

        with timer.step("llm_analysis"):
            llm_analysis, llm_error = await self._run_llm(cv_text, job_offer_text, match)

        times = ProcessingTimes(
            parsing_ms=timer.durations_ms["parsing"],
            skill_extraction_ms=timer.durations_ms["skill_extraction"],
            matching_ms=timer.durations_ms["matching"],
            llm_analysis_ms=timer.durations_ms["llm_analysis"],
            total_ms=timer.total_ms(),
        )
        logger.info(
            "analysis completed",
            extra={
                "cv_format": document.format.value,
                "cv_characters": len(cv_text),
                "job_offer_characters": len(job_offer_text),
                "cv_skill_count": len(skills.cv_skills),
                "job_offer_skill_count": len(skills.job_offer_skills),
                "match_score": match.score,
                "llm_error": llm_error,
                "total_ms": times.total_ms,
            },
        )
        return AnalyzeResponse(
            document=CVDocumentInfo(
                format=CVFormat(document.format.value), character_count=len(cv_text)
            ),
            skills=skills,
            match=match,
            llm_analysis=llm_analysis,
            llm_error=llm_error,
            processing_times=times,
        )

    def _extract_skills(self, cv_text: str, job_offer_text: str) -> SkillExtractionResult:
        return SkillExtractionResult(
            cv_skills=self._skill_extractor.extract(cv_text),
            job_offer_skills=self._skill_extractor.extract(job_offer_text),
        )

    async def _run_llm(
        self, cv_text: str, job_offer_text: str, match: MatchResult
    ) -> tuple[LLMAnalysis | None, LLMErrorCode | None]:
        try:
            analyzer = self._llm_analyzer_factory()
            return await analyzer.analyze(cv_text, job_offer_text, match), None
        except LLMAnalysisError as exc:
            logger.warning(
                "llm analysis failed", extra={"error_code": exc.code, "reason": str(exc)}
            )
            return None, _llm_error_code(exc)


def _llm_error_code(exc: LLMAnalysisError) -> LLMErrorCode:
    try:
        return LLMErrorCode(exc.code)
    except ValueError:
        return LLMErrorCode.SERVICE_ERROR


@lru_cache(maxsize=1)
def get_analysis_pipeline() -> AnalysisPipeline:
    """Return the shared pipeline; the first call loads the NLP models."""
    return AnalysisPipeline(get_skill_extractor(), get_matcher(), get_llm_analyzer)
