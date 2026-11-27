"""CV analysis route."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from app.api.errors import APIError
from app.core.config import get_settings
from app.core.rate_limit import analyze_rate_limit
from app.models.analyze import AnalyzeResponse
from app.models.error import ErrorResponse
from app.services.analysis_pipeline import AnalysisPipeline, get_analysis_pipeline

router = APIRouter(prefix="/api", tags=["analysis"])

_ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    413: {"model": ErrorResponse, "description": "CV larger than the upload limit."},
    415: {"model": ErrorResponse, "description": "CV is neither a PDF nor a DOCX file."},
    422: {
        "model": ErrorResponse,
        "description": (
            "Missing field, job offer too short or too long, or CV empty or unreadable "
            "(`invalid_request`, `job_offer_too_short`, `job_offer_too_long`, "
            "`empty_document`, `unreadable_document`)."
        ),
    },
    429: {"model": ErrorResponse, "description": "Rate limit exceeded; see `Retry-After`."},
}

_DESCRIPTION = """
Analyze a CV against a job offer and return everything in one response:

1. **Parsing**: text extraction from the PDF or DOCX file. The format is detected from
   the file content. The file is processed in memory and never written to disk.
2. **Skill extraction**: taxonomy skills found in the CV and in the offer.
3. **Matching**: skills found and missing, and a match score from 0 to 100.
4. **LLM analysis**: summary, strengths, recommendations and interview questions, in
   French. If the Anthropic API fails, `llm_analysis` is `null`, `llm_error` gives the
   reason and the other results are still returned.

`processing_times` reports the duration of each step in milliseconds.

Rate limited per client IP (10 requests per minute by default). Every error response
has the shape `{"code": ..., "message": ...}` with a French `message`.
"""


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    summary="Analyze a CV against a job offer",
    description=_DESCRIPTION,
    responses=_ERROR_RESPONSES,
)
@analyze_rate_limit
async def analyze(
    request: Request,  # used by the rate limiter
    cv_file: Annotated[UploadFile, File(description="The CV, as a PDF or DOCX file.")],
    job_offer: Annotated[str, Form(description="Full text of the job offer.")],
    pipeline: Annotated[AnalysisPipeline, Depends(get_analysis_pipeline)],
) -> AnalyzeResponse:
    job_offer_text = _validate_job_offer(job_offer)
    max_bytes = get_settings().max_upload_size_bytes
    # One byte over the limit is enough for the parser to reject the file.
    cv_content = await cv_file.read(max_bytes + 1)
    return await pipeline.analyze(cv_content, job_offer_text)


def _validate_job_offer(job_offer: str) -> str:
    settings = get_settings()
    text = job_offer.strip()
    if len(text) < settings.job_offer_min_chars:
        raise APIError(
            422,
            "job_offer_too_short",
            f"L'offre d'emploi est trop courte : collez au moins "
            f"{settings.job_offer_min_chars} caractères.",
        )
    if len(text) > settings.job_offer_max_chars:
        raise APIError(
            422,
            "job_offer_too_long",
            f"L'offre d'emploi est trop longue : {settings.job_offer_max_chars} caractères "
            f"maximum.",
        )
    return text
