"""Reading uploaded CVs as PDF: validation, text layer and page images.

Word CVs are read in `cv_file`, which also picks the reader for an upload."""

from __future__ import annotations

import base64
from dataclasses import dataclass

import pymupdf

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
RENDER_WIDTH_PX = 1000


class UnreadableCv(ValueError):
    """The file cannot be processed; the message is shown to the reviewer."""


@dataclass
class CvDocument:
    text: str
    page_images: list[str]  # base64 PNG
    page_count: int
    source: str = "pdf"  # "pdf" or "docx": how the text was obtained


def check_pdf(data: bytes) -> None:
    """Cheap checks done at upload time, before a candidate is created."""
    if len(data) > MAX_BYTES:
        raise UnreadableCv("The file is larger than 10 MB.")
    if not data.startswith(b"%PDF-"):
        raise UnreadableCv("The file is not a PDF.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # pymupdf raises several exception types for broken files
        raise UnreadableCv("The PDF is damaged and cannot be opened.") from exc
    with doc:
        if doc.needs_pass:
            raise UnreadableCv("The PDF is password-protected.")
        if doc.page_count == 0:
            raise UnreadableCv("The PDF has no pages.")
        if doc.page_count > MAX_PAGES:
            raise UnreadableCv(f"The PDF has more than {MAX_PAGES} pages.")


def load_pdf(data: bytes, *, images: bool = True) -> CvDocument:
    check_pdf(data)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        texts, pngs = [], []
        for page in doc:
            texts.append(page.get_text("text", sort=True).strip())
            if images:
                zoom = RENDER_WIDTH_PX / page.rect.width
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                pngs.append(base64.b64encode(pix.tobytes("png")).decode("ascii"))
        text = "\n\n".join(f"--- page {i + 1} ---\n{t}" for i, t in enumerate(texts))
        if not any(texts) and not images:
            raise UnreadableCv("The PDF has no text layer (it may be a scan).")
        return CvDocument(text=text, page_images=pngs, page_count=doc.page_count)
