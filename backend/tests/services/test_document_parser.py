import io
import zipfile
from pathlib import Path

import pytest

from app.services.document_parser import (
    DocumentFormat,
    EmptyDocumentError,
    FileTooLargeError,
    UnreadableDocumentError,
    UnsupportedFormatError,
    clean_text,
    detect_format,
    parse_document,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _fixture(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


# --- PDF ---------------------------------------------------------------------


def test_parse_pdf_extracts_clean_text_from_all_pages() -> None:
    result = parse_document(_fixture("cv.pdf"))

    assert result.format is DocumentFormat.PDF
    assert result.text == (
        "Jean Dupont\n"
        "Développeur Python\n"
        "Python, FastAPI et Django\n"
        "Docker, Kubernetes, AWS\n"
        "\n"
        "Expérience\n"
        "3 ans chez Acme : APIs REST"
    )


def test_parse_pdf_without_text_raises_empty() -> None:
    with pytest.raises(EmptyDocumentError):
        parse_document(_fixture("blank.pdf"))


def test_parse_truncated_pdf_raises_unreadable() -> None:
    with pytest.raises(UnreadableDocumentError):
        parse_document(_fixture("corrupted.pdf"))


# --- DOCX --------------------------------------------------------------------


def test_parse_docx_extracts_paragraphs_and_tables_in_order() -> None:
    result = parse_document(_fixture("cv.docx"))

    assert result.format is DocumentFormat.DOCX
    assert result.text.split("\n") == [
        "Jean Dupont",
        "Développeur Python senior",
        "Python, FastAPI",
        "Docker",
        "2021 - 2024",
        "Acme : APIs REST",
        "Compétences : SQL, Git",  # merged cell appears once
        "Langues : français, anglais courant",
    ]


def test_parse_docx_without_text_raises_empty() -> None:
    with pytest.raises(EmptyDocumentError):
        parse_document(_fixture("blank.docx"))


def test_parse_docx_with_invalid_xml_raises_unreadable() -> None:
    with pytest.raises(UnreadableDocumentError):
        parse_document(_fixture("corrupted.docx"))


def test_parse_truncated_zip_raises_unreadable() -> None:
    truncated = _fixture("cv.docx")[:200]

    with pytest.raises(UnreadableDocumentError):
        parse_document(truncated)


# --- Validation --------------------------------------------------------------


def test_empty_file_raises_empty() -> None:
    with pytest.raises(EmptyDocumentError):
        parse_document(b"")


def test_file_over_default_limit_raises_too_large() -> None:
    content = b"%PDF-" + b"0" * (5 * 1024 * 1024)

    with pytest.raises(FileTooLargeError):
        parse_document(content)


def test_file_at_exact_limit_is_accepted() -> None:
    content = _fixture("cv.pdf")

    result = parse_document(content, max_size_bytes=len(content))

    assert result.text


def test_custom_size_limit_is_enforced() -> None:
    content = _fixture("cv.pdf")

    with pytest.raises(FileTooLargeError):
        parse_document(content, max_size_bytes=len(content) - 1)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"Jean Dupont, developpeur Python", id="plain-text"),
        pytest.param(b"\x89PNG\r\n\x1a\n\x00\x00", id="png"),
        pytest.param(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32, id="legacy-doc"),
    ],
)
def test_unsupported_format_raises(content: bytes) -> None:
    with pytest.raises(UnsupportedFormatError):
        parse_document(content)


def test_zip_that_is_not_docx_raises_unsupported() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")

    with pytest.raises(UnsupportedFormatError):
        parse_document(out.getvalue())


def test_detect_format_from_magic_bytes() -> None:
    assert detect_format(_fixture("cv.pdf")) is DocumentFormat.PDF
    assert detect_format(_fixture("cv.docx")) is DocumentFormat.DOCX


# --- Text cleaning -----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("Python   et\t\tDjango", "Python et Django", id="multiple-spaces"),
        pytest.param("a\u00a0b\u2009c", "a b c", id="unicode-spaces"),
        pytest.param("ma\u200bnager\u00ad\ufeff", "manager", id="zero-width-and-soft-hyphen"),
        pytest.param("\uf0b7 Python", "Python", id="private-use-icon"),
        pytest.param("ﬁnance ﬂux", "finance flux", id="ligatures"),
        pytest.param("a\x00b\x07c", "abc", id="control-chars"),
        pytest.param("line1\r\nline2\rline3", "line1\nline2\nline3", id="line-endings"),
        pytest.param("• Python\n◦ SQL\n➤ Git\n✔ Docker", "Python\nSQL\nGit\nDocker", id="glyphs"),
        pytest.param("- Python\n* SQL\n\u2013 Git", "Python\nSQL\nGit", id="ascii-bullets"),
        pytest.param("•Python", "Python", id="glyph-without-space"),
        pytest.param("Python • SQL · Docker •", "Python, SQL, Docker", id="inline-bullets"),
        pytest.param("front-end -5% +33 6", "front-end -5% +33 6", id="hyphens-kept"),
        pytest.param("C++ / C# / .NET", "C++ / C# / .NET", id="tech-names-kept"),
        pytest.param("A\n-----\n•\n|\nB", "A\n\nB", id="separator-lines"),
        pytest.param("A\n\n\n\n\nB", "A\n\nB", id="blank-lines"),
        pytest.param("  \n  A  \n  ", "A", id="trim"),
        pytest.param("Expérience àéèç", "Expérience àéèç", id="accents-kept"),
    ],
)
def test_clean_text(raw: str, expected: str) -> None:
    assert clean_text(raw) == expected
