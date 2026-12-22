"""Relational data model.

Key relationships:
* A Position has Candidates; a Candidate has CV files (versions) and Reports.
* A Report records the exact CV file and template version it was generated from, so
  every report can be explained and regenerated, and a template change never alters a
  report that already exists.
* Template versions are immutable once confirmed. Exactly one is active (enforced by
  a partial unique index).
* Deleting a position or candidate cascades to its CVs and reports (and the service
  layer deletes their files). Template versions are never deleted while a report uses
  them.
"""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def _enum(cls):
    return Enum(cls, native_enum=False, values_callable=lambda e: [m.value for m in e],
                length=32)


class Role(enum.StrEnum):
    reviewer = "reviewer"
    manager = "manager"


class TemplateStatus(enum.StrEnum):
    analyzing = "analyzing"  # uploaded, interpretation running
    review = "review"  # interpretation ready, waiting for the manager
    failed = "failed"  # could not be interpreted
    confirmed = "confirmed"  # a version that can be used
    cancelled = "cancelled"  # discarded by the manager


class ReportStatus(enum.StrEnum):
    queued = "queued"
    processing = "processing"
    ready = "ready"
    failed = "failed"  # something went wrong; can be generated again
    needs_attention = "needs_attention"  # the uploaded document cannot give a report


class JobStatus(enum.StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Position(Base):
    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_title: Mapped[str] = mapped_column(String(300))
    hiring_company: Mapped[str] = mapped_column(String(300))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    created_by: Mapped[User] = relationship()
    candidates: Mapped[list[Candidate]] = relationship(
        back_populates="position", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Candidate.id",
    )


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"),
                                             index=True)
    name: Mapped[str] = mapped_column(String(300))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    position: Mapped[Position] = relationship(back_populates="candidates")
    cv_files: Mapped[list[CvFile]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan", passive_deletes=True,
        order_by="CvFile.version",
    )
    reports: Mapped[list[Report]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Report.id",
    )

    @property
    def latest_cv(self) -> CvFile | None:
        return self.cv_files[-1] if self.cv_files else None

    @property
    def latest_report(self) -> Report | None:
        return self.reports[-1] if self.reports else None


class CvFile(Base):
    __tablename__ = "cv_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"),
                                              index=True)
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))
    blob_key: Mapped[str] = mapped_column(String(300))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="cv_files")
    trials: Mapped[list[TemplateTrial]] = relationship(back_populates="cv_file",
                                                       passive_deletes=True)


class TemplateVersion(Base):
    __tablename__ = "template_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int | None] = mapped_column(Integer, unique=True)  # set on confirmation
    status: Mapped[TemplateStatus] = mapped_column(_enum(TemplateStatus))
    filename: Mapped[str] = mapped_column(String(300))
    blob_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    spec: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    uploaded_by: Mapped[User | None] = relationship(foreign_keys=[uploaded_by_id])
    confirmed_by: Mapped[User | None] = relationship(foreign_keys=[confirmed_by_id])

    __table_args__ = (
        Index("one_active_template", "is_active", unique=True,
              sqlite_where=text("is_active = 1"), postgresql_where=text("is_active")),
    )


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"),
                                              index=True)
    cv_file_id: Mapped[int] = mapped_column(ForeignKey("cv_files.id", ondelete="CASCADE"))
    template_version_id: Mapped[int] = mapped_column(ForeignKey("template_versions.id"))
    status: Mapped[ReportStatus] = mapped_column(_enum(ReportStatus))
    message: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    blob_key: Mapped[str | None] = mapped_column(String(300))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    candidate: Mapped[Candidate] = relationship(back_populates="reports")
    cv_file: Mapped[CvFile] = relationship()
    template_version: Mapped[TemplateVersion] = relationship()
    requested_by: Mapped[User] = relationship()


class TemplateTrial(Base):
    """A report prepared with a template that may not be in use yet, from a real candidate's CV,
    so the manager sees the result before confirming. It is not a candidate's report: only the
    latest trial of each template is kept, and it is deleted with the CV it was made from."""

    __tablename__ = "template_trials"
    id: Mapped[int] = mapped_column(primary_key=True)
    template_version_id: Mapped[int] = mapped_column(
        ForeignKey("template_versions.id", ondelete="CASCADE"), index=True)
    cv_file_id: Mapped[int] = mapped_column(ForeignKey("cv_files.id", ondelete="CASCADE"))
    status: Mapped[ReportStatus] = mapped_column(_enum(ReportStatus))
    message: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    blob_key: Mapped[str | None] = mapped_column(String(300))
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    template_version: Mapped[TemplateVersion] = relationship()
    cv_file: Mapped[CvFile] = relationship(back_populates="trials")


class DuplicateDismissal(Base):
    """Two candidates of a position that a user said are different people."""

    __tablename__ = "duplicate_dismissals"
    id: Mapped[int] = mapped_column(primary_key=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"),
                                             index=True)
    candidate_a: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"))
    candidate_b: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"))
    dismissed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Job(Base):
    """A unit of background work (a durable queue in the database)."""

    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))  # interpret_template | generate_report
    target_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    """Who did what. Never holds candidate data: only ids and actions."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
