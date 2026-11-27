"""Schemas for the full CV analysis returned by `POST /api/analyze`."""

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.analysis import LLMAnalysis
from app.models.match import MatchResult
from app.models.skill import SkillExtractionResult


class CVFormat(StrEnum):
    """Format detected from the uploaded file content."""

    PDF = "pdf"
    DOCX = "docx"


class CVDocumentInfo(BaseModel):
    """What was read from the uploaded CV. The file itself is never stored."""

    format: CVFormat
    character_count: int = Field(ge=0, description="Length of the extracted, cleaned text.")


class ProcessingTimes(BaseModel):
    """Wall-clock duration of each pipeline step, in milliseconds."""

    parsing_ms: float = Field(ge=0)
    skill_extraction_ms: float = Field(ge=0)
    matching_ms: float = Field(ge=0)
    llm_analysis_ms: float = Field(ge=0)
    total_ms: float = Field(ge=0)


class LLMErrorCode(StrEnum):
    """Why the LLM analysis is missing; the frontend maps it to a French message."""

    UNAVAILABLE = "llm_unavailable"
    TIMEOUT = "llm_timeout"
    INVALID_RESPONSE = "llm_invalid_response"
    SERVICE_ERROR = "llm_service_error"


class AnalyzeResponse(BaseModel):
    """Full analysis of a CV against a job offer.

    The match is deterministic and always present. The LLM analysis depends on the
    Anthropic API: when it fails, `llm_analysis` is null and `llm_error` says why, so
    the client can still show the score and the skills.
    """

    document: CVDocumentInfo
    skills: SkillExtractionResult
    match: MatchResult
    llm_analysis: LLMAnalysis | None
    llm_error: LLMErrorCode | None = None
    processing_times: ProcessingTimes
