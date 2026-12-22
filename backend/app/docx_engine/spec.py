"""The interpretation of a template: what data it asks for and where each value goes.

A TemplateSpec is produced once per template version (by the model, checked by
`validate_spec`, reviewed by a manager) and then applied deterministically to every
report. It has two halves:

* `fields`: the data the template asks for. It becomes the extraction schema, so a
  new field in a template is a new field in the extraction without a code change.
* the layout (`fills`, `repeats`, `remove`): which paragraphs receive which field,
  which example paragraphs repeat for every item of a list, and which paragraphs
  are instructions to delete.
"""

from __future__ import annotations

import itertools
import re
from typing import Literal

from pydantic import BaseModel, Field

from .reader import ParagraphInfo

Source = Literal[
    "cv",  # extracted from the candidate's CV
    "position_title",  # job title of the position
    "hiring_company",  # the company that is hiring
    "report_date",  # date the report is generated
    "prepared_by",  # the signed-in user who generates the report
]
MissingPolicy = Literal["remove_line", "keep_label"]


class FieldSpec(BaseModel):
    key: str = Field(description="snake_case identifier, unique among its siblings")
    label: str = Field(
        description="Short readable name of this data for people, e.g. 'Mobile', 'Period' "
        "(never a placeholder such as XXXX)"
    )
    description: str = Field(
        description="What to extract and how to write it (format, order, length)"
    )
    kind: Literal["text", "list"]
    source: Source = "cv"
    missing: MissingPolicy = Field(
        default="keep_label",
        description="When there is no value: remove the whole line (label included), "
        "or keep the label and leave the value blank. For a list: remove or keep its "
        "section heading.",
    )
    fields: list[FieldSpec] = Field(
        default_factory=list, description="The fields of one item, when kind is list"
    )
    date_format: str | None = Field(
        default=None,
        description="For source report_date only: strftime pattern matching the template's "
        "example, e.g. '%B %Y' for 'March 2025', '%d %B %Y' for 'DD Month YYYY'",
    )


class Slot(BaseModel):
    field: str = Field(
        description="Field path, relative to the current list item, e.g. 'title', "
        "'positions.0.title' or 'company'. Unresolved names are looked up in the "
        "enclosing items and then at the top level."
    )
    mode: Literal["replace", "append"] = Field(
        description="replace: substitute the text in `match`. append: add the value "
        "at the end of the paragraph (after a label such as 'Mobile:\\t')."
    )
    match: str | None = Field(
        default=None,
        description="Exact text of the paragraph that the value replaces (replace mode)",
    )
    occurrence: int = Field(default=0, description="Which occurrence of `match`, from 0")
    bold_if: str | None = Field(
        default=None,
        description="Only when the template instructs to put some items in bold: the field "
        "(same paths as `field`) that has a value just for those items",
    )


class ParagraphTemplate(BaseModel):
    type: Literal["paragraph"] = "paragraph"
    id: str
    slots: list[Slot] = Field(default_factory=list)
    primary_field: str | None = Field(
        default=None,
        description="The field whose absence triggers its missing policy for this line",
    )


class Condition(BaseModel):
    field: str
    op: Literal["count_eq", "count_gte", "present", "absent"]
    value: int | None = None


class Variant(BaseModel):
    when: list[Condition] = Field(
        default_factory=list, description="All must hold. Empty means: the default variant"
    )
    elements: list[ParagraphTemplate | RepeatBlock]


class RepeatBlock(BaseModel):
    type: Literal["repeat"] = "repeat"
    field: str = Field(description="The list field this block repeats over")
    unit: Literal["paragraph", "table_row"] = Field(
        default="paragraph",
        description="paragraph: the prototypes are paragraphs, cloned once per item. "
        "table_row: the list is laid out as table rows (one row per item); the region is "
        "every paragraph of the example rows and the prototypes are the paragraphs of one "
        "example row, whose whole row is cloned per item. Header rows stay outside the region.",
    )
    region: list[str] = Field(
        description="Ids of every example paragraph of the list, all consecutive. "
        "They are removed and replaced by the generated items."
    )
    heading: list[str] = Field(
        default_factory=list,
        description="Section heading paragraphs, removed with the list when it is empty "
        "and the field's missing policy is remove_line (top-level lists only)",
    )
    variants: list[Variant]


Variant.model_rebuild()


class WriterNote(BaseModel):
    id: str
    text: str = Field(description="The exact words to delete, brackets included")


class TemplateSpec(BaseModel):
    fields: list[FieldSpec]
    fills: list[ParagraphTemplate] = Field(default_factory=list)
    repeats: list[RepeatBlock] = Field(default_factory=list)
    remove: list[str] = Field(
        default_factory=list,
        description="Only paragraphs that are instructions for the report writer and are "
        "not already in a list region (never a heading, a label or a filled paragraph). "
        "They are always deleted from reports.",
    )
    erase: list[WriterNote] = Field(
        default_factory=list,
        description="Instructions for the report writer inside a heading or a line that "
        "stays, e.g. '(delete if empty)' in 'Board roles (delete if empty)'",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Ambiguities and assumptions, shown to the manager during review",
    )


_FILLER_RUN = re.compile(r"(_{2,}|\.{3,}|X{2,}|x{3,}|-{3,}|\*{3,})")


def _resolve_match(text: str, match: str) -> str:
    """A placeholder of repeated characters ("______", "XXXX", "....") that the model
    copied with a different count is resolved to the run that is really in the text,
    when there is exactly one such run of that character."""
    if not match or match in text:
        return match
    shape = _FILLER_RUN.fullmatch(match.strip())
    if not shape:
        return match
    char = re.escape(shape.group(0)[0])
    runs = re.findall(f"{char}{{2,}}", text)
    return runs[0] if len(set(runs)) == 1 else match


def normalise_spec(spec: TemplateSpec, paragraphs: list[ParagraphInfo] | None = None
                   ) -> TemplateSpec:
    """Resolve slips whose correction is unambiguous, before validation.

    * A paragraph that is an example of a list belongs to that list: if the model also
      listed it as a filled paragraph, that duplicate is dropped.
    * A paragraph listed for removal that is in a list region is removed with the region;
      one that is a heading or a filled paragraph keeps that role.
    * An example value replaced in one place ("Halden Labs" on the cover) is replaced in
      every other sentence, header or footer that names it: left there, a report would name
      another client or candidate.
    * A repeated-character placeholder copied with the wrong length is matched to the
      text (models miscount underscores).
    * A value appended to a line whose only placeholder is a bracket ("Salary: [amount]")
      takes the place of that bracket. The same in a list, for the example word at the end
      of a line ("XXXX\\tPosition"), which would give "PositionChief Executive Officer".
    * An instruction to erase that is the whole paragraph removes the paragraph; one that is
      not in the text, or belongs to a list or a placeholder, is dropped.
    * Inside a list, a field written with the list's name in front ("education.entry"
      instead of "entry") is made relative to the item, as the renderer reads it.
    Everything else is left to `validate_spec`, whose problems go back to the model.
    """
    for rb in spec.repeats:
        _relative_to_items(rb, [spec.fields])

    in_lists: set[str] = set()
    for rb in spec.repeats:
        in_lists |= set(rb.region)
    spec.fills = [pt for pt in spec.fills if pt.id not in in_lists]

    taken = {pt.id for pt in spec.fills} | in_lists
    for rb in spec.repeats:
        taken |= set(rb.heading)
    spec.remove = [pid for pid in dict.fromkeys(spec.remove) if pid not in taken]

    if paragraphs is not None:
        text = {p.id: p.text for p in paragraphs}
        prototypes = [pt for rb in spec.repeats for v in rb.variants
                      for pt in iter_paragraph_templates(v.elements)]
        for pt in prototypes:
            _replace_example_word(pt, text.get(pt.id, ""))
        templates = [*spec.fills, *prototypes]
        for pt in templates:
            for slot in pt.slots:
                if slot.mode == "replace" and pt.id in text:
                    slot.match = _resolve_match(text[pt.id], slot.match)
            if len(pt.slots) == 1 and pt.slots[0].mode == "append":
                brackets = _BRACKET.findall(text.get(pt.id, ""))
                if len(brackets) == 1 and text[pt.id].rstrip().endswith(brackets[0]):
                    pt.slots[0].mode, pt.slots[0].match = "replace", brackets[0]
                    pt.slots[0].occurrence = 0
        _tidy_erase(spec, text, in_lists)
        for p, value, nth, field in _repeated_examples(spec, paragraphs):
            if _names_it_in_passing(p, value, nth):
                fill = next((pt for pt in spec.fills if pt.id == p.id), None)
                if fill is None:
                    fill = ParagraphTemplate(id=p.id)
                    spec.fills.append(fill)
                fill.slots.append(Slot(field=field, mode="replace", match=value, occurrence=nth))
    return spec


_BRACKET = re.compile(r"\[[^\]]+\]")


def _replace_example_word(pt: ParagraphTemplate, text: str) -> None:
    """Turn "append after XXXX\\tPosition" into "replace Position"."""
    appended = [s for s in pt.slots if s.mode == "append"]
    start = text.rfind("\t") + 1
    word = text[start:].strip()
    if len(appended) != 1 or not word or not (word[-1].isalnum() or word[-1] in "])."):
        return
    if any(s.match and (s.match in word or word in s.match) for s in pt.slots):
        return
    slot = appended[0]
    slot.mode, slot.match, slot.occurrence = "replace", word, text[:start].count(word)


def _tidy_erase(spec: TemplateSpec, text: dict[str, str], in_lists: set[str]) -> None:
    placeholders = {pt.id: [s.match for s in pt.slots if s.match] for pt in spec.fills}
    headings = {pid for rb in spec.repeats for pid in rb.heading}
    kept = []
    for note in spec.erase:
        words, line = note.text.strip(), text.get(note.id, "")
        if not words or words not in line or note.id in in_lists or note.id in spec.remove \
                or any(m in words or words in m for m in placeholders.get(note.id, [])):
            continue
        if words != line.strip():
            kept.append(WriterNote(id=note.id, text=words))
        elif note.id not in placeholders and note.id not in headings:
            spec.remove.append(note.id)
    spec.erase = kept


# Two or more capitalised words ("Halden Labs"), or a bracketed name ("[Client Name]").
_DISTINCTIVE = re.compile(r"\[[^\]]+\]|[^\W\d_a-z][\w.&'’-]*(\s+[^\W\d_a-z][\w.&'’-]*)+")


def _repeated_examples(spec: TemplateSpec, paragraphs: list[ParagraphInfo]
                       ) -> list[tuple[ParagraphInfo, str, int, str]]:
    """Places where an example value that is replaced elsewhere is still written: the
    paragraph, the value, which occurrence of it, and the field that replaces it."""
    examples: dict[str, str] = {}
    for pt in spec.fills:
        for slot in pt.slots:
            if slot.mode == "replace" and slot.match and _DISTINCTIVE.fullmatch(slot.match):
                examples.setdefault(slot.match, slot.field)
    skip = set(spec.remove)
    for rb in spec.repeats:
        skip |= set(rb.region) | set(rb.heading)
    slots = {pt.id: [s for s in pt.slots if s.match] for pt in spec.fills}
    out = []
    for p in paragraphs:
        for value, field in examples.items():
            mine = slots.get(p.id, [])
            if p.id in skip or any(s.match != value and (value in s.match or s.match in value)
                                   for s in mine):
                continue
            replaced = {s.occurrence for s in mine if s.match == value}
            out += [(p, value, nth, field) for nth in range(p.text.count(value))
                    if nth not in replaced]
    return out


def _names_it_in_passing(p: ParagraphInfo, value: str, nth: int) -> bool:
    """True inside a sentence, header or footer; false where it may be a label ("Job Title:")."""
    after = p.text[_find(p.text, value, nth) + len(value):]
    if p.cell is not None or after[:1] in (":", "\t"):
        return False
    return len(p.text.split()) >= 8 or p.id.startswith(("header", "footer"))


def item_relative(spec: TemplateSpec) -> TemplateSpec:
    """A copy whose fields inside lists are named relative to the item (see normalise_spec).
    The renderer uses it, so specs stored before that rule existed render correctly too."""
    spec = spec.model_copy(deep=True)
    for rb in spec.repeats:
        _relative_to_items(rb, [spec.fields])
    return spec


def _relative_to_items(rb: RepeatBlock, scopes: list[list[FieldSpec]],
                       written_as: str | None = None) -> None:
    lf = find_field(rb.field, scopes)
    if lf is None or lf.kind != "list":
        return
    # The names the model may have put in front: the list's path as written, and its key.
    prefixes = {rb.field, written_as or rb.field, *_segments(rb.field)[-1:]}

    def rel(path: str | None) -> str | None:
        if not path or path.startswith("$."):
            return path
        for prefix in prefixes:
            if path.startswith(prefix + "."):
                rest = path[len(prefix) + 1:]
                rest = re.sub(r"^\d+\.", "", rest)  # "education.0.entry"
                if rest and find_field(rest, [lf.fields]) is not None:
                    return rest
        return path

    for v in rb.variants:
        for c in v.when:
            c.field = rel(c.field) or c.field
        for el in v.elements:
            if isinstance(el, ParagraphTemplate):
                for slot in el.slots:
                    slot.field = rel(slot.field) or slot.field
                    slot.bold_if = rel(slot.bold_if)
                el.primary_field = rel(el.primary_field)
            else:
                written = el.field
                el.field = rel(el.field) or el.field
                _relative_to_items(el, [*scopes, lf.fields], written)


# --------------------------------------------------------------------------- lookup

_INDEX = re.compile(r"^\d+$")


def _segments(path: str) -> list[str]:
    return [s for s in path.removeprefix("$.").split(".") if s]


def find_field(path: str, scopes: list[list[FieldSpec]]) -> FieldSpec | None:
    """Resolve a slot path against the field schema, innermost scope first."""
    segs = _segments(path)
    candidates = [scopes[0]] if path.startswith("$.") else list(reversed(scopes))
    for fields in candidates:
        current: list[FieldSpec] | None = fields
        found: FieldSpec | None = None
        for seg in segs:
            if _INDEX.match(seg):
                if found is None or found.kind != "list":
                    found = None
                    break
                continue
            if current is None:
                found = None
                break
            found = next((f for f in current if f.key == seg), None)
            if found is None:
                break
            current = found.fields if found.kind == "list" else None
        if found is not None:
            return found
    return None


def iter_paragraph_templates(elements):
    for el in elements:
        if isinstance(el, ParagraphTemplate):
            yield el
        else:
            for v in el.variants:
                yield from iter_paragraph_templates(v.elements)


# ----------------------------------------------------------------------- validation


def validate_spec(spec: TemplateSpec, paragraphs: list[ParagraphInfo]) -> list[str]:
    """Deterministic checks that an interpretation can be applied to this template.

    Returns a list of problems in plain words; empty means valid. These messages are
    also sent back to the model when it has to correct its interpretation.
    """
    errors: list[str] = []
    by_id = {p.id: p for p in paragraphs}
    order = {p.id: i for i, p in enumerate(paragraphs)}

    def check_fields(fields: list[FieldSpec], where: str, top: bool) -> None:
        keys = [f.key for f in fields]
        for dup in {k for k in keys if keys.count(k) > 1}:
            errors.append(f"Duplicate field key '{dup}' in {where}.")
        for f in fields:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", f.key):
                errors.append(f"Field key '{f.key}' must be snake_case.")
            if f.kind == "list" and not f.fields:
                errors.append(f"List field '{f.key}' has no item fields.")
            if f.kind == "text" and f.fields:
                errors.append(f"Text field '{f.key}' cannot have item fields.")
            if f.source != "cv" and (not top or f.kind != "text"):
                errors.append(f"Field '{f.key}': only top-level text fields can have source "
                              f"'{f.source}'.")
            check_fields(f.fields, f"'{f.key}'", False)

    check_fields(spec.fields, "the top level", True)

    used: dict[str, str] = {}

    def claim(pid: str, role: str) -> None:
        if pid not in by_id:
            errors.append(f"Paragraph '{pid}' ({role}) does not exist.")
        elif pid in used and used[pid] != role:
            errors.append(f"Paragraph '{pid}' is used both as {used[pid]} and as {role}.")
        else:
            used[pid] = role

    def check_paragraph(pt: ParagraphTemplate, scopes: list[list[FieldSpec]], role: str | None):
        if role:
            claim(pt.id, role)
        info = by_id.get(pt.id)
        if info is None and not role:
            errors.append(f"Paragraph '{pt.id}' does not exist.")
        if info is None:
            return
        spans: list[tuple[int, int]] = []
        for slot in pt.slots:
            if find_field(slot.field, scopes) is None:
                errors.append(f"Paragraph '{pt.id}': field '{slot.field}' is not defined.")
            if slot.bold_if and find_field(slot.bold_if, scopes) is None:
                errors.append(f"Paragraph '{pt.id}': bold_if field '{slot.bold_if}' is not "
                              "defined.")
            if slot.mode == "replace":
                if not slot.match:
                    errors.append(f"Paragraph '{pt.id}': a replace slot needs `match`.")
                    continue
                pos = _find(info.text, slot.match, slot.occurrence)
                if pos < 0:
                    errors.append(f"Paragraph '{pt.id}': text {slot.match!r} not found in "
                                  f"{info.text!r}.")
                    continue
                if slot.match[0] in "\t\n" or slot.match[-1] in "\t\n":
                    errors.append(f"Paragraph '{pt.id}': `match` {slot.match!r} must not "
                                  "start or end with a tab or line break.")
                spans.append((pos, pos + len(slot.match)))
        spans.sort()
        for (_a1, b1), (a2, _b2) in itertools.pairwise(spans):
            if a2 < b1:
                errors.append(f"Paragraph '{pt.id}': two slots overlap.")
        if pt.primary_field and find_field(pt.primary_field, scopes) is None:
            errors.append(f"Paragraph '{pt.id}': primary field '{pt.primary_field}' is not "
                          "defined.")

    for pt in spec.fills:
        check_paragraph(pt, [spec.fields], "a filled paragraph")

    def check_repeat(rb: RepeatBlock, scopes: list[list[FieldSpec]], top: bool):
        lf = find_field(rb.field, scopes)
        if lf is None or lf.kind != "list":
            errors.append(f"Repeat over '{rb.field}': not a list field.")
            return
        if not rb.region:
            errors.append(f"Repeat over '{rb.field}' has an empty region.")
        if top:
            for pid in rb.region:
                claim(pid, f"example of '{rb.field}'")
            for pid in rb.heading:
                claim(pid, f"heading of '{rb.field}'")
            idx = [order.get(pid, -1) for pid in rb.region]
            if -1 not in idx and sorted(idx) != list(range(min(idx), max(idx) + 1)):
                errors.append(f"Region of '{rb.field}' must be consecutive paragraphs.")
            parts = {pid.split(":")[0] for pid in rb.region}
            if len(parts) > 1:
                errors.append(f"Region of '{rb.field}' spans several parts of the document.")
            cells = [by_id[pid].cell for pid in rb.region if pid in by_id]
            if rb.unit == "table_row":
                if any(c is None for c in cells):
                    errors.append(f"Region of '{rb.field}' is a table_row list but has "
                                  "paragraphs outside a table.")
                elif cells:
                    tables = {c[0] for c in cells}
                    rows = sorted({c[1] for c in cells})
                    if len(tables) > 1:
                        errors.append(f"Rows of '{rb.field}' must be in one table.")
                    elif rows != list(range(rows[0], rows[-1] + 1)):
                        errors.append(f"Rows of '{rb.field}' must be consecutive.")
            elif cells and any(c is not None for c in cells) and \
                    len({(c[0], c[1]) for c in cells if c}) > 1:
                errors.append(f"Region of '{rb.field}' spans several table rows: use "
                              "unit table_row.")
        if not rb.variants:
            errors.append(f"Repeat over '{rb.field}' has no variants.")
        inner = [*scopes, lf.fields]
        region = set(rb.region)
        for v in rb.variants:
            for c in v.when:
                cf = find_field(c.field, inner)
                if cf is None:
                    errors.append(f"Condition on unknown field '{c.field}' in '{rb.field}'.")
                elif c.op.startswith("count") and cf.kind != "list":
                    errors.append(f"Condition {c.op} on '{c.field}' needs a list field.")
                if c.op.startswith("count") and c.value is None:
                    errors.append(f"Condition {c.op} on '{c.field}' needs a value.")
            for el in v.elements:
                if isinstance(el, ParagraphTemplate):
                    if el.id not in region:
                        errors.append(f"Prototype '{el.id}' of '{rb.field}' is outside its "
                                      "region.")
                    check_paragraph(el, inner, None)  # already claimed with the region
                else:
                    if rb.unit == "table_row":
                        errors.append(f"Nested list '{el.field}' inside the table rows of "
                                      f"'{rb.field}' is not supported.")
                    if not set(el.region) <= region:
                        errors.append(f"Nested list '{el.field}' must lie inside the region "
                                      f"of '{rb.field}'.")
                    check_repeat(el, inner, False)

    for rb in spec.repeats:
        check_repeat(rb, [spec.fields], True)

    for pid in spec.remove:
        claim(pid, "an instruction to remove")

    # Every field must land somewhere, otherwise its data is extracted and then lost.
    placed: set[int] = set()

    def mark_slots(elements, scopes):
        for el in elements:
            if isinstance(el, ParagraphTemplate):
                for slot in el.slots:
                    for path in (slot.field, slot.bold_if):
                        if path and (f := find_field(path, scopes)):
                            placed.add(id(f))
            else:
                mark_repeat(el, scopes)

    def mark_repeat(rb: RepeatBlock, scopes):
        lf = find_field(rb.field, scopes)
        if lf is None:
            return
        placed.add(id(lf))
        for v in rb.variants:
            mark_slots(v.elements, [*scopes, lf.fields])

    mark_slots(spec.fills, [spec.fields])
    for rb in spec.repeats:
        mark_repeat(rb, [spec.fields])

    def check_placed(fields: list[FieldSpec], prefix: str):
        for f in fields:
            if id(f) not in placed:
                errors.append(f"Field '{prefix}{f.key}' is defined but never placed in the "
                              "template: add a slot for it (e.g. append after the tab) or drop "
                              "the field.")
            check_placed(f.fields, f"{prefix}{f.key}.")

    check_placed(spec.fields, "")
    return errors


def weak_points(spec: TemplateSpec, paragraphs: list[ParagraphInfo]) -> list[str]:
    """Choices that can be applied but would lose the template's layout. The model is asked
    once to improve them; a valid interpretation is never rejected because of them."""
    text = {p.id: p.text for p in paragraphs}
    out = []
    for rb in spec.repeats:
        for v in rb.variants:
            for pt in iter_paragraph_templates(v.elements):
                t = text.get(pt.id, "")
                if t.strip() and t.endswith("\t") and len(pt.slots) == 1 \
                        and pt.slots[0].mode == "replace":
                    out.append(f"Paragraph '{pt.id}' is {t!r}: the mask is the period and the "
                               "empty space after the tab is for the rest of the item. Use two "
                               "fields: the period replaces the mask and the description is "
                               "appended after the tab.")
    untouched = _untouched(spec)
    for a, b in itertools.pairwise(paragraphs):
        if a.text == b.text and _BRACKET.fullmatch(a.text.strip()) and untouched(a.id) \
                and untouched(b.id) and (not out or repr(a.text) not in out[-1]):
            out.append(f"Paragraphs '{a.id}' and '{b.id}' repeat {a.text!r}: they are examples of "
                       "a list. Make it a list field with a repeat block.")
    before = {b.id: a for a, b in itertools.pairwise(paragraphs)}
    for rb in spec.repeats:
        p = before.get(rb.region[0]) if rb.region else None
        if p is not None and untouched(p.id) and _BRACKET.fullmatch(p.text.strip()):
            out.append(f"Paragraph '{p.id}' {p.text.strip()!r} stays in the report above the list "
                       f"'{rb.field}'. If it says how to write that list, put it in `remove` and "
                       "follow it in the field's description; leave it only if the reviewer "
                       "writes there by hand.")
    for p, words in _writer_notes_left(spec, paragraphs):
        out.append(f"Paragraph '{p.id}': {words!r} is an instruction for the writer and would "
                   "stay in the report. Put it in `erase` and follow it in the specification.")
    return out


def _untouched(spec: TemplateSpec):
    used = set(spec.remove) | {pt.id for pt in spec.fills}
    for rb in spec.repeats:
        used |= set(rb.region) | set(rb.heading)
    return lambda pid: pid not in used


# "(only if any - otherwise delete this section)", "[remove if not applicable]"
_WRITER_NOTE = re.compile(
    r"[(\[][^()\[\]]*\b(?:delete|remove|omit|leave out|only if|if any|if applicable)\b"
    r"[^()\[\]]*[)\]]", re.I)


def _writer_notes_left(spec: TemplateSpec, paragraphs: list[ParagraphInfo]
                       ) -> list[tuple[ParagraphInfo, str]]:
    """Bracketed instructions that the report would still show."""
    gone = set(spec.remove) | {pid for rb in spec.repeats for pid in rb.region}
    handled: dict[str, list[str]] = {}
    for note in spec.erase:
        handled.setdefault(note.id, []).append(note.text)
    for pt in spec.fills:
        handled.setdefault(pt.id, []).extend(s.match for s in pt.slots if s.match)
    return [(p, m.group(0)) for p in paragraphs if p.id not in gone
            for m in _WRITER_NOTE.finditer(p.text)
            if not any(m.group(0) in h or h in m.group(0) for h in handled.get(p.id, []))]


def _find(text: str, needle: str, occurrence: int) -> int:
    pos = -1
    for _ in range(occurrence + 1):
        pos = text.find(needle, pos + 1)
        if pos < 0:
            return -1
    return pos


# --------------------------------------------------------------- review heuristics

_PLACEHOLDER_HINTS = re.compile(r"X{3,}|\[[^\]]+\]|_{3,}|<[^>]+>|\{\{|«")


def unbound_placeholder_warnings(spec: TemplateSpec, paragraphs: list[ParagraphInfo]) -> list[str]:
    """Paragraphs left untouched that still look like placeholders (for the review)."""
    touched: set[str] = set(spec.remove)
    touched.update(pt.id for pt in spec.fills)
    for rb in spec.repeats:
        touched.update(rb.region)
    out = []
    for p in paragraphs:
        m = _PLACEHOLDER_HINTS.search(p.text)
        if p.id not in touched and m:
            snippet = p.text.strip()
            if len(snippet) > 80:
                snippet = snippet[:77] + "..."
            where = "" if m.group(0) == snippet else f" in \"{snippet}\""
            out.append(f"\"{m.group(0)}\"{where} is not filled: it stays as written, for the "
                       "reviewer to complete in Word.")
    for p, value, *_ in _repeated_examples(spec, paragraphs):
        out.append(f"\"{value}\" is replaced in other places but stays as written in "
                   f"\"{p.text.strip()[:80]}\".")
    for p, words in _writer_notes_left(spec, paragraphs):
        out.append(f"\"{words}\" looks like an instruction but stays in the report, in "
                   f"\"{p.text.strip()[:80]}\".")
    return out
