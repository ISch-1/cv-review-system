"""Business operations. The API layer only checks permissions and translates errors."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import jobs
from .ai.cv_file import EXTENSION, UnreadableCv, check_cv
from .context import AppContext
from .docx_engine import InvalidDocx, TemplateSpec, read_paragraphs
from .identity import fold
from .models import (
    AuditEvent,
    Candidate,
    CvFile,
    DuplicateDismissal,
    Job,
    JobStatus,
    Position,
    Report,
    ReportStatus,
    Role,
    TemplateStatus,
    TemplateTrial,
    TemplateVersion,
    User,
)
from .security import hash_password
from .storage import new_key

MAX_TEMPLATE_BYTES = 10 * 1024 * 1024


class ServiceError(Exception):
    """A request that cannot be done; the message is shown to the user."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(UTC)


def audit(s: Session, user: User | None, action: str, entity: str, entity_id: int | None):
    s.add(AuditEvent(user_id=user.id if user else None, action=action, entity=entity,
                     entity_id=entity_id))


# ------------------------------------------------------------------------ positions

def all_positions(s: Session):
    """Every reviewer sees and works on every position."""
    return s.scalars(select(Position).order_by(Position.created_at.desc())).all()


def search_candidates(s: Session, query: str, limit: int = 8) -> list[Candidate]:
    """Candidates whose name has every word of the query, in any position.
    Accents and case are ignored ("lucia" finds "Lucía"); newest first."""
    words = fold(query).split()
    if not words or len(query.strip()) < 2:
        return []
    hits = []
    for c in s.scalars(select(Candidate).order_by(Candidate.created_at.desc())):
        name = fold(c.name)
        if all(w in name for w in words):
            hits.append(c)
            if len(hits) == limit:
                break
    return hits


def get_position(s: Session, position_id: int) -> Position:
    position = s.get(Position, position_id)
    if position is None:
        raise ServiceError("Position not found.", 404)
    return position


def _clean(text: str) -> str:
    return " ".join(text.split())


def _known_company(s: Session, name: str) -> str:
    """The spelling already used for this company, so one client is never written two ways
    ("Norvane traders" and "Norvane Trading")."""
    wanted = name.casefold()
    for existing in s.scalars(select(Position.hiring_company).distinct()):
        if _clean(existing).casefold() == wanted:
            return existing
    return name


def _position_fields(s: Session, job_title: str, hiring_company: str) -> tuple[str, str]:
    job_title, hiring_company = _clean(job_title), _clean(hiring_company)
    if not job_title or not hiring_company:
        raise ServiceError("Job title and hiring company are both required.")
    return job_title, _known_company(s, hiring_company)


def create_position(s: Session, user: User, job_title: str, hiring_company: str) -> Position:
    job_title, hiring_company = _position_fields(s, job_title, hiring_company)
    position = Position(job_title=job_title, hiring_company=hiring_company, created_by_id=user.id)
    s.add(position)
    s.flush()
    audit(s, user, "position.created", "position", position.id)
    return position


def update_position(s: Session, user: User, position_id: int, job_title: str,
                    hiring_company: str, regenerate: bool) -> int:
    """Correct the job title or the hiring company. Reports already made print the old
    details, so with `regenerate` every ready report is prepared again. Returns how many."""
    position = get_position(s, position_id)
    job_title, hiring_company = _position_fields(s, job_title, hiring_company)
    if (job_title, hiring_company) == (position.job_title, position.hiring_company):
        return 0
    position.job_title, position.hiring_company = job_title, hiring_company
    audit(s, user, "position.updated", "position", position.id)
    if not regenerate:
        return 0
    template = _active_template(s)
    queued = 0
    for c in position.candidates:
        latest = c.latest_report
        if latest and latest.status == ReportStatus.ready:
            _queue_report(s, user, c, c.latest_cv, template)
            queued += 1
    return queued


def delete_position(ctx: AppContext, s: Session, user: User, position_id: int) -> list[str]:
    position = get_position(s, position_id)
    keys = [k for c in position.candidates for k in _candidate_blob_keys(c)]
    s.delete(position)
    audit(s, user, "position.deleted", "position", position_id)
    return keys


# ----------------------------------------------------------------------- candidates

@dataclass
class UploadResult:
    filename: str
    candidate_id: int | None = None
    error: str | None = None
    duplicate_of: str | None = None


def _active_template(s: Session) -> TemplateVersion:
    tv = s.scalars(select(TemplateVersion).where(TemplateVersion.is_active)).first()
    if tv is None:
        raise ServiceError("No template is in use yet. A manager has to activate one.", 409)
    return tv


def _store_cv(ctx: AppContext, s: Session, user: User, candidate: Candidate, filename: str,
              data: bytes, kind: str) -> CvFile:
    key = new_key("cvs", EXTENSION[kind])  # the extension tells later readers the format
    ctx.store.put(key, data)
    version = (max((c.version for c in candidate.cv_files), default=0)) + 1
    cv = CvFile(candidate=candidate, version=version, filename=filename[:300], blob_key=key,
                size=len(data), sha256=hashlib.sha256(data).hexdigest(), uploaded_by_id=user.id)
    s.add(cv)
    return cv


def _queue_report(s: Session, user: User, candidate: Candidate, cv: CvFile,
                  template: TemplateVersion) -> Report:
    report = Report(candidate=candidate, cv_file=cv, template_version=template,
                    status=ReportStatus.queued, requested_by_id=user.id)
    s.add(report)
    s.flush()
    jobs.enqueue(s, "generate_report", report.id)
    return report


def _name_from_filename(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return " ".join(w.capitalize() for w in stem.split()) or "Candidate"


def add_candidates(ctx: AppContext, s: Session, user: User, position_id: int,
                   files: list[tuple[str, bytes]]) -> list[UploadResult]:
    """One candidate per valid CV; invalid files are reported and do not stop the others."""
    position = get_position(s, position_id)
    template = _active_template(s)
    # The very same file uploaded again is not a new candidate (and is not read again).
    seen = {cv.sha256: c.name for c in position.candidates for cv in c.cv_files}
    results = []
    for filename, data in files:
        try:
            kind = check_cv(data)
        except UnreadableCv as exc:
            results.append(UploadResult(filename, error=str(exc)))
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen:
            results.append(UploadResult(filename, duplicate_of=seen[digest]))
            continue
        candidate = Candidate(position=position, name=_name_from_filename(filename),
                              created_by_id=user.id)
        s.add(candidate)
        cv = _store_cv(ctx, s, user, candidate, filename, data, kind)
        seen[digest] = candidate.name
        _queue_report(s, user, candidate, cv, template)
        audit(s, user, "candidate.created", "candidate", candidate.id)
        results.append(UploadResult(filename, candidate_id=candidate.id))
    return results


def get_candidate(s: Session, candidate_id: int) -> Candidate:
    candidate = s.get(Candidate, candidate_id)
    if candidate is None:
        raise ServiceError("Candidate not found.", 404)
    return candidate


def upload_new_cv(ctx: AppContext, s: Session, user: User, candidate_id: int, filename: str,
                  data: bytes) -> Report:
    """A new CV for an existing candidate; the report is generated again from it."""
    candidate = get_candidate(s, candidate_id)
    template = _active_template(s)
    try:
        kind = check_cv(data)
    except UnreadableCv as exc:
        raise ServiceError(str(exc)) from exc
    cv = _store_cv(ctx, s, user, candidate, filename, data, kind)
    audit(s, user, "cv.uploaded", "candidate", candidate.id)
    return _queue_report(s, user, candidate, cv, template)


def regenerate(s: Session, user: User, candidate_id: int) -> Report:
    """Generate again from the latest CV with the template in use."""
    candidate = get_candidate(s, candidate_id)
    latest = candidate.latest_report
    if latest and latest.status in (ReportStatus.queued, ReportStatus.processing):
        raise ServiceError("This report is already being prepared.", 409)
    report = _queue_report(s, user, candidate, candidate.latest_cv, _active_template(s))
    audit(s, user, "report.regenerated", "candidate", candidate.id)
    return report


def regenerate_position(s: Session, user: User, position_id: int) -> int:
    """Bring every report of a position to the template in use."""
    position = get_position(s, position_id)
    template = _active_template(s)
    count = 0
    for c in position.candidates:
        latest = c.latest_report
        if latest and latest.status in (ReportStatus.queued, ReportStatus.processing):
            continue
        if latest and latest.template_version_id == template.id and \
                latest.cv_file_id == c.latest_cv.id and latest.status == ReportStatus.ready:
            continue
        _queue_report(s, user, c, c.latest_cv, template)
        count += 1
    audit(s, user, "position.regenerated", "position", position.id)
    return count


def _candidate_blob_keys(candidate: Candidate) -> list[str]:
    return [cv.blob_key for cv in candidate.cv_files] + \
           [r.blob_key for r in candidate.reports if r.blob_key] + \
           [t.blob_key for cv in candidate.cv_files for t in cv.trials if t.blob_key]


# --------------------------------------------------------------- template trials

def trial_candidates(s: Session, limit: int = 40) -> list[Candidate]:
    """Candidates whose CV gave a report: real CVs that are known to be readable."""
    q = (select(Candidate).join(Report, Report.candidate_id == Candidate.id)
         .where(Report.status == ReportStatus.ready)
         .order_by(Candidate.created_at.desc()).distinct())
    return list(s.scalars(q.limit(limit)))


def latest_trial(s: Session, template_id: int) -> TemplateTrial | None:
    return s.scalars(select(TemplateTrial)
                     .where(TemplateTrial.template_version_id == template_id)
                     .order_by(TemplateTrial.id.desc()).limit(1)).first()


def request_trial(s: Session, user: User, template_id: int,
                  candidate_id: int) -> tuple[TemplateTrial, list[str]]:
    """Queue a trial report of this template from the candidate's latest CV. Earlier trials of
    the template are replaced; returns the files to delete once committed."""
    tv = s.get(TemplateVersion, template_id)
    if tv is None:
        raise ServiceError("Template not found.", 404)
    if not tv.spec or tv.status not in (TemplateStatus.review, TemplateStatus.confirmed):
        raise ServiceError("This template has not been read yet, or was cancelled.", 409)
    candidate = get_candidate(s, candidate_id)
    if candidate.latest_cv is None:
        raise ServiceError("This candidate has no CV.", 409)
    earlier = list(s.scalars(select(TemplateTrial)
                             .where(TemplateTrial.template_version_id == tv.id)))
    if any(t.status in (ReportStatus.queued, ReportStatus.processing) for t in earlier):
        raise ServiceError("A trial of this template is already being prepared.", 409)
    keys = [t.blob_key for t in earlier if t.blob_key]
    for t in earlier:
        s.delete(t)
    trial = TemplateTrial(template_version=tv, cv_file=candidate.latest_cv,
                          status=ReportStatus.queued, requested_by_id=user.id)
    s.add(trial)
    s.flush()
    jobs.enqueue(s, "template_trial", trial.id)
    audit(s, user, "template.trial_requested", "template", tv.id)
    return trial, keys


def delete_candidate(s: Session, user: User, candidate_id: int) -> list[str]:
    """Only managers delete candidate data, even a document uploaded by mistake."""
    candidate = get_candidate(s, candidate_id)
    if user.role != Role.manager:
        raise ServiceError("Only a manager can delete a candidate.", 403)
    keys = _candidate_blob_keys(candidate)
    s.delete(candidate)
    audit(s, user, "candidate.deleted", "candidate", candidate_id)
    return keys


def merge_candidates(s: Session, user: User, keep_id: int, other_id: int) -> Candidate:
    """Two candidates are one person: the other's CVs and reports become the kept one's
    history (CV versions in upload order), so nothing is read again and nothing is lost."""
    keep = get_candidate(s, keep_id)
    other = get_candidate(s, other_id)
    if keep.id == other.id or keep.position_id != other.position_id:
        raise ServiceError("Only two different candidates of the same position can be merged.")
    if any(r.status in (ReportStatus.queued, ReportStatus.processing)
           for r in keep.reports + other.reports):
        raise ServiceError("Wait until both reports are prepared, then merge them.", 409)
    files = sorted(keep.cv_files + other.cv_files,
                   key=lambda f: (f.uploaded_at.replace(tzinfo=None), f.id))
    for f in list(other.cv_files):
        f.candidate = keep
    for r in list(other.reports):
        r.candidate = keep
    for n, f in enumerate(files, start=1):
        f.version = n
    s.flush()
    s.delete(other)
    audit(s, user, "candidates.merged", "candidate", keep.id)
    s.flush()
    s.refresh(keep)
    return keep


def dismiss_duplicates(s: Session, user: User, position_id: int,
                       candidate_ids: list[int]) -> None:
    """The user says these candidates are different people: stop suggesting they are one."""
    get_position(s, position_id)
    ids = sorted(set(candidate_ids))
    found = s.scalars(select(Candidate.id).where(Candidate.id.in_(ids),
                                                 Candidate.position_id == position_id)).all()
    if len(found) != len(ids) or len(ids) < 2:
        raise ServiceError("Choose at least two candidates of this position.")
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            s.add(DuplicateDismissal(position_id=position_id, candidate_a=a, candidate_b=b,
                                     dismissed_by_id=user.id))
    audit(s, user, "duplicates.dismissed", "position", position_id)


def cancel_report(s: Session, user: User, report_id: int) -> list[str]:
    """Take a report that is still waiting out of the queue. If it was the candidate's only
    report (a CV uploaded by mistake), the candidate goes too, so only a manager can do that.
    Returns files to delete."""
    report = s.get(Report, report_id)
    if report is None:
        raise ServiceError("Report not found.", 404)
    candidate = get_candidate(s, report.candidate_id)
    if report.status != ReportStatus.queued:
        raise ServiceError("Only a report that is still waiting can be taken out of the queue.",
                           409)
    only_report = all(r.id == report.id for r in candidate.reports)
    if only_report and user.role != Role.manager:
        raise ServiceError("Only a manager can take a candidate's first report out of the queue, "
                           "because the candidate and the CV are deleted with it.", 403)
    taken = s.execute(
        update(Job)
        .where(Job.kind == "generate_report", Job.target_id == report.id,
               Job.status == JobStatus.queued)
        .values(status=JobStatus.done, last_error="Cancelled", locked_at=None)
    ).rowcount
    if not taken:
        raise ServiceError("This report is already being prepared.", 409)
    if only_report:
        keys = _candidate_blob_keys(candidate)
        s.delete(candidate)
        audit(s, user, "candidate.withdrawn", "candidate", candidate.id)
        return keys
    s.delete(report)
    audit(s, user, "report.cancelled", "candidate", candidate.id)
    return []


def get_report(s: Session, report_id: int) -> Report:
    report = s.get(Report, report_id)
    if report is None:
        raise ServiceError("Report not found.", 404)
    if report.status != ReportStatus.ready or not report.blob_key:
        raise ServiceError("This report is not ready.", 409)
    return report


# ------------------------------------------------------------------------ templates

def upload_template(ctx: AppContext, s: Session, user: User, filename: str,
                    data: bytes) -> TemplateVersion:
    if not filename.lower().endswith(".docx"):
        raise ServiceError("Upload the template as a Word document (.docx).")
    if len(data) > MAX_TEMPLATE_BYTES:
        raise ServiceError("The template is larger than 10 MB.")
    try:
        paragraphs = read_paragraphs(data)
    except InvalidDocx as exc:
        raise ServiceError(str(exc)) from exc
    if not any(p.text.strip() for p in paragraphs):
        raise ServiceError("The template has no text.")
    key = new_key("templates", ".docx")
    ctx.store.put(key, data)
    tv = TemplateVersion(status=TemplateStatus.analyzing, filename=filename[:300], blob_key=key,
                         sha256=hashlib.sha256(data).hexdigest(), uploaded_by_id=user.id,
                         warnings=[])
    s.add(tv)
    s.flush()
    jobs.enqueue(s, "interpret_template", tv.id)
    audit(s, user, "template.uploaded", "template", tv.id)
    return tv


def _template(s: Session, template_id: int) -> TemplateVersion:
    tv = s.get(TemplateVersion, template_id)
    if tv is None:
        raise ServiceError("Template not found.", 404)
    return tv


def update_missing_policies(s: Session, user: User, template_id: int,
                            policies: dict[str, str]) -> TemplateVersion:
    """During review the manager decides, per field, what happens when a CV lacks it."""
    tv = _template(s, template_id)
    if tv.status != TemplateStatus.review:
        raise ServiceError("Only a template under review can be changed.", 409)
    spec = TemplateSpec.model_validate(tv.spec)

    def walk(fields, prefix=""):
        for f in fields:
            path = prefix + f.key
            if path in policies:
                if policies[path] not in ("remove_line", "keep_label"):
                    raise ServiceError(f"Unknown policy for {path}.")
                f.missing = policies[path]
            walk(f.fields, path + ".")

    walk(spec.fields)
    tv.spec = spec.model_dump(mode="json")
    audit(s, user, "template.policies_changed", "template", tv.id)
    return tv


def confirm_template(s: Session, user: User, template_id: int, activate: bool) -> TemplateVersion:
    tv = _template(s, template_id)
    if tv.status != TemplateStatus.review:
        raise ServiceError("Only a template under review can be confirmed.", 409)
    tv.status = TemplateStatus.confirmed
    tv.number = (s.scalar(select(func.max(TemplateVersion.number))) or 0) + 1
    tv.confirmed_by_id = user.id
    tv.confirmed_at = _now()
    audit(s, user, "template.confirmed", "template", tv.id)
    if activate:
        _activate(s, user, tv)
    return tv


def cancel_template(ctx: AppContext, s: Session, user: User, template_id: int) -> None:
    tv = _template(s, template_id)
    if tv.status not in (TemplateStatus.analyzing, TemplateStatus.review, TemplateStatus.failed):
        raise ServiceError("A confirmed template cannot be cancelled.", 409)
    tv.status = TemplateStatus.cancelled
    audit(s, user, "template.cancelled", "template", tv.id)


def activate_template(s: Session, user: User, template_id: int) -> TemplateVersion:
    tv = _template(s, template_id)
    if tv.status != TemplateStatus.confirmed:
        raise ServiceError("Only a confirmed template can be put in use.", 409)
    _activate(s, user, tv)
    return tv


def _activate(s: Session, user: User | None, tv: TemplateVersion) -> None:
    # Within one transaction; the partial unique index guarantees a single active version.
    s.execute(update(TemplateVersion).where(TemplateVersion.is_active).values(is_active=False))
    s.flush()
    tv.is_active = True
    tv.activated_at = _now()
    audit(s, user, "template.activated", "template", tv.id)


# ------------------------------------------------------------------------ bootstrap

def bootstrap(ctx: AppContext) -> None:
    """At start-up, create the configured users that do not exist yet.

    No template is shipped: the first step of a new installation is that a manager uploads
    the team's own, which goes through interpretation and review like any later version.
    """
    if not ctx.settings.bootstrap_users:
        return
    with ctx.db.session() as s:
        for u in json.loads(ctx.settings.bootstrap_users.get_secret_value()):
            email = u["email"].strip().lower()
            if not s.scalar(select(User).where(User.email == email)):
                s.add(User(email=email, name=u.get("name") or email, role=Role(u["role"]),
                           password_hash=hash_password(u["password"])))
