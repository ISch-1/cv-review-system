"""HTTP endpoints. Permissions are checked here; business rules live in app.services."""

from __future__ import annotations

import io
import re
import time
import zipfile
from collections import defaultdict, deque
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import services as svc
from ..ai.cv_file import media_type
from ..context import AppContext
from ..docx_engine import TemplateSpec, read_paragraphs, render
from ..models import CvFile, ReportStatus, TemplateStatus, TemplateTrial, TemplateVersion, User
from ..security import COOKIE_NAME, issue_token, verify_password
from .deps import SESSION, current_user, get_ctx, manager
from .queue import queue_items, snapshot
from .schemas import (
    CandidateDetail,
    CandidateHit,
    DismissDuplicatesIn,
    LoginIn,
    MergeIn,
    PoliciesIn,
    PositionDetail,
    PositionIn,
    PositionSummary,
    PositionUpdate,
    QueueOut,
    TemplateDetail,
    TemplateOut,
    TrialIn,
    TrialOut,
    UploadResultOut,
    UserOut,
)
from .views import (
    candidate_detail,
    position_detail,
    position_summary,
    sample_data,
    template_detail,
    template_out,
)

router = APIRouter(prefix="/api")

MAX_FILES_PER_UPLOAD = 30
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, role=u.role.value)


async def _read(upload: UploadFile) -> bytes:
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"{upload.filename}: the file is larger than 10 MB.")
    return data


def _download(data: bytes, filename: str, media_type: str) -> Response:
    ascii_name = re.sub(r"[^A-Za-z0-9 ._-]", "", filename) or "download"
    return Response(data, media_type=media_type, headers={
        "Content-Disposition":
            f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
    })


def _report_filename(name: str, job_title: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', " ", f"Candidate Report - {name} - {job_title}")
    return re.sub(r"\s+", " ", clean).strip()[:150] + ".docx"


# -------------------------------------------------------------------------- health

@router.get("/health")
def health(ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        s.execute(select(1))
    return {"status": "ok"}


@router.get("/queue", response_model=QueueOut)
def get_queue(user: User = Depends(current_user), s: Session = SESSION):
    """What the AI service is working on now and what waits, with estimated times."""
    snap = snapshot(s)
    return QueueOut(total=len(snap.jobs), seconds_per_item=snap.seconds_per_item,
                    items=queue_items(s, user, snap))


# ---------------------------------------------------------------------------- auth

_failures: dict[str, deque[float]] = defaultdict(deque)


@router.post("/auth/login", response_model=UserOut)
def login(body: LoginIn, response: Response, ctx: AppContext = Depends(get_ctx),
          s: Session = SESSION):
    email = body.email.strip().lower()
    if len(_failures) > 10_000:  # many made-up e-mails must not fill the memory
        _failures.clear()
    recent = _failures[email]
    while recent and time.monotonic() - recent[0] > 900:
        recent.popleft()
    if len(recent) >= 10:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    user = s.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None) \
            or not user.active:
        recent.append(time.monotonic())
        raise HTTPException(401, "Wrong email or password.")
    _failures.pop(email, None)
    settings = ctx.settings
    response.set_cookie(
        COOKIE_NAME,
        issue_token(user.id, settings.session_secret.get_secret_value(), settings.session_hours),
        max_age=settings.session_hours * 3600, httponly=True, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )
    svc.audit(s, user, "user.login", "user", user.id)
    return _user_out(user)


@router.post("/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return _user_out(user)


# ----------------------------------------------------------------------- positions

@router.get("/positions", response_model=list[PositionSummary])
def list_positions(user: User = Depends(current_user), s: Session = SESSION):
    return [position_summary(p) for p in svc.all_positions(s)]


@router.post("/positions", response_model=PositionDetail, status_code=201)
def create_position(body: PositionIn, user: User = Depends(current_user),
                    s: Session = SESSION):
    position = svc.create_position(s, user, body.job_title, body.hiring_company)
    s.flush()
    s.refresh(position)
    return position_detail(s, position, user.name)


@router.get("/positions/{position_id}", response_model=PositionDetail)
def get_position(position_id: int, user: User = Depends(current_user),
                 s: Session = SESSION):
    return position_detail(s, svc.get_position(s, position_id), user.name)


@router.patch("/positions/{position_id}", response_model=PositionDetail)
def update_position(position_id: int, body: PositionUpdate, user: User = Depends(current_user),
                    s: Session = SESSION):
    svc.update_position(s, user, position_id, body.job_title, body.hiring_company,
                        body.regenerate)
    s.flush()
    return position_detail(s, svc.get_position(s, position_id), user.name)


@router.delete("/positions/{position_id}", status_code=204)
def delete_position(position_id: int, user: User = Depends(manager),
                    ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        keys = svc.delete_position(ctx, s, user, position_id)
    for key in keys:  # after the commit: the records are gone, now the files
        ctx.store.delete(key)


@router.post("/positions/{position_id}/candidates", response_model=list[UploadResultOut])
async def upload_cvs(position_id: int, files: list[UploadFile] = File(...),
                     user: User = Depends(current_user), ctx: AppContext = Depends(get_ctx),
                     s: Session = SESSION):
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(400, f"Upload at most {MAX_FILES_PER_UPLOAD} CVs at a time.")
    payload = []
    for f in files:
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        payload.append((f.filename or "cv.pdf",
                        data if len(data) <= MAX_UPLOAD_BYTES else b"too-large"))
    results = svc.add_candidates(ctx, s, user, position_id, payload)
    return [UploadResultOut(**r.__dict__) for r in results]


@router.post("/positions/{position_id}/duplicates/dismiss", status_code=204)
def dismiss_duplicates(position_id: int, body: DismissDuplicatesIn,
                       user: User = Depends(current_user), s: Session = SESSION):
    svc.dismiss_duplicates(s, user, position_id, body.candidate_ids)


@router.post("/candidates/{candidate_id}/merge", response_model=CandidateDetail)
def merge_candidates(candidate_id: int, body: MergeIn, user: User = Depends(current_user),
                     s: Session = SESSION):
    merged = svc.merge_candidates(s, user, candidate_id, body.other_id)
    return candidate_detail(s, merged, user.name)


@router.post("/positions/{position_id}/regenerate")
def regenerate_position(position_id: int, user: User = Depends(current_user),
                        s: Session = SESSION):
    return {"queued": svc.regenerate_position(s, user, position_id)}


@router.get("/positions/{position_id}/reports.zip")
def download_all(position_id: int, user: User = Depends(current_user),
                 ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    position = svc.get_position(s, position_id)
    buf = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for c in position.candidates:
            r = c.latest_report
            if not (r and r.status == ReportStatus.ready and r.blob_key):
                continue
            name = _report_filename(c.name, position.job_title)
            while name in used:
                name = name.replace(".docx", f" ({c.id}).docx")
            used.add(name)
            zf.writestr(name, ctx.store.get(r.blob_key))
    if not used:
        raise HTTPException(409, "No report of this position is ready yet.")
    svc.audit(s, user, "reports.downloaded_all", "position", position.id)
    return _download(buf.getvalue(), f"Reports - {position.job_title} - "
                     f"{position.hiring_company}.zip", "application/zip")


# ---------------------------------------------------------------------- candidates

@router.get("/search/candidates", response_model=list[CandidateHit])
def search_candidates(q: str = "", user: User = Depends(current_user),
                      s: Session = SESSION):
    return [CandidateHit(id=c.id, name=c.name, position_id=c.position_id,
                         position_title=c.position.job_title,
                         hiring_company=c.position.hiring_company,
                         status=c.latest_report.status.value if c.latest_report else None)
            for c in svc.search_candidates(s, q[:100])]


@router.get("/candidates/{candidate_id}", response_model=CandidateDetail)
def get_candidate(candidate_id: int, user: User = Depends(current_user),
                  s: Session = SESSION):
    return candidate_detail(s, svc.get_candidate(s, candidate_id), user.name)


@router.get("/cv-files/{cv_id}")
def view_cv(cv_id: int, user: User = Depends(current_user), ctx: AppContext = Depends(get_ctx),
            s: Session = SESSION):
    """The uploaded CV: a PDF is shown inline by the browser, a Word file is fetched by the
    page and drawn there."""
    cv = s.get(CvFile, cv_id)
    if cv is None:
        raise HTTPException(404, "CV not found.")
    svc.audit(s, user, "cv.viewed", "candidate", cv.candidate_id)
    name = re.sub(r"[^A-Za-z0-9 ._-]", "", cv.filename) or "cv.pdf"
    return Response(ctx.store.get(cv.blob_key), media_type=media_type(cv.blob_key), headers={
        "Content-Disposition": f'inline; filename="{name}"',
        "Cache-Control": "no-store",
        "X-Frame-Options": "SAMEORIGIN",
        "Content-Security-Policy": "frame-ancestors 'self'",
    })


@router.post("/candidates/{candidate_id}/cv")
async def upload_new_cv(candidate_id: int, file: UploadFile = File(...),
                        user: User = Depends(current_user), ctx: AppContext = Depends(get_ctx),
                        s: Session = SESSION):
    data = await _read(file)
    report = svc.upload_new_cv(ctx, s, user, candidate_id, file.filename or "cv.pdf", data)
    return {"report_id": report.id}


@router.post("/candidates/{candidate_id}/regenerate")
def regenerate(candidate_id: int, user: User = Depends(current_user),
               s: Session = SESSION):
    return {"report_id": svc.regenerate(s, user, candidate_id).id}


@router.delete("/candidates/{candidate_id}", status_code=204)
def delete_candidate(candidate_id: int, user: User = Depends(current_user),
                     ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        keys = svc.delete_candidate(s, user, candidate_id)
    for key in keys:
        ctx.store.delete(key)


@router.post("/reports/{report_id}/cancel", status_code=204)
def cancel_report(report_id: int, user: User = Depends(current_user),
                  ctx: AppContext = Depends(get_ctx)):
    with ctx.db.session() as s:
        keys = svc.cancel_report(s, user, report_id)
    for key in keys:
        ctx.store.delete(key)


@router.get("/reports/{report_id}/download")
def download_report(report_id: int, user: User = Depends(current_user),
                    ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    report = svc.get_report(s, report_id)
    svc.audit(s, user, "report.downloaded", "report", report.id)
    candidate = report.candidate
    return _download(ctx.store.get(report.blob_key),
                     _report_filename(candidate.name, candidate.position.job_title), DOCX_TYPE)


# ----------------------------------------------------------------------- templates

@router.get("/templates/active", response_model=TemplateOut | None)
def active_template(_: User = Depends(current_user), s: Session = SESSION):
    tv = s.scalar(select(TemplateVersion).where(TemplateVersion.is_active))
    return template_out(tv) if tv else None


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(_: User = Depends(manager), s: Session = SESSION):
    rows = s.scalars(select(TemplateVersion)
                     .where(TemplateVersion.status != TemplateStatus.cancelled)
                     .order_by(TemplateVersion.uploaded_at.desc())).all()
    return [template_out(tv) for tv in rows]


@router.post("/templates", response_model=TemplateOut, status_code=201)
async def upload_template(file: UploadFile = File(...), user: User = Depends(manager),
                          ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    data = await _read(file)
    return template_out(svc.upload_template(ctx, s, user, file.filename or "template.docx", data))


def _active(s: Session) -> TemplateVersion | None:
    return s.scalar(select(TemplateVersion).where(TemplateVersion.is_active))


def _template_or_404(s: Session, template_id: int) -> TemplateVersion:
    tv = s.get(TemplateVersion, template_id)
    if tv is None:
        raise HTTPException(404, "Template not found.")
    return tv


@router.get("/templates/{template_id}", response_model=TemplateDetail)
def get_template(template_id: int, _: User = Depends(manager),
                 ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    tv = _template_or_404(s, template_id)
    return template_detail(tv, read_paragraphs(ctx.store.get(tv.blob_key)), _active(s))


@router.get("/templates/{template_id}/file")
def download_template(template_id: int, _: User = Depends(manager),
                      ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    tv = _template_or_404(s, template_id)
    return _download(ctx.store.get(tv.blob_key), tv.filename, DOCX_TYPE)


@router.get("/templates/{template_id}/preview")
def preview_template(template_id: int, _: User = Depends(manager),
                     ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    """The template filled with field names: shows where every value would go."""
    tv = _template_or_404(s, template_id)
    if not tv.spec:
        raise HTTPException(409, "This template has no interpretation yet.")
    spec = TemplateSpec.model_validate(tv.spec)
    data = render(ctx.store.get(tv.blob_key), spec, sample_data(spec))
    return _download(data, f"Preview - {tv.filename}", DOCX_TYPE)


def _trial_out(s: Session, t: TemplateTrial) -> TrialOut:
    candidate = t.cv_file.candidate
    return TrialOut(id=t.id, status=t.status.value, candidate_id=candidate.id,
                    candidate_name=candidate.name, position_title=candidate.position.job_title,
                    message=t.message, warnings=t.warnings or [], created_at=t.created_at,
                    finished_at=t.finished_at,
                    eta_seconds=snapshot(s).eta_seconds("template_trial", t.id))


@router.get("/templates/{template_id}/trial-candidates")
def trial_candidates(template_id: int, _: User = Depends(manager),
                     s: Session = SESSION):
    """Candidates whose CV can be used to try a template: their CV already gave a report."""
    _template_or_404(s, template_id)
    return [{"id": c.id, "name": c.name, "position_title": c.position.job_title,
             "hiring_company": c.position.hiring_company} for c in svc.trial_candidates(s)]


@router.get("/templates/{template_id}/trial", response_model=TrialOut | None)
def get_trial(template_id: int, _: User = Depends(manager), s: Session = SESSION):
    trial = svc.latest_trial(s, _template_or_404(s, template_id).id)
    return _trial_out(s, trial) if trial else None


@router.post("/templates/{template_id}/trial", response_model=TrialOut, status_code=201)
def request_trial(template_id: int, body: TrialIn, user: User = Depends(manager),
                  ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    trial, old_keys = svc.request_trial(s, user, template_id, body.candidate_id)
    s.commit()
    for key in old_keys:  # the replaced trial's file, now that the record is gone
        ctx.store.delete(key)
    return _trial_out(s, trial)


@router.get("/template-trials/{trial_id}/download")
def download_trial(trial_id: int, _: User = Depends(manager), ctx: AppContext = Depends(get_ctx),
                   s: Session = SESSION):
    trial = s.get(TemplateTrial, trial_id)
    if trial is None or trial.status != ReportStatus.ready or not trial.blob_key:
        raise HTTPException(404, "This trial report is not ready.")
    return _download(ctx.store.get(trial.blob_key),
                     f"Trial - {trial.cv_file.candidate.name}.docx", DOCX_TYPE)


@router.put("/templates/{template_id}/policies", response_model=TemplateDetail)
def set_policies(template_id: int, body: PoliciesIn, user: User = Depends(manager),
                 ctx: AppContext = Depends(get_ctx), s: Session = SESSION):
    tv = svc.update_missing_policies(s, user, template_id, body.policies)
    return template_detail(tv, read_paragraphs(ctx.store.get(tv.blob_key)), _active(s))


@router.post("/templates/{template_id}/confirm", response_model=TemplateOut)
def confirm(template_id: int, activate: bool = False,
            user: User = Depends(manager), s: Session = SESSION):
    return template_out(svc.confirm_template(s, user, template_id, activate))


@router.post("/templates/{template_id}/cancel", status_code=204)
def cancel(template_id: int, user: User = Depends(manager), ctx: AppContext = Depends(get_ctx),
           s: Session = SESSION):
    svc.cancel_template(ctx, s, user, template_id)


@router.post("/templates/{template_id}/activate", response_model=TemplateOut)
def activate(template_id: int, user: User = Depends(manager), s: Session = SESSION):
    return template_out(svc.activate_template(s, user, template_id))
