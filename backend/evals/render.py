"""Turns an HTML CV into a PDF (text layer included), or into an image-only "scan"."""

from __future__ import annotations

from pathlib import Path

import pymupdf

BASE_CSS = """
* { font-family: sans-serif; }
body { font-size: 10pt; line-height: 1.35; color: #222; }
h1 { font-size: 20pt; margin: 0 0 4pt 0; }
h2 { font-size: 11.5pt; margin: 12pt 0 4pt 0; text-transform: uppercase; color: #234; }
h3 { font-size: 10.5pt; margin: 6pt 0 2pt 0; }
p { margin: 0 0 4pt 0; }
ul { margin: 0 0 4pt 0; }
td { vertical-align: top; padding: 2pt 6pt 2pt 0; }
.muted { color: #666; }
.side { background-color: #e8eef4; }
"""


def html_to_pdf(html: str, out: Path, *, css: str = "", header: str | None = None) -> None:
    story = pymupdf.Story(html=html, user_css=BASE_CSS + css)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (50, 60, -50, -55)
    writer = pymupdf.DocumentWriter(str(out))
    more = 1
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    if header:
        doc = pymupdf.open(str(out))
        for i, page in enumerate(doc):
            page.insert_text((50, 35), f"{header}", fontsize=8, color=(0.4, 0.4, 0.4))
            page.insert_text((500, 820), f"Page {i + 1} of {doc.page_count}", fontsize=8,
                             color=(0.4, 0.4, 0.4))
        doc.saveIncr()
        doc.close()


def two_column_pdf(sidebar: str, main: str, out: Path, *, css: str = "") -> None:
    """A one-page CV with a shaded sidebar, drawn as two independent text boxes."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    side = pymupdf.Rect(0, 0, 190, 842)
    page.draw_rect(side, color=None, fill=(0.91, 0.93, 0.96))
    page.insert_htmlbox(side + (20, 40, -14, -20), sidebar, css=BASE_CSS + css)
    page.insert_htmlbox(pymupdf.Rect(210, 40, 560, 820), main, css=BASE_CSS + css)
    doc.save(str(out))


def to_scan(pdf: Path, out: Path, dpi: int = 110) -> None:
    """An image-only PDF, like a scanned paper CV: no text layer at all."""
    src = pymupdf.open(str(pdf))
    dst = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        new = dst.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, pixmap=pix)
    dst.save(str(out))
