import tempfile
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.main import app
from app.models.analyze import (
    AnalyzeResponse,
    CVDocumentInfo,
    CVFormat,
    LLMErrorCode,
    ProcessingTimes,
)
from app.models.skill import SkillExtractionResult
from app.services.analysis_pipeline import AnalysisPipeline, get_analysis_pipeline
from app.services.llm_analyzer import LLMAnalyzer, LLMServiceError
from app.services.matcher import Matcher
from app.services.skill_extractor import get_skill_extractor
from tests.services.test_llm_analyzer import make_analysis, make_match
from tests.services.test_matcher import BagOfWordsEmbedder

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"
JOB_OFFER_TEXT = (FIXTURES_DIR / "sample_job_offer.txt").read_text(encoding="utf-8")
PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _fixture(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


def _fake_analyzer(error: Exception | None = None) -> Mock:
    analyzer = Mock(spec=LLMAnalyzer)
    if error is None:
        analyzer.analyze = AsyncMock(return_value=make_analysis())
    else:
        analyzer.analyze = AsyncMock(side_effect=error)
    return analyzer


def _pipeline(analyzer: Mock) -> AnalysisPipeline:
    extractor = get_skill_extractor()
    return AnalysisPipeline(extractor, Matcher(BagOfWordsEmbedder(), extractor), lambda: analyzer)


@pytest.fixture(autouse=True)
def _reset_state() -> Iterator[None]:
    limiter.reset()
    app.dependency_overrides[get_analysis_pipeline] = lambda: _pipeline(_fake_analyzer())
    yield
    app.dependency_overrides.clear()
    limiter.reset()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _post(
    client: TestClient,
    content: bytes | None,
    *,
    filename: str = "cv.pdf",
    content_type: str = PDF_TYPE,
    job_offer: str | None = JOB_OFFER_TEXT,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    files = {"cv_file": (filename, content, content_type)} if content is not None else None
    data = {"job_offer": job_offer} if job_offer is not None else None
    return client.post("/api/analyze", files=files, data=data, headers=headers)


def test_analyze_pdf(client: TestClient) -> None:
    response = _post(client, _fixture("cv.pdf"))

    assert response.status_code == 200
    body = AnalyzeResponse.model_validate(response.json())
    assert body.document.format is CVFormat.PDF
    assert 0 <= body.match.score <= 100
    assert body.match.matched_skills
    assert body.llm_analysis == make_analysis()
    assert body.llm_error is None
    times = body.processing_times
    assert times.total_ms >= max(times.parsing_ms, times.matching_ms, times.llm_analysis_ms)
    assert response.headers["X-Request-ID"]


def test_analyze_docx(client: TestClient) -> None:
    response = _post(client, _fixture("cv.docx"), filename="cv.docx", content_type=DOCX_TYPE)

    assert response.status_code == 200
    assert response.json()["document"]["format"] == "docx"


def test_format_comes_from_content_not_filename(client: TestClient) -> None:
    response = _post(client, _fixture("cv.pdf"), filename="cv.docx", content_type=DOCX_TYPE)

    assert response.status_code == 200
    assert response.json()["document"]["format"] == "pdf"


def test_llm_failure_returns_partial_results(client: TestClient) -> None:
    analyzer = _fake_analyzer(LLMServiceError("API error 529"))
    app.dependency_overrides[get_analysis_pipeline] = lambda: _pipeline(analyzer)

    response = _post(client, _fixture("cv.pdf"))

    assert response.status_code == 200
    body = response.json()
    assert body["llm_analysis"] is None
    assert body["llm_error"] == LLMErrorCode.SERVICE_ERROR
    assert body["match"]["matched_skills"]


@pytest.mark.parametrize(
    ("content", "status_code", "code"),
    [
        (b"Just some plain text, not a CV file.", 415, "unsupported_format"),
        (_fixture("corrupted.pdf"), 422, "unreadable_document"),
        (_fixture("blank.pdf"), 422, "empty_document"),
        (b"", 422, "empty_document"),
    ],
)
def test_invalid_cv_is_rejected(
    client: TestClient, content: bytes, status_code: int, code: str
) -> None:
    response = _post(client, content)

    assert response.status_code == status_code
    assert response.json()["code"] == code
    assert response.json()["message"]


def test_cv_over_the_upload_limit_is_rejected(client: TestClient) -> None:
    # Over the upload limit but under the request limit: rejected by the parser.
    response = _post(client, b"%PDF-" + b"0" * get_settings().max_upload_size_bytes)

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"
    assert "5 Mo" in response.json()["message"]


def test_body_over_the_request_limit_is_rejected_before_parsing(client: TestClient) -> None:
    pipeline = Mock(spec=AnalysisPipeline)
    app.dependency_overrides[get_analysis_pipeline] = lambda: pipeline

    response = _post(client, b"%PDF-" + b"0" * get_settings().max_request_size_bytes)

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"
    pipeline.analyze.assert_not_called()


def test_streamed_body_over_the_limit_is_rejected(client: TestClient) -> None:
    chunk = b"0" * (1024 * 1024)
    chunk_count = get_settings().max_request_size_bytes // len(chunk) + 2

    def body() -> Iterator[bytes]:
        yield (
            b"--b\r\n"
            b'Content-Disposition: form-data; name="cv_file"; filename="cv.pdf"\r\n'
            b"\r\n"
        )
        for _ in range(chunk_count):
            yield chunk

    # A generator body is sent without Content-Length, as with chunked encoding.
    response = client.post(
        "/api/analyze",
        content=body(),
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"


def test_cv_is_never_written_to_disk(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_rollover(_: object) -> None:
        raise AssertionError("the upload was spooled to disk")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail_rollover)
    received: list[bytes] = []

    async def analyze(cv_content: bytes, job_offer_text: str) -> AnalyzeResponse:
        received.append(cv_content)
        return AnalyzeResponse(
            document=CVDocumentInfo(format=CVFormat.PDF, character_count=1),
            skills=SkillExtractionResult(cv_skills=[], job_offer_skills=[]),
            match=make_match(),
            llm_analysis=None,
            processing_times=ProcessingTimes(
                parsing_ms=0, skill_extraction_ms=0, matching_ms=0, llm_analysis_ms=0, total_ms=0
            ),
        )

    pipeline = Mock(spec=AnalysisPipeline)
    pipeline.analyze = analyze
    app.dependency_overrides[get_analysis_pipeline] = lambda: pipeline
    # Larger than Starlette's default 1 MB spool size, within the upload limit.
    content = b"%PDF-" + b"0" * (get_settings().max_upload_size_bytes - 10)

    response = _post(client, content)

    assert response.status_code == 200
    assert received == [content]


@pytest.mark.parametrize("job_offer", ["Trop court", " " * 500, "a" * 49 + "   "])
def test_short_job_offer_is_rejected(client: TestClient, job_offer: str) -> None:
    response = _post(client, _fixture("cv.pdf"), job_offer=job_offer)

    assert response.status_code == 422
    assert response.json()["code"] == "job_offer_too_short"


def test_long_job_offer_is_rejected(client: TestClient) -> None:
    job_offer = "a" * (get_settings().job_offer_max_chars + 1)

    response = _post(client, _fixture("cv.pdf"), job_offer=job_offer)

    assert response.status_code == 422
    assert response.json()["code"] == "job_offer_too_long"


def test_missing_cv_is_rejected_in_french(client: TestClient) -> None:
    response = _post(client, None)

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_request",
        "message": "Veuillez joindre votre CV (PDF ou DOCX).",
    }


def test_missing_job_offer_is_rejected_in_french(client: TestClient) -> None:
    response = _post(client, _fixture("cv.pdf"), job_offer=None)

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_request",
        "message": "Veuillez coller le texte de l'offre d'emploi.",
    }


def test_rate_limit(client: TestClient) -> None:
    statuses = [_post(client, b"not a cv").status_code for _ in range(10)]

    response = _post(client, b"not a cv")

    assert statuses == [415] * 10
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert response.headers["Retry-After"] == "60"


def test_cors_allows_the_frontend(client: TestClient) -> None:
    origin = get_settings().cors_origins[0]

    response = client.options(
        "/api/analyze",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_cors_rejects_other_origins(client: TestClient) -> None:
    response = client.options(
        "/api/analyze",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in response.headers


def test_error_responses_carry_cors_headers(client: TestClient) -> None:
    origin = get_settings().cors_origins[0]

    response = _post(client, b"not a cv", headers={"Origin": origin})

    assert response.status_code == 415
    assert response.headers["access-control-allow-origin"] == origin


def test_client_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "front-42"})

    assert response.headers["X-Request-ID"] == "front-42"


def test_endpoint_is_documented_in_openapi(client: TestClient) -> None:
    operation = client.get("/openapi.json").json()["paths"]["/api/analyze"]["post"]

    assert operation["summary"]
    assert "multipart/form-data" in operation["requestBody"]["content"]
    success = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert success["$ref"].endswith("/AnalyzeResponse")
    for status_code in ("413", "415", "422", "429"):
        schema = operation["responses"][status_code]["content"]["application/json"]["schema"]
        assert schema["$ref"].endswith("/ErrorResponse")
