"""Generate the small documents used by the parser tests.

Run from `backend/`:  python -m tests.fixtures.generate_fixtures

PDFs are written by hand (no extra dependency): one Helvetica font with
WinAnsiEncoding, so accented characters and the bullet glyph (•) are supported.
"""

import io
import zipfile
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument

FIXTURES_DIR = Path(__file__).parent

PDF_PAGES: list[list[str]] = [
    [
        "Jean   Dupont",
        "Développeur  Python",
        "• Python, FastAPI    et Django",
        "• Docker • Kubernetes • AWS",
        "____________________",
    ],
    [
        "Expérience",
        "- 3 ans chez Acme : APIs REST",
    ],
]


def _pdf_escape(text: str) -> bytes:
    raw = text.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def build_pdf(pages: list[list[str]]) -> bytes:
    """Build a minimal valid PDF with one text line per entry."""
    page_count = len(pages)
    font_id = 3
    first_page_id = 4
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        font_id: (
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica" b" /Encoding /WinAnsiEncoding >>"
        ),
    }
    kids: list[bytes] = []
    for index, lines in enumerate(pages):
        page_id = first_page_id + 2 * index
        content_id = page_id + 1
        kids.append(f"{page_id} 0 R".encode())
        stream = b"BT /F1 12 Tf 72 720 Td 16 TL\n"
        stream += b"".join(b"(" + _pdf_escape(line) + b") Tj T*\n" for line in lines)
        stream += b"ET"
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Resources << /Font << /F1 {font_id} 0 R >> >>"
            f" /Contents {content_id} 0 R >>"
        ).encode()
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    objects[2] = (
        b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"]" + f" /Count {page_count} >>".encode()
    )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for obj_id in sorted(objects):
        offsets[obj_id] = out.tell()
        out.write(f"{obj_id} 0 obj\n".encode() + objects[obj_id] + b"\nendobj\n")
    xref_offset = out.tell()
    size = max(objects) + 1
    out.write(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    for obj_id in range(1, size):
        out.write(f"{offsets[obj_id]:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return out.getvalue()


def build_cv_docx() -> bytes:
    document = Document()
    document.add_heading("Jean Dupont", level=1)
    document.add_paragraph("Développeur\tPython    senior")
    document.add_paragraph("• Python, FastAPI")
    document.add_paragraph("Docker", style="List Bullet")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "2021 - 2024"
    table.cell(0, 1).text = "Acme : APIs REST"
    merged = table.cell(1, 0).merge(table.cell(1, 1))
    merged.text = "Compétences : SQL · Git"
    document.add_paragraph("\u200bLangues : français, anglais\u00a0courant")
    return _save_docx(document)


def build_blank_docx() -> bytes:
    document = Document()
    document.add_paragraph("   ")
    document.add_paragraph("•")
    return _save_docx(document)


def build_corrupted_docx() -> bytes:
    """A DOCX-shaped ZIP whose main part is not valid XML."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types")
        archive.writestr("word/document.xml", "<w:document><unclosed>")
    return out.getvalue()


def _save_docx(document: DocxDocument) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def main() -> None:
    cv_pdf = build_pdf(PDF_PAGES)
    fixtures = {
        "cv.pdf": cv_pdf,
        "blank.pdf": build_pdf([[]]),
        "corrupted.pdf": cv_pdf[: len(cv_pdf) // 3],
        "cv.docx": build_cv_docx(),
        "blank.docx": build_blank_docx(),
        "corrupted.docx": build_corrupted_docx(),
    }
    for name, content in fixtures.items():
        (FIXTURES_DIR / name).write_bytes(content)
        print(f"wrote {name} ({len(content)} bytes)")


if __name__ == "__main__":
    main()
