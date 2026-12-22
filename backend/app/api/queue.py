"""The processing queue as users see it: what runs now, what waits, and for how long."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from ..models import (
    Job,
    JobStatus,
    Report,
    ReportStatus,
    Role,
    TemplateTrial,
    TemplateVersion,
    User,
)

DEFAULT_SECONDS_PER_ITEM = 30.0


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)  # SQLite returns naive UTC datetimes
    return dt


@dataclass
class QueueSnapshot:
    jobs: list[Job]
    position: dict[tuple[str, int], int]  # (kind, target id) -> 0-based place in the queue
    seconds_per_item: float

    def eta_seconds(self, kind: str, target_id: int) -> int | None:
        place = self.position.get((kind, target_id))
        if place is None:
            return None
        job = self.jobs[place]
        eta = (place + 1) * self.seconds_per_item
        run_after = _aware(job.run_after)
        if job.status == JobStatus.queued and run_after:
            eta = max(eta, (run_after - datetime.now(UTC)).total_seconds())
        return int(eta)


def _seconds_per_item(s: Session) -> float:
    """Observed pace: the typical gap between the last reports that finished."""
    done = [_aware(t) for t in s.scalars(
        select(Report.finished_at)
        .where(Report.status == ReportStatus.ready, Report.finished_at.is_not(None))
        .order_by(Report.finished_at.desc()).limit(11)
    ).all()]
    gaps = [(a - b).total_seconds() for a, b in zip(done, done[1:], strict=False)]
    gaps = [g for g in gaps if 0 < g < 600]  # ignore idle periods between batches
    if len(gaps) < 2:
        return DEFAULT_SECONDS_PER_ITEM
    return min(max(statistics.median(gaps), 10.0), 180.0)


def snapshot(s: Session) -> QueueSnapshot:
    running_first = case((Job.status == JobStatus.running, 0), else_=1)
    rows = s.scalars(
        select(Job)
        .where(Job.status.in_([JobStatus.queued, JobStatus.running]))
        .order_by(running_first, Job.run_after, Job.id)
    ).all()
    return QueueSnapshot(
        jobs=list(rows),
        position={(j.kind, j.target_id): i for i, j in enumerate(rows)},
        seconds_per_item=_seconds_per_item(s),
    )


def queue_items(s: Session, user: User, snap: QueueSnapshot) -> list[dict]:
    """The queue entries with their place and estimated wait. Reports are for everyone;
    the reading and the trials of templates are described to managers only.
    """
    items = []
    now = datetime.now(UTC)
    for place, job in enumerate(snap.jobs):
        if job.kind == "generate_report":
            r = s.get(Report, job.target_id)
            if r is None:
                continue
            position = r.candidate.position
            label, context, link = r.candidate.name, \
                f"{position.job_title} · {position.hiring_company}", f"/positions/{position.id}"
            message = r.message
        elif job.kind == "interpret_template":
            if user.role != Role.manager:
                continue
            tv = s.get(TemplateVersion, job.target_id)
            if tv is None:
                continue
            label, context, link, message = tv.filename, "New template", f"/templates/{tv.id}", None
        elif job.kind == "template_trial":
            if user.role != Role.manager:
                continue
            trial = s.get(TemplateTrial, job.target_id)
            if trial is None:
                continue
            tv = trial.template_version
            label = f"Trial: {trial.cv_file.candidate.name}"
            context = f"Template version {tv.number}" if tv.number else f"Template {tv.filename}"
            link, message = f"/templates/{tv.id}", trial.message
        else:
            continue
        # Taking a candidate's first report out deletes the candidate: managers only.
        removable = job.kind == "generate_report" and job.status == JobStatus.queued and \
            (user.role == Role.manager or len(r.candidate.reports) > 1)
        run_after = _aware(job.run_after)
        retrying = job.status == JobStatus.queued and run_after and run_after > now
        items.append({
            "kind": job.kind,
            "id": job.target_id,
            "label": label,
            "context": context,
            "link": link,
            "state": "processing" if job.status == JobStatus.running
            else "retrying" if retrying else "waiting",
            "message": message,
            "place": place + 1,
            "eta_seconds": snap.eta_seconds(job.kind, job.target_id),
            "queued_at": _aware(job.created_at),
            "removable": removable,
        })
    return items
