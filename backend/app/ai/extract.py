"""CV extraction against the schema that the template in use defines."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..docx_engine import FieldSpec, TemplateSpec
from ..identity import DocumentInfo
from ..llm.client import LlmTruncated, StructuredLlm, image_part, text_part
from .pdf import CvDocument
from .prompts import EXTRACT_CV


# Some services count the maximum output requested, not the output used, against the tokens
# per minute, so the limit follows the size of the CV: an answer is about as long as the CV's
# text. A cut-off answer is retried once with the full limit.
def output_limit(cv_text: str, ceiling: int) -> int:
    return min(ceiling, 1_200 + len(cv_text) // 2)


class NotACv(Exception):
    """The document is not a CV (or cannot be read); the message is for the reviewer.
    `info` is what could be read about the document: who wrote it, what it applies for."""

    def __init__(self, message: str, info: DocumentInfo | None = None):
        super().__init__(message)
        self.info = info


@dataclass
class Extraction:
    data: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def _field_schema(f: FieldSpec) -> dict[str, Any]:
    description = f"{f.label}: {f.description}"
    if f.kind == "list":
        return {
            "type": "array",
            "description": description,
            "items": _object_schema(f.fields),
        }
    return {"type": ["string", "null"], "description": description}


def _object_schema(fields: list[FieldSpec]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {f.key: _field_schema(f) for f in fields},
        "required": [f.key for f in fields],
        "additionalProperties": False,
    }


def cv_fields(spec: TemplateSpec) -> list[FieldSpec]:
    return [f for f in spec.fields if f.source == "cv"]


def extraction_schema(spec: TemplateSpec) -> dict[str, Any]:
    """Strict JSON Schema built from the template: a new template field is a new property."""
    return {
        "type": "object",
        "properties": {
            "document_type": {"type": "string", "enum": ["cv", "cover_letter", "other"]},
            "problem": {"type": ["string", "null"],
                        "description": "Why the document is not a usable CV, else null"},
            "document": {
                "type": "object",
                "description": "Who the document is from and what it applies for, whatever "
                               "its type. Null when the document does not say.",
                "properties": {
                    "author_name": {"type": ["string", "null"]},
                    "author_email": {"type": ["string", "null"]},
                    "role_mentioned": {"type": ["string", "null"],
                                       "description": "The role it applies for, if named"},
                    "company_mentioned": {"type": ["string", "null"],
                                          "description": "The company it addresses, if named"},
                },
                "required": ["author_name", "author_email", "role_mentioned",
                             "company_mentioned"],
                "additionalProperties": False,
            },
            "data": _object_schema(cv_fields(spec)),
        },
        "required": ["document_type", "problem", "document", "data"],
        "additionalProperties": False,
    }


_TEXT_LABEL = {
    "pdf": "Text layer of the PDF:\n",
    "docx": "Text of the Word document, in reading order (no page images; \"·\" stands for a "
            "tab, table cells are separated by \"|\" and list items start with \"•\"):\n",
}


def extract_cv(
    cv: CvDocument, spec: TemplateSpec, llm: StructuredLlm, *, mode: str, max_output_tokens: int
) -> Extraction:
    content = []
    if mode in ("both", "image"):
        content.extend(image_part(png) for png in cv.page_images)
    if mode in ("both", "text") or not cv.page_images:
        content.append(text_part(_TEXT_LABEL.get(cv.source, _TEXT_LABEL["pdf"]) + cv.text))
    limit = output_limit(cv.text, max_output_tokens)
    try:
        result = llm.complete_json(name="cv_extraction", schema=extraction_schema(spec),
                                   instructions=EXTRACT_CV, content=content,
                                   max_output_tokens=limit)
    except LlmTruncated:
        if limit >= max_output_tokens:
            raise
        result = llm.complete_json(name="cv_extraction", schema=extraction_schema(spec),
                                   instructions=EXTRACT_CV, content=content,
                                   max_output_tokens=max_output_tokens)
    answer = result.data
    if answer.get("document_type") != "cv":
        kind = "cover_letter" if answer.get("document_type") == "cover_letter" else "other"
        info = DocumentInfo.from_answer(kind, answer.get("document"))
        if kind == "cover_letter":
            raise NotACv("This is a cover letter, not a CV. No report was made.", info)
        reason = (answer.get("problem") or "").strip()
        raise NotACv(" ".join(filter(None, ["This document is not a CV. No report was made.",
                                            reason])), info)
    data = normalise(answer.get("data") or {}, cv_fields(spec))
    return Extraction(
        data=data,
        warnings=grounding_warnings(data, cv_fields(spec), cv.text),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


# Whole words of the key, so that "candidate_name" is not taken for a date.
_PERIOD_KEY = re.compile(r"(^|_)(period|dates?|years?|when|duration)(_|$)", re.I)
_FREE_TEXT_KEY = re.compile(r"description|text|summary|details|achievements", re.I)


_STILL = re.compile(r"(\d)\s*(?:[-–—]|to|until)?\s*(?:present|now|current|today|ongoing)\s*$", re.I)
_OPEN_END = re.compile(r"(?:\d{4}|YYYY)[-–—](?=['\"”’)\s]|$)|end open|open end", re.I)
_SAME_ENDS = re.compile(r"(\d{4}(?:-\d{2})?)\s*[-–—]\s*\1")


def _tidy_period(value: str, description: str) -> str:
    """Something that began and ended in the same year is "2019", not "2019–2019". When the
    template leaves the end of an ongoing period open ("2019–"), so does the report."""
    if same := _SAME_ENDS.fullmatch(value):
        return same.group(1)
    return _STILL.sub(r"\1–", value) if _OPEN_END.search(description) else value


def _words(text: Any) -> set[str]:
    return set(re.findall(r"\w+", str(text).lower())) if text else set()


def normalise(data: dict[str, Any], fields: list[FieldSpec],
              parent: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministic clean-up of an extraction, applied after the model.

    * trims text; drops empty list items and exact duplicates;
    * drops a free-text value that only repeats the other values of its item (a
      description that just says the title and company);
    * an item with a single sub-item (one position at a company) gives that sub-item the
      item's period when the sub-item has none: with one position, they are the same;
    * the period of an item starts no later than its first sub-item (a company and the
      positions held there).
    """
    out: dict[str, Any] = {}
    for f in fields:
        value = data.get(f.key)
        if f.kind == "list":
            items, seen = [], set()
            for item in value or []:
                if not isinstance(item, dict):
                    continue
                clean = normalise(item, f.fields, out)
                key = repr(sorted(clean.items()))
                if any(v not in (None, [], "") for v in clean.values()) and key not in seen:
                    seen.add(key)
                    items.append(clean)
            out[f.key] = items
        else:
            text = value.strip() if isinstance(value, str) else None
            if text and _PERIOD_KEY.search(f.key):
                text = _tidy_period(text, f.description)
            out[f.key] = text or None

    # A description that only repeats this item's (or its parent's) other values.
    context = set().union(*(_words(v) for k, v in out.items() if not isinstance(v, list)
                            and not _FREE_TEXT_KEY.search(k)),
                          *(_words(v) for v in (parent or {}).values() if isinstance(v, str)))
    for f in fields:
        v = out.get(f.key)
        if f.kind == "text" and _FREE_TEXT_KEY.search(f.key) and v:
            if _words(v) - {"at", "of", "the", "and", "a", "in"} <= context:
                out[f.key] = None

    # A period without any digit (and not "present") is not a period: drop it.
    for k, v in list(out.items()):
        if _PERIOD_KEY.search(k) and isinstance(v, str) and not re.search(r"\d|present", v, re.I):
            out[k] = None

    if parent is None:
        return out  # a date of the candidate, such as a date of birth, is not an item's period

    # One sub-item (one position at a company): it shares the item's period.
    own_period = next((k for k in out if _PERIOD_KEY.search(k) and isinstance(out[k], str)), None)
    for f in fields:
        subs = out.get(f.key)
        if f.kind == "list" and isinstance(subs, list) and len(subs) == 1 and own_period:
            sub_period = next((g.key for g in f.fields if _PERIOD_KEY.search(g.key)), None)
            if sub_period and not subs[0].get(sub_period):
                subs[0][sub_period] = out[own_period]
        if f.kind == "list" and subs and own_period:
            sub_period = next((g.key for g in f.fields if _PERIOD_KEY.search(g.key)), None)
            out[own_period] = _from_the_first(out[own_period],
                                              [s.get(sub_period) for s in subs])
    return out


_RANGE = re.compile(r"(\d{4}(?:-\d{2})?)(–(?:\d{4}(?:-\d{2})?|[^\W\d]+)?)")


def _from_the_first(period: str, inner: list[str | None]) -> str:
    """The period, starting when the earliest of the inner ones does ("2017–" becomes "2012–")."""
    own = _RANGE.fullmatch(period)
    starts = [m.group(1) for p in inner if p and (m := _RANGE.fullmatch(p))]
    if not own or not starts:
        return period
    first = min(starts)
    size = min(len(first), len(own.group(1)))  # compare years when one has no month
    return first + own.group(2) if first[:size] < own.group(1)[:size] else period


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def grounding_warnings(data: dict[str, Any], fields: list[FieldSpec], cv_text: str) -> list[str]:
    """Flag contact details that do not appear in the CV's text (possible hallucinations).

    Only checked when the PDF has a text layer; the check is lenient about spacing because
    text layers often break lines inside an address or an email.
    """
    if not cv_text.strip():
        return []
    haystack = _squash(cv_text)
    digits = re.sub(r"\D", "", cv_text)
    warnings = []
    for f in fields:
        value = data.get(f.key)
        if f.kind != "text" or not value:
            continue
        if _EMAIL.fullmatch(value):
            # Text layers sometimes move the last part of an address (".com") elsewhere, so
            # it is enough to find everything up to the top-level domain.
            stem = _squash(value).rsplit(".", 1)[0]
            if stem not in haystack:
                warnings.append(f"{f.label}: '{value}' was not found in the CV text.")
        number = re.sub(r"\D", "", value)
        if re.fullmatch(r"[\d\s()+./-]{7,}", value) and number not in digits:
            warnings.append(f"{f.label}: '{value}' was not found in the CV text.")
    return warnings


def report_data(
    spec: TemplateSpec,
    extracted: dict[str, Any],
    *,
    position_title: str,
    hiring_company: str,
    prepared_by: str,
    today: date,
) -> dict[str, Any]:
    """Everything the renderer needs: CV data plus the values that come from elsewhere."""
    context = {
        "position_title": position_title,
        "hiring_company": hiring_company,
        "prepared_by": prepared_by,
    }
    data = dict(extracted)
    for f in spec.fields:
        if f.source == "report_date":
            data[f.key] = format_date(today, f.date_format)
        elif f.source != "cv":
            data[f.key] = context[f.source]
    return data


def format_date(day: date, pattern: str | None) -> str:
    """The report date in the template's own style ('2 November 2026' if it shows none)."""
    pattern = pattern or "%d %B %Y"
    try:
        text = day.strftime(pattern)
    except ValueError:
        pattern = "%d %B %Y"
        text = day.strftime(pattern)
    # '%d' gives '03'; written dates read better as '3 March 2026'
    written_month = "%d" in pattern and ("%B" in pattern or "%b" in pattern)
    return re.sub(r"\b0(\d)\b", r"\1", text) if written_month else text
