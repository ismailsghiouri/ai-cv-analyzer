"""Text extraction from uploaded CV documents (PDF and DOCX).

The format is detected from the file content (magic bytes), never trusted from the
filename or the client-provided content type.
"""

import io
import re
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

import pdfplumber
from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.table import CT_Tc
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from app.core.config import get_settings

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .doc (Word 97-2003)
_DOCX_MAIN_PART = "word/document.xml"


class DocumentFormat(StrEnum):
    """Supported document formats."""

    PDF = "pdf"
    DOCX = "docx"


@dataclass(frozen=True)
class ParsedDocument:
    """Cleaned text extracted from a document."""

    format: DocumentFormat
    text: str


class DocumentParsingError(Exception):
    """Base class for document parsing failures.

    `code` is a stable identifier the API layer can map to a French UI message.
    """

    code: str = "document_parsing_error"


class UnsupportedFormatError(DocumentParsingError):
    """The file is neither a PDF nor a DOCX."""

    code = "unsupported_format"


class FileTooLargeError(DocumentParsingError):
    """The file exceeds the maximum allowed size."""

    code = "file_too_large"


class EmptyDocumentError(DocumentParsingError):
    """The file is empty or contains no extractable text."""

    code = "empty_document"


class UnreadableDocumentError(DocumentParsingError):
    """The file looks like a supported format but cannot be parsed."""

    code = "unreadable_document"


def parse_document(content: bytes, *, max_size_bytes: int | None = None) -> ParsedDocument:
    """Validate a PDF or DOCX file and return its cleaned text.

    `max_size_bytes` defaults to the `max_upload_size_mb` setting (5 MB).

    Raises:
        FileTooLargeError: the file exceeds `max_size_bytes`.
        EmptyDocumentError: the file is empty or has no extractable text.
        UnsupportedFormatError: the file is not a PDF or DOCX.
        UnreadableDocumentError: the file is corrupted, encrypted, or otherwise unparsable.
    """
    if max_size_bytes is None:
        max_size_bytes = get_settings().max_upload_size_bytes
    if len(content) > max_size_bytes:
        raise FileTooLargeError(
            f"File is {len(content)} bytes, maximum allowed is {max_size_bytes} bytes."
        )
    if not content:
        raise EmptyDocumentError("File is empty.")

    document_format = detect_format(content)
    if document_format is DocumentFormat.PDF:
        raw_text = _extract_pdf_text(content)
    else:
        raw_text = _extract_docx_text(content)

    text = clean_text(raw_text)
    if not text:
        raise EmptyDocumentError(
            "No text could be extracted; the document may be blank or a scanned image."
        )
    return ParsedDocument(format=document_format, text=text)


def detect_format(content: bytes) -> DocumentFormat:
    """Identify the document format from its leading bytes."""
    if content.startswith(_PDF_MAGIC):
        return DocumentFormat.PDF
    if content.startswith(_ZIP_MAGIC):
        if _is_docx_package(content):
            return DocumentFormat.DOCX
        raise UnsupportedFormatError("ZIP archive is not a Word (.docx) document.")
    if content.startswith(_OLE_MAGIC):
        raise UnsupportedFormatError("Legacy .doc files are not supported; save as .docx.")
    raise UnsupportedFormatError("Only PDF and DOCX files are supported.")


def _is_docx_package(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return _DOCX_MAIN_PART in archive.namelist()
    except zipfile.BadZipFile as exc:
        raise UnreadableDocumentError("DOCX file is corrupted.") from exc


def _extract_pdf_text(content: bytes) -> str:
    # pdfminer raises a variety of exception types on malformed or encrypted input,
    # so anything raised while parsing is reported as an unreadable document.
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if not pdf.pages:
                raise UnreadableDocumentError("PDF file has no pages.")
            pages = [page.extract_text() or "" for page in pdf.pages]
    except UnreadableDocumentError:
        raise
    except Exception as exc:
        raise UnreadableDocumentError("PDF file is corrupted or encrypted.") from exc
    return "\n\n".join(pages)


def _extract_docx_text(content: bytes) -> str:
    # Same rationale as for PDFs: python-docx and lxml raise heterogeneous errors.
    try:
        document = Document(io.BytesIO(content))
        return "\n".join(_iter_block_text(document))
    except Exception as exc:
        raise UnreadableDocumentError("DOCX file is corrupted.") from exc


def _iter_block_text(container: DocxDocument | _Cell) -> Iterator[str]:
    """Yield paragraph text in document order, descending into (nested) tables.

    Many CV templates use tables for layout, so table content must not be skipped.
    """
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
        elif isinstance(block, Table):
            yield from _iter_table_text(block)


def _iter_table_text(table: Table) -> Iterator[str]:
    # Merged cells are returned once per grid position they span; python-docx exposes
    # no public identity for the underlying <w:tc> element, hence `_tc`.
    seen: set[CT_Tc] = set()
    for row in table.rows:
        for cell in row.cells:
            if cell._tc in seen:
                continue
            seen.add(cell._tc)
            yield from _iter_block_text(cell)


# Characters used as list markers at the start of a line.
_LEADING_BULLETS = "•◦▪▫●○■□►▸▹▶➢➣➤➔→⇒✓✔✗✘☐☑❖◆◇\u2043∙·‣⦿⦾"
# Subset that also acts as a separator inside a line ("Python • SQL • Docker").
_INLINE_SEPARATORS = "•◦▪▫●○■□∙·‣\u2043"

_LEADING_BULLET_RE = re.compile(rf"^(?:[{_LEADING_BULLETS}]\s*|[-\u2013\u2014*]\s+)+")
_INLINE_SEPARATOR_RE = re.compile(rf"\s*[{_INLINE_SEPARATORS}]+\s*")
_HORIZONTAL_SPACE_RE = re.compile(r"[^\S\n]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_LINE_BREAKS = str.maketrans({"\r": "\n", "\v": "\n", "\f": "\n", "\u2028": "\n", "\u2029": "\n"})
# Control, format (zero-width, soft hyphen, BOM), private-use (icon fonts),
# surrogate and unassigned code points.
_DROPPED_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn"})


def clean_text(raw: str) -> str:
    """Normalize extracted text for downstream NLP.

    Normalizes Unicode (ligatures, non-breaking spaces), removes control and icon-font
    characters, strips list bullets, collapses whitespace, drops lines without any
    letter or digit, and keeps at most one blank line between paragraphs.
    """
    text = unicodedata.normalize("NFKC", raw).replace("\r\n", "\n").translate(_LINE_BREAKS)
    text = _HORIZONTAL_SPACE_RE.sub(" ", text)
    text = "".join(
        char
        for char in text
        if char == "\n" or unicodedata.category(char) not in _DROPPED_CATEGORIES
    )
    lines = [_clean_line(line) for line in text.split("\n")]
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def _clean_line(line: str) -> str:
    line = _LEADING_BULLET_RE.sub("", line.strip())
    parts = (part.strip() for part in _INLINE_SEPARATOR_RE.split(line))
    line = ", ".join(part for part in parts if part)
    line = _HORIZONTAL_SPACE_RE.sub(" ", line).strip()
    if not any(char.isalnum() for char in line):
        return ""
    return line
