"""A small durable job queue stored in the database.

Why not Celery/Redis or Service Bus: the throughput is bound by the model's quota
(about one CV per minute), so a single worker is enough, and keeping the queue in the
same database as the data means a job and the record it belongs to are always
consistent. Jobs survive restarts; a job left "running" by a crashed worker is put back
in the queue after a timeout.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .db import Database
from .models import Job, JobStatus

STALE_AFTER = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue(session: Session, kind: str, target_id: int) -> Job:
    job = Job(kind=kind, target_id=target_id, status=JobStatus.queued, run_after=_now())
    session.add(job)
    return job


def claim_next(db: Database) -> Job | None:
    """Take the oldest due job. The conditional UPDATE makes the claim safe even if two
    workers ever run at once."""
    with db.session() as s:
        candidates = s.scalars(
            select(Job.id)
            .where(Job.status == JobStatus.queued, Job.run_after <= _now())
            .order_by(Job.run_after, Job.id)
            .limit(5)
        ).all()
        for job_id in candidates:
            claimed = s.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == JobStatus.queued)
                .values(status=JobStatus.running, locked_at=_now(), attempts=Job.attempts + 1)
            ).rowcount
            if claimed:
                s.flush()
                return s.get(Job, job_id)
    return None


def finish(db: Database, job_id: int, *, error: str | None = None) -> None:
    with db.session() as s:
        job = s.get(Job, job_id)
        if job:
            job.status = JobStatus.failed if error else JobStatus.done
            job.last_error = error
            job.locked_at = None


def retry_later(db: Database, job_id: int, delay_seconds: float, error: str) -> None:
    with db.session() as s:
        job = s.get(Job, job_id)
        if job:
            job.status = JobStatus.queued
            job.run_after = _now() + timedelta(seconds=delay_seconds)
            job.last_error = error
            job.locked_at = None


def requeue_stale(db: Database) -> int:
    with db.session() as s:
        return s.execute(
            update(Job)
            .where(Job.status == JobStatus.running, Job.locked_at < _now() - STALE_AFTER)
            .values(status=JobStatus.queued, locked_at=None)
        ).rowcount


def queue_position(session: Session, job_kind: str, target_id: int) -> int | None:
    """How many jobs are ahead of this one (for 'waiting, 3 ahead of you')."""
    job = session.scalars(select(Job).where(Job.kind == job_kind, Job.target_id == target_id,
                                            Job.status == JobStatus.queued)
                          .order_by(Job.id.desc())).first()
    if job is None:
        return None
    return len(session.scalars(select(Job.id).where(
        Job.status.in_([JobStatus.queued, JobStatus.running]), Job.id < job.id)).all())
