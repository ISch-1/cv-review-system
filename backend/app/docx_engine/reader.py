"""Reads a .docx into paragraphs with stable ids.

An id is "<part>:<index>", for example "document:13" or "header1:0": the index of
the paragraph in its story part, in document order. The reader and the renderer
enumerate paragraphs the same way, so an interpretation made from the reader's ids
can be applied to a fresh copy of the same file.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass, field

import docx
from docx.opc.exceptions import PackageNotFoundError
from lxml import etree

from . import ooxml as ox

_STORY_PART = re.compile(r"^/word/(document|header\d*|footer\d*)\.xml$")


class InvalidDocx(ValueError):
    pass


@dataclass
class ParagraphInfo:
    id: str
    part: str
    index: int
    text: str
    runs: list[tuple[str, list[str]]] = field(default_factory=list)
    style: str | None = None
    cell: tuple[int, int, int] | None = None  # (table, row, column), 1-based, per part
    list_level: int | None = None
    page_break: bool = False

    @property
    def empty(self) -> bool:
        return not self.text.strip()

    @property
    def in_table(self) -> bool:
        return self.cell is not None


def _part_order(name: str) -> tuple[int, str]:
    kind = 0 if name == "document" else 1 if name.startswith("header") else 2
    return kind, name


class LoadedDocx:
    """A .docx opened for reading or editing, with its paragraphs indexed by id."""

    def __init__(self, data: bytes):
        try:
            self.document = docx.Document(io.BytesIO(data))
        except (PackageNotFoundError, KeyError, ValueError, etree.XMLSyntaxError,
                zipfile.BadZipFile) as exc:
            raise InvalidDocx("The file is not a readable Word document (.docx).") from exc
        self.parts: dict[str, etree._Element] = {}
        for part in self.document.part.package.iter_parts():
            m = _STORY_PART.match(str(part.partname))
            if m and hasattr(part, "element"):
                self.parts[m.group(1)] = part.element
        self.parts = dict(sorted(self.parts.items(), key=lambda kv: _part_order(kv[0])))
        self.paragraphs: dict[str, etree._Element] = {}
        for name, root in self.parts.items():
            for i, p in enumerate(ox.iter_paragraphs(root)):
                self.paragraphs[f"{name}:{i}"] = p

    def save(self) -> bytes:
        buf = io.BytesIO()
        self.document.save(buf)
        return buf.getvalue()


def _info(pid: str, p: etree._Element, tables: dict) -> ParagraphInfo:
    part, idx = pid.split(":")
    runs: list[tuple[str, list[str]]] = []
    for r in ox.paragraph_runs(p):
        text = "".join(
            pc.text for pc in ox.paragraph_pieces(p) if pc.run is r
        )
        if not text:
            continue
        fmt = ox.run_format(r)
        if runs and runs[-1][1] == fmt:
            runs[-1] = (runs[-1][0] + text, fmt)
        else:
            runs.append((text, fmt))
    ppr = p.find(ox.PPR)
    style = level = None
    if ppr is not None:
        ps = ppr.find(ox.w("pStyle"))
        style = ps.get(ox.w("val")) if ps is not None else None
        num = ppr.find(ox.w("numPr"))
        if num is not None:
            ilvl = num.find(ox.w("ilvl"))
            level = int(ilvl.get(ox.w("val"))) if ilvl is not None else 0
    return ParagraphInfo(
        id=pid,
        part=part,
        index=int(idx),
        text=ox.paragraph_text(p),
        runs=runs,
        style=style,
        cell=_cell(p, tables),
        list_level=level,
        page_break=ox.has_page_break(p),
    )


def _cell(p: etree._Element, tables: dict) -> tuple[int, int, int] | None:
    found = ox.cell_of(p)
    if found is None:
        return None
    tc, tr, tbl = found
    rows = [r for r in tbl if r.tag == ox.TR]
    cells = [c for c in tr if c.tag == ox.TC]
    return tables.get(tbl, 0), rows.index(tr) + 1, cells.index(tc) + 1


def read_paragraphs(data: bytes) -> list[ParagraphInfo]:
    doc = LoadedDocx(data)
    tables = {}
    for root in doc.parts.values():
        for i, tbl in enumerate(root.iter(ox.TBL)):
            tables[tbl] = i + 1
    return [_info(pid, p, tables) for pid, p in doc.paragraphs.items()]


def _short(flag: str) -> str:
    if flag.startswith("color:"):
        return "#" + flag[6:]
    if flag.startswith("size:"):
        return flag[5:]
    return {"bold": "b", "italic": "i", "underline": "u"}.get(flag, flag)


def describe_for_model(paragraphs: list[ParagraphInfo]) -> str:
    """One compact JSON line per paragraph: the template as the model sees it.

    `text` is the exact text (tabs as \\t). `fmt` lists the runs that have direct
    formatting, as [text, "b i #RRGGBB 12pt"], so the model can tell a grey italic
    instruction from a bold heading without the full XML.
    """
    lines = []
    for p in paragraphs:
        item: dict = {"id": p.id, "text": p.text}
        fmt = [[t, " ".join(_short(f) for f in flags)] for t, flags in p.runs
               if flags and t.strip()]
        if fmt:
            item["fmt"] = fmt
        if p.style:
            item["style"] = p.style
        if p.cell:
            item["cell"] = "table {} row {} col {}".format(*p.cell)
        if p.list_level is not None:
            item["list_level"] = p.list_level
        if p.page_break:
            item["page_break"] = True
        lines.append(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(lines)
