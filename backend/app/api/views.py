"""Turning database records into API responses."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..docx_engine import FieldSpec, ParagraphInfo, TemplateSpec
from ..docx_engine.spec import iter_paragraph_templates
from ..identity import DocumentInfo, duplicate_groups, identity_keys, reply_draft
from ..models import (
    AuditEvent,
    Candidate,
    DuplicateDismissal,
    Position,
    Report,
    ReportStatus,
    TemplateVersion,
)
from .queue import QueueSnapshot, _aware, snapshot
from .schemas import (
    CandidateDetail,
    CandidateOut,
    CvFileOut,
    DuplicateGroupOut,
    FieldReview,
    PositionDetail,
    PositionSummary,
    ReplyDraft,
    ReportOut,
    TemplateChanges,
    TemplateDetail,
    TemplateOut,
)

IN_PROGRESS = (ReportStatus.queued, ReportStatus.processing)


def download_times(s: Session, position: Position) -> dict[int, datetime]:
    """When each report of a position was last downloaded, on its own or in the ZIP."""
    reports = [r for c in position.candidates for r in c.reports if r.status == ReportStatus.ready]
    if not reports:
        return {}
    single = dict(s.execute(
        select(AuditEvent.entity_id, func.max(AuditEvent.at))
        .where(AuditEvent.action == "report.downloaded", AuditEvent.entity == "report",
               AuditEvent.entity_id.in_([r.id for r in reports]))
        .group_by(AuditEvent.entity_id)).all())
    zipped = _aware(s.scalar(
        select(func.max(AuditEvent.at))
        .where(AuditEvent.action == "reports.downloaded_all", AuditEvent.entity_id == position.id)))
    out: dict[int, datetime] = {}
    for r in reports:
        times = [t for t in (_aware(single.get(r.id)),) if t]
        if zipped and r.finished_at and zipped >= _aware(r.finished_at):
            times.append(zipped)
        if times:
            out[r.id] = max(times)
    return out


def report_out(s: Session, r: Report, snap: QueueSnapshot | None = None,
               downloaded: dict[int, datetime] | None = None,
               viewer: str | None = None) -> ReportOut:
    ahead = eta = None
    if r.status in IN_PROGRESS:
        snap = snap or snapshot(s)
        place = snap.position.get(("generate_report", r.id))
        ahead = place if place is not None else None
        eta = snap.eta_seconds("generate_report", r.id)
    reply, elsewhere = _reply(r, viewer)
    return ReportOut(
        reply=reply, other_position=elsewhere,
        id=r.id, status=r.status.value, message=r.message, warnings=r.warnings or [],
        template_version_id=r.template_version_id,
        template_version_number=r.template_version.number,
        template_is_active=r.template_version.is_active, cv_version=r.cv_file.version,
        created_at=r.created_at, finished_at=r.finished_at, queue_ahead=ahead,
        eta_seconds=eta, downloaded_at=(downloaded or {}).get(r.id),
    )


def _reply(r: Report, viewer: str | None) -> tuple[ReplyDraft | None, bool]:
    """For a document that is not a CV: a message to its author, and whether it is for
    another position. Reports from before documents were described fall back to the message."""
    if r.status != ReportStatus.needs_attention:
        return None, False
    stored = r.extracted or {}
    raw = stored.get("document")
    message = (r.message or "").lower()
    if "not a cv" not in message and "cover letter" not in message and not raw:
        return None, False  # an unreadable PDF: nobody to write to about it
    kind = (raw or {}).get("kind") or ("cover_letter" if "cover letter" in message else "other")
    info = DocumentInfo.from_answer(kind, raw) if raw else DocumentInfo(kind=kind)
    elsewhere = bool(stored.get("other_position"))
    position = r.candidate.position
    draft = reply_draft(info=info, candidate_name=r.candidate.name,
                        filename=r.cv_file.filename, job_title=position.job_title,
                        hiring_company=position.hiring_company,
                        reviewer=viewer or r.requested_by.name,
                        for_other_position=elsewhere)
    return ReplyDraft(**draft), elsewhere


def candidate_out(s: Session, c: Candidate, duplicated: set[int],
                  snap: QueueSnapshot, downloaded: dict[int, datetime],
                  viewer: str | None = None) -> CandidateOut:
    r = c.latest_report
    cv = c.latest_cv
    outdated = bool(r and r.status == ReportStatus.ready and
                    (not r.template_version.is_active or r.cv_file_id != cv.id))
    return CandidateOut(
        id=c.id, name=c.name, created_at=c.created_at,
        cv_filename=cv.filename if cv else None, cv_version=cv.version if cv else 0,
        cv_uploaded_at=cv.uploaded_at if cv else None,
        report=report_out(s, r, snap, downloaded, viewer) if r else None, outdated=outdated,
        possible_duplicate=c.id in duplicated, report_count=len(c.reports),
    )


def candidate_detail(s: Session, c: Candidate, viewer: str | None = None) -> CandidateDetail:
    snap = snapshot(s)
    downloaded = download_times(s, c.position)
    return CandidateDetail(
        id=c.id, name=c.name, position_id=c.position_id, position_title=c.position.job_title,
        hiring_company=c.position.hiring_company,
        cv_files=[CvFileOut(id=f.id, version=f.version, filename=f.filename,
                            uploaded_at=f.uploaded_at,
                            kind="docx" if f.blob_key.endswith(".docx") else "pdf")
                  for f in reversed(c.cv_files)],
        reports=[report_out(s, r, snap, downloaded, viewer) for r in reversed(c.reports)],
    )


def _summary_fields(p: Position) -> dict[str, Any]:
    latest = [c.latest_report for c in p.candidates if c.latest_report]
    versions = {r.template_version_id for r in latest if r.status == ReportStatus.ready}
    moments = [p.created_at] + [c.created_at for c in p.candidates] + \
        [t for c in p.candidates for r in c.reports for t in (r.created_at, r.finished_at) if t]
    return {
        "id": p.id, "job_title": p.job_title, "hiring_company": p.hiring_company,
        "created_at": p.created_at, "created_by": p.created_by.name,
        "candidates": len(p.candidates),
        "ready": sum(r.status == ReportStatus.ready for r in latest),
        "in_progress": sum(r.status in IN_PROGRESS for r in latest),
        "needs_attention": sum(r.status in (ReportStatus.needs_attention, ReportStatus.failed)
                            for r in latest),
        "outdated": sum(r.status == ReportStatus.ready and not r.template_version.is_active
                     for r in latest),
        "mixed_versions": len(versions) > 1,
        "updated_at": max(_aware(t) for t in moments),
    }


def position_summary(p: Position) -> PositionSummary:
    return PositionSummary(**_summary_fields(p))


def position_duplicates(s: Session, p: Position) -> list[DuplicateGroupOut]:
    """Candidates of the position who are probably one person, one group per person."""
    dismissed = {frozenset((d.candidate_a, d.candidate_b)) for d in s.scalars(
        select(DuplicateDismissal).where(DuplicateDismissal.position_id == p.id))}
    people = []
    for c in p.candidates:
        r = c.latest_report
        extracted = r.extracted if r and r.status in (ReportStatus.ready,
                                                      ReportStatus.needs_attention) else None
        # Until a CV is read, its name is only a guess from the file name.
        name = c.name if extracted else None
        people.append((c.id, identity_keys(name, extracted, [f.sha256 for f in c.cv_files])))
    return [DuplicateGroupOut(candidate_ids=g.candidate_ids, reasons=g.reasons)
            for g in duplicate_groups(people, dismissed)]


def position_detail(s: Session, p: Position, viewer: str | None = None) -> PositionDetail:
    """`viewer` is who is looking: a reply drafted for them is signed with their name."""
    duplicates = position_duplicates(s, p)
    duplicated = {cid for g in duplicates for cid in g.candidate_ids}
    snap = snapshot(s)
    downloaded = download_times(s, p)
    return PositionDetail(**_summary_fields(p), duplicates=duplicates,
                          candidate_list=[candidate_out(s, c, duplicated, snap, downloaded,
                                                        viewer) for c in p.candidates])


def template_out(tv: TemplateVersion) -> TemplateOut:
    return TemplateOut(
        id=tv.id, number=tv.number, status=tv.status.value, filename=tv.filename,
        is_active=tv.is_active, uploaded_at=tv.uploaded_at,
        uploaded_by=tv.uploaded_by.name if tv.uploaded_by else "Initial setup",
        confirmed_at=tv.confirmed_at, activated_at=tv.activated_at, error=tv.error,
    )


def _labels(fields: list[FieldSpec], prefix: str = "") -> dict[str, str]:
    """Readable name of every field, keyed by a comparable form of its label or key."""
    out: dict[str, str] = {}
    for f in fields:
        name = f"{prefix}{f.label}"
        # The date or the client is the same field however each template calls it.
        same = f.source if f.source != "cv" else re.sub(r"[^a-z0-9]", "", f.label.lower())
        out[same or f.key] = name
        out.update(_labels(f.fields, f"{name} › "))
    return out


def template_changes(spec: TemplateSpec, active: TemplateVersion | None) -> TemplateChanges | None:
    """What this template asks for compared with the one in use (for the review)."""
    if active is None or not active.spec:
        return None
    new = _labels(spec.fields)
    old = _labels(TemplateSpec.model_validate(active.spec).fields)
    return TemplateChanges(
        compared_with=active.number,
        added=[new[k] for k in new if k not in old],
        removed=[old[k] for k in old if k not in new],
    )


def template_detail(tv: TemplateVersion, paragraphs: list[ParagraphInfo],
                    active: TemplateVersion | None = None) -> TemplateDetail:
    """The interpretation in business terms, for the manager's review."""
    base = template_out(tv).model_dump()
    if not tv.spec:
        return TemplateDetail(**base, fields=[], removed_text=[], notes=[],
                              warnings=tv.warnings or [])
    spec = TemplateSpec.model_validate(tv.spec)
    text = {p.id: p.text.replace("\t", " ").strip() for p in paragraphs}

    places: dict[str, list[str]] = {}

    def note(path: str, pid: str):
        snippet = text.get(pid, "")
        where = "page header" if pid.startswith("header") else \
            "page footer" if pid.startswith("footer") else None
        if len(snippet) > 70:  # cut at a whole word, and say that it was cut
            snippet = snippet[:70].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
        label = snippet + (f" ({where})" if where else "")
        places.setdefault(path, [])
        if label not in places[path]:
            places[path].append(label)

    for pt in spec.fills:
        for slot in pt.slots:
            note(slot.field.split(".")[0], pt.id)

    def visit_repeat(rb, prefix: str):
        list_path = prefix + rb.field.split(".")[0]
        for v in rb.variants:
            for el in v.elements:
                if hasattr(el, "slots"):
                    for slot in el.slots:
                        field = slot.field.split(".")
                        sub = [seg for seg in field if not seg.isdigit()]
                        note(".".join([list_path, *sub]) if len(sub) else list_path, el.id)
                else:
                    visit_repeat(el, list_path + ".")
        for pid in rb.region[:1]:
            note(list_path, pid)

    for rb in spec.repeats:
        visit_repeat(rb, "")

    def review(f: FieldSpec, prefix: str) -> FieldReview:
        path = prefix + f.key
        return FieldReview(path=path, label=f.label, description=f.description, kind=f.kind,
                           source=f.source, missing=f.missing,
                           appears_in=places.get(path, []),
                           fields=[review(c, path + ".") for c in f.fields])

    removed = list(dict.fromkeys([text[pid] for pid in spec.remove if pid in text]
                                 + [note.text for note in spec.erase]))
    changes = template_changes(spec, active) if active is not None and active.id != tv.id \
        else None
    return TemplateDetail(**base, fields=[review(f, "") for f in spec.fields],
                          removed_text=removed, notes=spec.notes, warnings=tv.warnings or [],
                          changes=changes)


def sample_data(spec: TemplateSpec) -> dict[str, Any]:
    """Placeholder data that shows where every field lands (for the template preview).

    Each list gets two items; inside them, the first has two sub-items and the second
    one, so that every layout variant of a list (e.g. one position vs. several) appears.
    """

    def item(fields: list[FieldSpec], sub_items: int) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields:
            if f.kind == "list":
                out[f.key] = [item(f.fields, 1) for _ in range(sub_items)]
            else:
                out[f.key] = f"‹{f.label}›"
        return out

    # Fields that only say which items go in bold: the first item shows it, the second not.
    marks = {slot.bold_if for rb in spec.repeats for v in rb.variants
             for pt in iter_paragraph_templates(v.elements) for slot in pt.slots if slot.bold_if}

    data: dict[str, Any] = {}
    for f in spec.fields:
        if f.kind == "list":
            data[f.key] = [item(f.fields, 2),
                           {k: None if k in marks else v for k, v in item(f.fields, 1).items()}]
        else:
            data[f.key] = f"‹{f.label}›"
    return data
