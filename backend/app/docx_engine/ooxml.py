"""Low-level WordprocessingML helpers.

Everything here works on the raw lxml tree that python-docx exposes, so the
template's own XML (runs, properties, fields, borders, tabs) is edited in place
and never rebuilt. That is what keeps generated reports faithful to the design.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


P = w("p")
R = w("r")
T = w("t")
TAB = w("tab")
BR = w("br")
CR = w("cr")
RPR = w("rPr")
PPR = w("pPr")
TC = w("tc")
TR = w("tr")
TBL = w("tbl")
SECT_PR = w("sectPr")
MC_FALLBACK = f"{{{MC_NS}}}Fallback"
_STRIP_ON_CLONE = (w("bookmarkStart"), w("bookmarkEnd"))
_ID_ATTRS = (f"{{{W14_NS}}}paraId", f"{{{W14_NS}}}textId")


def _in_fallback(el: etree._Element) -> bool:
    return any(a.tag == MC_FALLBACK for a in el.iterancestors())


def iter_paragraphs(root: etree._Element):
    """All paragraphs of a story part in document order.

    Copies kept for old Word versions (mc:Fallback) are skipped so that a text box
    is never counted twice.
    """
    for p in root.iter(P):
        if not _in_fallback(p):
            yield p


def _owner_paragraph(el: etree._Element):
    for a in el.iterancestors(P):
        return a
    return None


def paragraph_runs(p: etree._Element) -> list[etree._Element]:
    """Runs that belong to this paragraph (not to a paragraph nested in a text box)."""
    return [r for r in p.iter(R) if _owner_paragraph(r) is p and not _in_fallback(r)]


@dataclass
class Piece:
    el: etree._Element
    run: etree._Element
    text: str
    editable: bool


def cell_of(el: etree._Element):
    """The table cell, row and table that directly contain el (None if not in a table)."""
    for a in el.iterancestors(TC):
        row = a.getparent()
        return a, row, row.getparent()
    return None


def paragraph_pieces(p: etree._Element) -> list[Piece]:
    pieces: list[Piece] = []
    for r in paragraph_runs(p):
        for c in r:
            if c.tag == T:
                pieces.append(Piece(c, r, c.text or "", True))
            elif c.tag == TAB:
                pieces.append(Piece(c, r, "\t", False))
            elif c.tag in (BR, CR):
                if c.get(w("type")) in ("page", "column"):
                    continue
                pieces.append(Piece(c, r, "\n", False))
            elif c.tag == w("noBreakHyphen"):
                pieces.append(Piece(c, r, "-", False))
    return pieces


def paragraph_text(p: etree._Element) -> str:
    return "".join(pc.text for pc in paragraph_pieces(p))


def has_page_break(p: etree._Element) -> bool:
    return any(br.get(w("type")) == "page" for r in paragraph_runs(p) for br in r.iter(BR))


def _on(el) -> bool:
    return el is not None and el.get(w("val")) not in ("0", "false", "none")


def run_format(r: etree._Element) -> list[str]:
    """A compact description of a run's direct formatting, used as a hint for the model."""
    rpr = r.find(RPR)
    if rpr is None:
        return []
    flags: list[str] = []
    if _on(rpr.find(w("b"))):
        flags.append("bold")
    if _on(rpr.find(w("i"))):
        flags.append("italic")
    if _on(rpr.find(w("u"))):
        flags.append("underline")
    if _on(rpr.find(w("caps"))) or _on(rpr.find(w("smallCaps"))):
        flags.append("caps")
    color = rpr.find(w("color"))
    if color is not None and color.get(w("val")) not in (None, "auto"):
        flags.append(f"color:{color.get(w('val'))}")
    sz = rpr.find(w("sz"))
    if sz is not None and sz.get(w("val")):
        try:
            flags.append(f"size:{int(sz.get(w('val'))) / 2:g}pt")
        except ValueError:
            pass
    highlight = rpr.find(w("highlight"))
    if highlight is not None:
        flags.append(f"highlight:{highlight.get(w('val'))}")
    return flags


def _set_text(t: etree._Element, text: str) -> None:
    t.text = text
    t.set(XML_SPACE, "preserve")


def _text_sequence(text: str) -> list[etree._Element]:
    """w:t elements for text, with w:br between lines."""
    out: list[etree._Element] = []
    for i, line in enumerate(text.split("\n")):
        if i:
            out.append(etree.Element(BR))
        t = etree.Element(T)
        _set_text(t, line)
        out.append(t)
    return out


def _replace_element(old: etree._Element, new: list[etree._Element]) -> None:
    parent = old.getparent()
    idx = parent.index(old)
    parent.remove(old)
    for offset, el in enumerate(new):
        parent.insert(idx + offset, el)


class SpanError(ValueError):
    pass


def replace_span(p: etree._Element, start: int, end: int, value: str) -> None:
    """Replace characters [start, end) of the paragraph text with value.

    The replacement takes the formatting of the run where the span starts, which is
    the formatting the template gave to its placeholder. The span may cross runs (Word
    often splits a word in several runs) but must start and end on plain text.
    """
    pos = 0
    touched: list[tuple[Piece, int, int]] = []
    for pc in paragraph_pieces(p):
        a, b = pos, pos + len(pc.text)
        pos = b
        if a < end and b > start:
            touched.append((pc, a, b))
    if not touched:
        raise SpanError("span is empty or outside the paragraph")
    if not (touched[0][0].editable and touched[-1][0].editable):
        raise SpanError("span must start and end on text, not on a tab or line break")

    first, fa, fb = touched[0]
    head = first.text[: start - fa]
    tail = first.text[min(fb, end) - fa:]
    for pc, a, b in touched[1:]:
        if pc.editable:
            _set_text(pc.el, pc.text[min(b, end) - a:])
        else:
            pc.el.getparent().remove(pc.el)

    if "\n" in value:
        lines = value.split("\n")
        seq = _text_sequence("\n".join([head + lines[0], *lines[1:-1], lines[-1] + tail]))
        _replace_element(first.el, seq)
    else:
        _set_text(first.el, head + value + tail)


def _make_bold(run: etree._Element) -> None:
    rpr = run.find(RPR)
    if rpr is None:
        rpr = etree.Element(RPR)
        run.insert(0, rpr)
    for old in rpr.findall(w("b")):
        rpr.remove(old)
    # The schema fixes the order: style and fonts come before bold.
    before = sum(1 for c in rpr if c.tag in (w("rStyle"), w("rFonts")))
    rpr.insert(before, etree.Element(w("b")))


def set_bold(p: etree._Element, start: int, end: int) -> None:
    """Make characters [start, end) of the paragraph text bold, splitting runs if needed."""
    pos = 0
    for pc in paragraph_pieces(p):
        a, b = pos, pos + len(pc.text)
        pos = b
        if not pc.editable or a >= end or b <= start:
            continue
        run = pc.el.getparent()
        head, tail = pc.text[: max(start - a, 0)], pc.text[min(end, b) - a:]
        before, after = etree.Element(R), etree.Element(R)
        content = [c for c in run if c.tag != RPR]
        at = content.index(pc.el)
        for c in content[:at]:
            before.append(c)
        for c in content[at + 1:]:
            after.append(c)
        for text, part, index in ((head, before, None), (tail, after, 0)):
            if text:
                t = etree.Element(T)
                _set_text(t, text)
                part.insert(len(part) if index is None else index, t)
        _set_text(pc.el, pc.text[max(start - a, 0): min(end, b) - a])
        rpr = run.find(RPR)
        for part in (before, after):
            if len(part) and rpr is not None:
                part.insert(0, copy.deepcopy(rpr))
        if len(before):
            run.addprevious(before)
        if len(after):
            run.addnext(after)
        _make_bold(run)


def append_text(p: etree._Element, value: str, bold: bool = False) -> None:
    """Append value at the end of the paragraph, in a new run.

    The new run copies the properties of the last run (typically the tab run after a
    label such as "Mobile:"), so the value looks like the rest of that line.
    """
    runs = paragraph_runs(p)
    new_run = etree.Element(R)
    if runs:
        rpr = runs[-1].find(RPR)
        if rpr is not None:
            new_run.append(copy.deepcopy(rpr))
    for el in _text_sequence(value):
        new_run.append(el)
    if bold:
        _make_bold(new_run)
    if runs:
        last = runs[-1]
        parent = last.getparent()
        parent.insert(parent.index(last) + 1, new_run)
    else:
        p.append(new_run)


def clear_paragraph(p: etree._Element) -> None:
    for child in list(p):
        if child.tag != PPR:
            p.remove(child)


def remove_paragraph(p: etree._Element) -> None:
    """Remove a paragraph without breaking the document.

    A paragraph that carries a section break, or the last paragraph of a table cell,
    cannot be removed; its content is cleared instead.
    """
    parent = p.getparent()
    if parent is None:
        return
    ppr = p.find(PPR)
    holds_section = ppr is not None and ppr.find(SECT_PR) is not None
    last_in_cell = parent.tag == TC and len(parent.findall(P)) == 1
    if holds_section or last_in_cell:
        clear_paragraph(p)
    else:
        parent.remove(p)


def remove_table(tbl: etree._Element) -> None:
    """Remove a table left without rows. Word needs a paragraph after a table that ends a
    cell, so in that case an empty paragraph takes its place."""
    parent = tbl.getparent()
    if parent is None:
        return
    if parent.tag == TC and len([c for c in parent if c.tag in (P, TBL)]) == 1:
        parent.replace(tbl, etree.Element(P))
    else:
        parent.remove(tbl)


def clone_paragraph(p: etree._Element) -> etree._Element:
    """Deep copy of a paragraph (or a table row), without ids Word expects to be unique."""
    c = copy.deepcopy(p)
    for el in list(c.iter(*_STRIP_ON_CLONE)):
        el.getparent().remove(el)
    for el in c.iter():
        for attr in _ID_ATTRS:
            if attr in el.attrib:
                del el.attrib[attr]
    return c
