"""Fills a template with a candidate's data, following a validated TemplateSpec.

Rendering is deterministic: no model is involved. The original .docx is opened, the
paragraphs named by the spec are edited in place or cloned, and the package is saved
again. Every part of the template that the spec does not touch (styles, theme,
numbering, header and footer layout, fields, section properties) is left as it was.
"""

from __future__ import annotations

from typing import Any

from lxml import etree

from . import ooxml as ox
from .reader import LoadedDocx
from .spec import (
    Condition,
    FieldSpec,
    ParagraphTemplate,
    RepeatBlock,
    TemplateSpec,
    _find,
    _segments,
    find_field,
    item_relative,
    iter_paragraph_templates,
)

_MISSING = object()


class RenderError(RuntimeError):
    pass


def is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def to_text(value: Any) -> str:
    if is_empty(value):
        return ""
    if isinstance(value, list):
        return ", ".join(to_text(v) for v in value if not is_empty(v))
    return str(value).strip()


class Scope:
    """Data of the current list item, with access to enclosing items and the root."""

    def __init__(self, data: Any, fields: list[FieldSpec], parent: Scope | None = None):
        self.data = data
        self.fields = fields
        self.parent = parent

    def child(self, data: Any, fields: list[FieldSpec]) -> Scope:
        return Scope(data, fields, self)

    @property
    def chain(self) -> list[Scope]:
        out, s = [], self
        while s:
            out.append(s)
            s = s.parent
        return out  # innermost first

    @property
    def field_scopes(self) -> list[list[FieldSpec]]:
        return [s.fields for s in reversed(self.chain)]  # outermost first

    def resolve(self, path: str) -> Any:
        segs = _segments(path)
        scopes = [self.chain[-1]] if path.startswith("$.") else self.chain
        for s in scopes:
            value = _walk(s.data, segs)
            if value is not _MISSING:
                return value
        return None

    def field(self, path: str) -> FieldSpec | None:
        return find_field(path, self.field_scopes)


def _walk(data: Any, segs: list[str]) -> Any:
    cur = data
    for seg in segs:
        if isinstance(cur, dict):
            if seg not in cur:
                return _MISSING
            cur = cur[seg]
        elif isinstance(cur, list) and seg.isdigit():
            i = int(seg)
            cur = cur[i] if i < len(cur) else None
        elif cur is None:
            return None
        else:
            return _MISSING
    return cur


def _holds(cond: Condition, scope: Scope) -> bool:
    value = scope.resolve(cond.field)
    if cond.op == "present":
        return not is_empty(value)
    if cond.op == "absent":
        return is_empty(value)
    n = len(value) if isinstance(value, list) else 0
    if cond.op == "count_eq":
        return n == cond.value
    if cond.op == "count_gte":
        return n >= (cond.value or 0)
    return False


def _choose_variant(rb: RepeatBlock, scope: Scope):
    for v in rb.variants:
        if all(_holds(c, scope) for c in v.when):
            return v
    return rb.variants[-1]


_SEPARATORS = (", ", ": ", ". ", " – ", " — ", " - ", " | ", " · ", "; ")


def _with_separator(text: str, start: int, end: int, spans: list[tuple[int, int]]):
    """Widen the span of a value that is missing so its punctuation goes with it:
    "Planner, 2005–2011: key achievement" without an achievement reads
    "Planner, 2005–2011", and "Degree (YYYY)" without a year reads "Degree"."""

    def free(a: int, b: int) -> bool:  # does not touch another value's span
        return all(b <= x or a >= y for x, y in spans if (x, y) != (start, end))

    if text[start - 1:start] == "(" and text[end:end + 1] == ")":
        a = start - 2 if text[start - 2:start - 1] == " " else start - 1
        if free(a, end + 1):
            return a, end + 1
    for sep in _SEPARATORS:
        if sep == ": " and all(b != start - len(sep) for _, b in spans):
            continue  # the colon of a label ("Mobile: [number]"), which stays
        if text[:start].endswith(sep) and free(start - len(sep), end):
            return start - len(sep), end
    for sep in _SEPARATORS:
        if text[end:].startswith(sep) and free(start, end + len(sep)):
            return start, end + len(sep)
    return start, end


def fill_paragraph(p: etree._Element, pt: ParagraphTemplate, scope: Scope) -> bool:
    """Fill one paragraph. Returns False when the paragraph must be removed."""
    text = ox.paragraph_text(p)
    resolved = [(slot, to_text(scope.resolve(slot.field))) for slot in pt.slots]

    static = text
    for slot, _ in resolved:
        if slot.mode == "replace" and slot.match:
            static = static.replace(slot.match, "", 1)
    if resolved and all(not v for _, v in resolved) and not static.strip():
        # A pure placeholder with nothing to show goes, unless its field asks to keep the
        # line (its label may be elsewhere, e.g. in the next cell of a table row).
        spec = scope.field(pt.primary_field) if pt.primary_field else None
        # Inside a list there is no label to keep: an empty line would only break the layout.
        if spec is None or spec.missing != "keep_label" or scope.parent is not None:
            return False

    if pt.primary_field and is_empty(scope.resolve(pt.primary_field)):
        spec = scope.field(pt.primary_field)
        if spec is not None and spec.missing == "remove_line":
            return False

    def bold(slot) -> bool:
        return bool(slot.bold_if) and not is_empty(scope.resolve(slot.bold_if))

    replacements = []
    for slot, value in resolved:
        if slot.mode == "replace":
            pos = _find(text, slot.match or "", slot.occurrence)
            if pos < 0:
                raise RenderError(f"Text {slot.match!r} not found in paragraph {pt.id}.")
            replacements.append((pos, pos + len(slot.match), value, bold(slot)))
    spans = [(a, b) for a, b, *_ in replacements]
    replacements = [
        (*_with_separator(text, a, b, spans), v, strong) if not v else (a, b, v, strong)
        for a, b, v, strong in replacements
    ]
    for start, end, value, strong in sorted(replacements, reverse=True):
        ox.replace_span(p, start, end, value)
        if strong and value:
            ox.set_bold(p, start, start + len(value))
    for slot, value in resolved:
        if slot.mode == "append" and value:
            ox.append_text(p, value, bold=bold(slot))
    return True


class _Renderer:
    def __init__(self, template: bytes, spec: TemplateSpec, data: dict[str, Any]):
        self.doc = LoadedDocx(template)
        self.spec = spec
        self.root = Scope(data, spec.fields)
        ids = {pt.id for rb in spec.repeats for v in rb.variants
               for pt in iter_paragraph_templates(v.elements)}
        missing = [i for i in ids | {pt.id for pt in spec.fills} if i not in self.doc.paragraphs]
        if missing:
            raise RenderError(f"Paragraphs not found in template: {', '.join(sorted(missing))}")
        # Pristine copies of every prototype, taken before anything is edited. For lists
        # laid out as table rows, the whole row is kept, and where the paragraph sits in it.
        self.prototypes = {i: ox.clone_paragraph(self.doc.paragraphs[i]) for i in ids}
        self.rows: dict[str, tuple[int, etree._Element]] = {}
        for i in ids:
            found = ox.cell_of(self.doc.paragraphs[i])
            if found:
                row = found[1]
                self.rows[i] = (id(row), row)
        self.row_copies = {key: ox.clone_paragraph(row) for key, row in self.rows.values()}
        self.to_remove: list[etree._Element] = []

    # ------------------------------------------------------------------ paragraphs
    def render_elements(self, elements, scope: Scope) -> list[etree._Element]:
        out: list[etree._Element] = []
        for el in elements:
            if isinstance(el, ParagraphTemplate):
                p = ox.clone_paragraph(self.prototypes[el.id])
                if fill_paragraph(p, el, scope):
                    out.append(p)
            else:
                out.extend(self.render_repeat(el, scope))
        return out

    # ------------------------------------------------------------------ table rows
    def render_rows(self, elements, scope: Scope) -> list[etree._Element]:
        """One copy of each prototype row for this item, its paragraphs filled in place."""
        out: list[etree._Element] = []
        done: dict[int, etree._Element] = {}
        for el in elements:
            if not isinstance(el, ParagraphTemplate):
                continue
            key, original = self.rows[el.id]
            if key not in done:
                done[key] = ox.clone_paragraph(self.row_copies[key])
                out.append(done[key])
            index = list(ox.iter_paragraphs(original)).index(self.doc.paragraphs[el.id])
            p = list(ox.iter_paragraphs(done[key]))[index]
            if not fill_paragraph(p, el, scope):
                ox.clear_paragraph(p)  # a cell keeps its (now empty) paragraph
        return out

    def render_repeat(self, rb: RepeatBlock, scope: Scope) -> list[etree._Element]:
        items = scope.resolve(rb.field)
        if not isinstance(items, list):
            return []
        list_field = scope.field(rb.field)
        item_fields = list_field.fields if list_field else []
        out: list[etree._Element] = []
        for item in items:
            if is_empty(item):
                continue
            child = scope.child(item, item_fields)
            elements = _choose_variant(rb, child).elements
            if rb.unit == "table_row":
                out.extend(self.render_rows(elements, child))
            else:
                out.extend(self.render_elements(elements, child))
        return out

    # ------------------------------------------------------------------------ run
    def run(self) -> bytes:
        paragraphs = self.doc.paragraphs
        rows_to_remove: list[etree._Element] = []
        for rb in self.spec.repeats:
            generated = self.render_repeat(rb, self.root)
            if rb.unit == "table_row":
                region_rows = []
                for pid in rb.region:
                    row = ox.cell_of(paragraphs[pid])[1]
                    if row not in region_rows:
                        region_rows.append(row)
                anchor = region_rows[0]
                rows_to_remove.extend(region_rows)
            else:
                anchor = paragraphs[rb.region[0]]
                self.to_remove.extend(paragraphs[i] for i in rb.region)
            parent = anchor.getparent()
            idx = parent.index(anchor)
            for offset, el in enumerate(generated):
                parent.insert(idx + offset, el)
            if not generated:
                lf = self.root.field(rb.field)
                if lf is not None and lf.missing == "remove_line":
                    self.to_remove.extend(paragraphs[i] for i in rb.heading)

        # Rows of a label/value table that hold a single filled field.
        # (lxml returns the same proxy for a node while a reference to it is alive, so
        # rows are used as keys directly; the dict keeps them alive.)
        fills_per_row: dict[etree._Element, int] = {}
        for pt in self.spec.fills:
            found = ox.cell_of(paragraphs[pt.id])
            if found:
                fills_per_row[found[1]] = fills_per_row.get(found[1], 0) + 1

        for pt in self.spec.fills:
            p = paragraphs[pt.id]
            if not fill_paragraph(p, pt, self.root):
                found = ox.cell_of(p)
                if found and fills_per_row.get(found[1]) == 1:
                    rows_to_remove.append(found[1])  # "remove the line" = the whole row
                else:
                    self.to_remove.append(p)

        for note in self.spec.erase:
            p = paragraphs.get(note.id)
            text = ox.paragraph_text(p) if p is not None else ""
            if (at := text.find(note.text)) >= 0:
                start = len(text[:at].rstrip(" "))  # with the space that separated it
                ox.replace_span(p, start, at + len(note.text), "")

        self.to_remove.extend(paragraphs[i] for i in self.spec.remove if i in paragraphs)
        for p in self.to_remove:
            ox.remove_paragraph(p)
        for row in rows_to_remove:
            table = row.getparent()
            if table is not None:
                table.remove(row)
                if not table.findall(ox.TR):
                    ox.remove_table(table)
        return self.doc.save()


def render(template: bytes, spec: TemplateSpec, data: dict[str, Any]) -> bytes:
    """Return the report (.docx bytes) for one candidate."""
    return _Renderer(template, item_relative(spec), data).run()
