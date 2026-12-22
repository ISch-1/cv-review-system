"""Response and request bodies of the API."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, field_serializer


class _Out(BaseModel):
    @field_serializer("*", when_used="json", check_fields=False)
    def _utc(self, value):
        # SQLite returns naive datetimes; every stored time is UTC.
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class UserOut(_Out):
    id: int
    email: str
    name: str
    role: str


class LoginIn(BaseModel):
    email: str
    password: str


class PositionIn(BaseModel):
    job_title: str
    hiring_company: str


class PositionUpdate(PositionIn):
    regenerate: bool = False  # prepare the ready reports again with the new details


class ReplyDraft(BaseModel):
    to: str | None
    subject: str
    body: str


class ReportOut(_Out):
    id: int
    status: str
    message: str | None
    warnings: list[str]
    template_version_id: int
    template_version_number: int | None
    template_is_active: bool
    cv_version: int
    created_at: datetime
    finished_at: datetime | None
    queue_ahead: int | None = None
    eta_seconds: int | None = None
    downloaded_at: datetime | None = None
    # Only for a document that gave no report: a message asking its author for the CV.
    reply: ReplyDraft | None = None
    other_position: bool = False


class CandidateOut(_Out):
    id: int
    name: str
    created_at: datetime
    cv_filename: str | None
    cv_version: int
    cv_uploaded_at: datetime | None
    report: ReportOut | None
    outdated: bool
    possible_duplicate: bool
    report_count: int = 0


class PositionSummary(_Out):
    id: int
    job_title: str
    hiring_company: str
    created_at: datetime
    created_by: str
    candidates: int
    ready: int
    in_progress: int
    needs_attention: int
    outdated: int
    mixed_versions: bool
    updated_at: datetime


class DuplicateGroupOut(BaseModel):
    candidate_ids: list[int]
    reasons: list[str]


class PositionDetail(PositionSummary):
    candidate_list: list[CandidateOut]
    duplicates: list[DuplicateGroupOut] = []


class MergeIn(BaseModel):
    other_id: int


class DismissDuplicatesIn(BaseModel):
    candidate_ids: list[int]


class QueueItemOut(_Out):
    kind: str
    id: int
    label: str
    context: str
    link: str
    state: str  # processing | waiting | retrying
    message: str | None
    place: int
    eta_seconds: int | None
    queued_at: datetime | None
    removable: bool  # whether this user may take it out of the queue


class QueueOut(BaseModel):
    total: int
    seconds_per_item: float
    items: list[QueueItemOut]


class TrialOut(_Out):
    """A trial report of a template, from a real candidate's CV."""
    id: int
    status: str
    candidate_id: int
    candidate_name: str
    position_title: str
    message: str | None
    warnings: list[str]
    created_at: datetime
    finished_at: datetime | None
    eta_seconds: int | None = None


class TrialIn(BaseModel):
    candidate_id: int


class CandidateHit(_Out):
    """A candidate found by the search box: enough to recognise them and open their page."""
    id: int
    name: str
    position_id: int
    position_title: str
    hiring_company: str
    status: str | None


class CvFileOut(_Out):
    id: int
    version: int
    filename: str
    uploaded_at: datetime
    kind: str = "pdf"  # "pdf" or "docx"


class CandidateDetail(_Out):
    id: int
    name: str
    position_id: int
    position_title: str
    hiring_company: str
    cv_files: list[CvFileOut]
    reports: list[ReportOut]  # newest first


class UploadResultOut(BaseModel):
    filename: str
    candidate_id: int | None
    error: str | None
    # The same file was already uploaded to this position: it was not added again.
    duplicate_of: str | None = None


class TemplateOut(_Out):
    id: int
    number: int | None
    status: str
    filename: str
    is_active: bool
    uploaded_at: datetime
    uploaded_by: str | None
    confirmed_at: datetime | None
    activated_at: datetime | None = None
    error: str | None


class FieldReview(BaseModel):
    path: str
    label: str
    description: str
    kind: str
    source: str
    missing: str
    appears_in: list[str]
    fields: list[FieldReview] = []


class TemplateChanges(BaseModel):
    compared_with: int | None  # version number of the template in use
    added: list[str]
    removed: list[str]


class TemplateDetail(TemplateOut):
    fields: list[FieldReview]
    removed_text: list[str]
    notes: list[str]
    warnings: list[str]
    changes: TemplateChanges | None = None


class PoliciesIn(BaseModel):
    policies: dict[str, str]
