"""Uploaded CVs: PDF or Word (.docx). Picks the reader by the file's content, not its name.

A Word CV is read as text in reading order. Paragraphs, list items, tables, text boxes
(common in two-column CV templates), content controls and page headers are all read. It has
no page images, so the model works from the text alone. That text is exact, unlike a PDF's
text layer.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator

import docx
from lxml import etree

from .pdf import MAX_BYTES, CvDocument, UnreadableCv, check_pdf, load_pdf

__all__ = ["CvDocument", "UnreadableCv", "check_cv", "load_cv", "media_type", "word_text"]

MAX_UNZIPPED_BYTES = 100 * 1024 * 1024  # a .docx is a zip: refuse "zip bombs"
MAX_WORD_CHARS = 50_000  # about 15 dense pages; a PDF CV may have at most 10

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # old .doc, or any password-protected Office file
_ZIP = b"PK\x03\x04"

EXTENSION = {"pdf": ".pdf", "docx": ".docx"}
_MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def kind_of(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(_OLE):
        raise UnreadableCv("This is an old Word file (.doc) or a password-protected one. "
                           "Save it as .docx or PDF, without a password, and upload it again.")
    if data.startswith(_ZIP):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = {i.filename: i for i in z.infolist()}
                if "word/document.xml" in names:
                    if sum(i.file_size for i in names.values()) > MAX_UNZIPPED_BYTES:
                        raise UnreadableCv("The Word document is too large once opened.")
                    return "docx"
        except zipfile.BadZipFile as exc:
            raise UnreadableCv("The file is damaged and cannot be opened.") from exc
    raise UnreadableCv("The file is not a PDF or a Word document (.docx).")


def media_type(blob_key: str) -> str:
    return _MEDIA["docx" if blob_key.endswith(".docx") else "pdf"]


def check_cv(data: bytes) -> str:
    """Cheap checks done at upload time, before a candidate is created. Returns the kind."""
    if len(data) > MAX_BYTES:
        raise UnreadableCv("The file is larger than 10 MB.")
    kind = kind_of(data)
    if kind == "pdf":
        check_pdf(data)
    else:
        word_text(data)
    return kind


def load_cv(data: bytes, *, images: bool = True) -> CvDocument:
    if len(data) > MAX_BYTES:
        raise UnreadableCv("The file is larger than 10 MB.")
    if kind_of(data) == "pdf":
        return load_pdf(data, images=images)
    return CvDocument(text=word_text(data), page_images=[], page_count=0, source="docx")


# ---------------------------------------------------------------- Word text

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_P, _TBL, _TR, _TC = _W + "p", _W + "tbl", _W + "tr", _W + "tc"
_T, _TAB, _BR, _CR = _W + "t", _W + "tab", _W + "br", _W + "cr"
_SDT, _SDT_CONTENT, _TXBX = _W + "sdt", _W + "sdtContent", _W + "txbxContent"
_PPR, _NUMPR, _ILVL, _PSTYLE, _VAL = (_W + "pPr", _W + "numPr", _W + "ilvl", _W + "pStyle",
                                      _W + "val")
_HEADER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/header"
_FOOTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer"
# Not text of the CV: properties, deleted or moved-away text, and the duplicate copy of each
# text box that Word keeps for old readers (mc:Fallback). Text boxes are read on their own.
_SKIP = {_PPR, _W + "rPr", _W + "del", _W + "moveFrom", _FALLBACK, _TXBX}


def word_text(data: bytes) -> str:
    """The text of a .docx in reading order; raises UnreadableCv when there is none."""
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several types for broken or odd packages
        raise UnreadableCv("The Word document is damaged and cannot be opened.") from exc

    body: list[str] = []
    _block(document.element.body, body)
    headers: list[str] = []
    footers: list[str] = []
    for rel in document.part.rels.values():
        if rel.reltype in (_HEADER, _FOOTER) and not rel.is_external:
            root = etree.fromstring(rel.target_part.blob)
            out = headers if rel.reltype == _HEADER else footers
            for line in _lines(root):
                if line not in out:
                    out.append(line)

    if not any(line.strip() for line in body):
        raise UnreadableCv("The Word document has no text (it may hold only a picture of "
                           "the CV). Upload it as a PDF.")
    parts = []
    if headers:
        parts.append("--- page header ---\n" + "\n".join(headers))
    parts.append("--- document ---\n" + "\n".join(body))
    if footers:
        parts.append("--- page footer ---\n" + "\n".join(footers))
    text = "\n\n".join(parts)
    if len(text) > MAX_WORD_CHARS:
        raise UnreadableCv("The Word document is too long for a CV.")
    return text


def _lines(el) -> list[str]:
    out: list[str] = []
    _block(el, out)
    return out


def _block(el, out: list[str]) -> None:
    """Paragraphs and tables, in order, also inside content controls and text boxes."""
    for child in el:
        tag = child.tag
        if tag == _P:
            _paragraph(child, out)
        elif tag == _TBL:
            _table(child, out)
        elif tag == _SDT:
            content = child.find(_SDT_CONTENT)
            if content is not None:
                _block(content, out)
        elif tag in (_W + "customXml", _W + "ins", _W + "moveTo"):
            _block(child, out)


def _paragraph(p, out: list[str]) -> None:
    text = "".join(_inline(p))
    # A tab separates two things on a line (a role and its dates): keep it visible.
    lines = [re.sub(r"[  ]+", " ", re.sub(r"\s*\t\s*", " · ", line)).strip(" ·")
             for line in text.split("\n")]
    lines = [line for line in lines if line]
    if lines:
        level = _list_level(p)
        if level is not None:
            lines[0] = "  " * level + "• " + lines[0]
        out.extend(lines)
    for box in _boxes(p):
        _block(box, out)


def _inline(el) -> Iterator[str]:
    for child in el:
        tag = child.tag
        if not isinstance(tag, str) or tag in _SKIP:
            continue
        if tag == _T:
            yield child.text or ""
        elif tag == _TAB:
            yield "\t"
        elif tag in (_BR, _CR):
            yield "\n"
        elif tag == _W + "noBreakHyphen":
            yield "-"
        else:
            yield from _inline(child)


def _boxes(el) -> Iterator:
    for child in el:
        tag = child.tag
        if not isinstance(tag, str) or tag == _FALLBACK:
            continue
        if tag == _TXBX:
            yield child
        else:
            yield from _boxes(child)


def _list_level(p) -> int | None:
    """List depth (0 = top) for numbered or bulleted paragraphs, else None."""
    ppr = p.find(_PPR)
    if ppr is None:
        return None
    numpr = ppr.find(_NUMPR)
    if numpr is not None:
        ilvl = numpr.find(_ILVL)
        try:
            return int(ilvl.get(_VAL)) if ilvl is not None else 0
        except (TypeError, ValueError):
            return 0
    style = ppr.find(_PSTYLE)
    name = (style.get(_VAL) or "") if style is not None else ""
    if re.match(r"List(Bullet|Number|Paragraph)", name):  # numbering set by the style
        digit = re.search(r"(\d)$", name)
        return int(digit.group(1)) - 1 if digit else 0
    return None


def _cells(tr) -> Iterator:
    for child in tr:
        if child.tag == _TC:
            yield child
        elif child.tag == _SDT:
            content = child.find(_SDT_CONTENT)
            if content is not None:
                yield from _cells(content)


def _table(tbl, out: list[str]) -> None:
    """A row of short cells becomes one line ("2019 | Company | Role"). A layout table, where
    a cell holds a whole column of the CV, is read cell by cell, left to right."""
    for tr in tbl.findall(_TR):
        cells = [_lines(tc) for tc in _cells(tr)]
        cells = [c for c in cells if c]
        if not cells:
            continue
        if all(len(c) == 1 for c in cells):
            out.append(" | ".join(c[0] for c in cells))
        else:
            for c in cells:
                out.extend(c)
