"""The two background jobs: interpreting a template and generating a report.

Database work happens in short transactions; the slow part (model calls, rendering)
runs outside them, and the record is re-read before it is updated, because a manager
may delete a candidate while its report is being prepared.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .ai.cv_file import UnreadableCv, load_cv
from .ai.extract import NotACv, extract_cv, report_data
from .ai.interpret import InterpretationFailed, interpret_template
from .context import AppContext
from .docx_engine import InvalidDocx, RenderError, TemplateSpec, render
from .identity import other_position, other_position_text
from .llm.client import LlmError
from .models import (
    Candidate,
    Report,
    ReportStatus,
    TemplateStatus,
    TemplateTrial,
    TemplateVersion,
    User,
)
from .storage import new_key

log = logging.getLogger(__name__)

NAME_KEYS = ("candidate_name", "full_name", "name")


class RetryLater(Exception):
    """A temporary problem (rate limit, model unavailable): try the job again later."""


def _now() -> datetime:
    return datetime.now(UTC)


def _today(ctx: AppContext) -> date:
    """The day on the reviewers' calendar: in UTC it would be tomorrow's date at night."""
    return datetime.now(ZoneInfo(ctx.settings.report_timezone)).date()


# --------------------------------------------------------------------------- reports

def run_report(ctx: AppContext, report_id: int) -> None:
    with ctx.db.session() as s:
        report = s.get(Report, report_id)
        if report is None:
            return  # the candidate was deleted meanwhile
        report.status = ReportStatus.processing
        report.started_at = _now()
        report.message = None
        cv_key = report.cv_file.blob_key
        # The template in use at this moment, which may have changed since it was requested.
        active = s.scalars(select(TemplateVersion).where(TemplateVersion.is_active)).first()
        if active is not None:
            report.template_version = active
        template = report.template_version
        template_key, spec = template.blob_key, TemplateSpec.model_validate(template.spec)
        position = report.candidate.position
        context = {"position_title": position.job_title,
                   "hiring_company": position.hiring_company,
                   "prepared_by": report.requested_by.email}

    settings = ctx.settings
    try:
        cv = load_cv(ctx.store.get(cv_key), images=settings.extraction_input != "text")
        extraction = extract_cv(cv, spec, ctx.llm, mode=settings.extraction_input,
                                max_output_tokens=settings.extraction_max_output_tokens)
        data = report_data(spec, extraction.data, today=_today(ctx), **context)
        docx = render(ctx.store.get(template_key), spec, data)
    except NotACv as exc:
        _not_a_cv(ctx, report_id, exc)
        return
    except UnreadableCv as exc:
        _end(ctx, report_id, ReportStatus.needs_attention, str(exc))
        return
    except LlmError as exc:
        if exc.retryable:
            raise RetryLater(str(exc)) from exc
        _end(ctx, report_id, ReportStatus.failed,
             f"The AI service could not process this CV: {exc}")
        return
    except RenderError as exc:
        log.exception("Rendering failed for report %s", report_id)
        _end(ctx, report_id, ReportStatus.failed, f"The report could not be written: {exc}")
        return

    key = new_key("reports", ".docx")
    ctx.store.put(key, docx)
    with ctx.db.session() as s:
        report = s.get(Report, report_id)
        if report is None:
            ctx.store.delete(key)
            return
        report.status = ReportStatus.ready
        report.blob_key = key
        report.extracted = extraction.data
        report.warnings = extraction.warnings
        report.input_tokens += extraction.input_tokens
        report.output_tokens += extraction.output_tokens
        report.finished_at = _now()
        name = next((extraction.data.get(k) for k in NAME_KEYS if extraction.data.get(k)), None)
        if name:
            s.get(Candidate, report.candidate_id).name = name[:300]


def _end(ctx: AppContext, report_id: int, status: ReportStatus, message: str) -> None:
    with ctx.db.session() as s:
        report = s.get(Report, report_id)
        if report is not None:
            report.status = status
            report.message = message
            report.finished_at = _now()


def _not_a_cv(ctx: AppContext, report_id: int, exc: NotACv) -> None:
    """Keep what was read about the document, so the reviewer can write to its author; a
    letter that names another role or company is said to be for another position."""
    with ctx.db.session() as s:
        report = s.get(Report, report_id)
        if report is None:
            return
        message = str(exc)
        info = exc.info
        if info is not None:
            position = report.candidate.position
            elsewhere = other_position(info, position.job_title, position.hiring_company)
            if elsewhere:
                message = f"{message} {other_position_text(info)}"
            report.extracted = {"document": info.as_dict(), "other_position": elsewhere}
            # The file name is only a guess at the candidate's name; the letter knows better.
            if info.author_name and len(report.candidate.reports) == 1:
                report.candidate.name = info.author_name
        report.status = ReportStatus.needs_attention
        report.message = message
        report.finished_at = _now()


def report_waiting(ctx: AppContext, report_id: int, message: str) -> None:
    with ctx.db.session() as s:
        report = s.get(Report, report_id)
        if report is not None:
            report.status = ReportStatus.queued
            report.message = message


def report_gave_up(ctx: AppContext, report_id: int, message: str) -> None:
    _end(ctx, report_id, ReportStatus.failed, message)


# ------------------------------------------------------------------------- templates

def run_interpretation(ctx: AppContext, template_id: int) -> None:
    with ctx.db.session() as s:
        tv = s.get(TemplateVersion, template_id)
        if tv is None or tv.status != TemplateStatus.analyzing:
            return
        key = tv.blob_key
    try:
        result = interpret_template(
            ctx.store.get(key), ctx.llm,
            max_output_tokens=ctx.settings.interpretation_max_output_tokens)
    except InvalidDocx as exc:
        _template_failed(ctx, template_id, str(exc))
        return
    except InterpretationFailed as exc:
        _template_failed(ctx, template_id, "The template could not be interpreted reliably. "
                         "Problems found: " + "; ".join(exc.problems[:5]))
        return
    except LlmError as exc:
        if exc.retryable:
            raise RetryLater(str(exc)) from exc
        _template_failed(ctx, template_id, f"The AI service could not read the template: {exc}")
        return
    with ctx.db.session() as s:
        tv = s.get(TemplateVersion, template_id)
        if tv is None or tv.status != TemplateStatus.analyzing:
            return
        tv.spec = result.spec.model_dump(mode="json")
        tv.warnings = result.warnings
        tv.status = TemplateStatus.review


def _template_failed(ctx: AppContext, template_id: int, message: str) -> None:
    with ctx.db.session() as s:
        tv = s.get(TemplateVersion, template_id)
        if tv is not None:
            tv.status = TemplateStatus.failed
            tv.error = message


def template_gave_up(ctx: AppContext, template_id: int, message: str) -> None:
    _template_failed(ctx, template_id, message)


# --------------------------------------------------------------- template trials

def run_trial(ctx: AppContext, trial_id: int) -> None:
    """A report from a real CV with a template under review. Same steps as a report; the
    result is only shown to the manager and replaced by the next trial."""
    with ctx.db.session() as s:
        trial = s.get(TemplateTrial, trial_id)
        if trial is None:
            return
        if trial.template_version.status == TemplateStatus.cancelled:
            trial.status = ReportStatus.failed
            trial.message = "The template was cancelled."
            return
        trial.status = ReportStatus.processing
        trial.message = None
        cv_key = trial.cv_file.blob_key
        tv = trial.template_version
        template_key, spec = tv.blob_key, TemplateSpec.model_validate(tv.spec)
        position = trial.cv_file.candidate.position
        context = {"position_title": position.job_title,
                   "hiring_company": position.hiring_company,
                   "prepared_by": s.get(User, trial.requested_by_id).email}

    settings = ctx.settings
    try:
        cv = load_cv(ctx.store.get(cv_key), images=settings.extraction_input != "text")
        extraction = extract_cv(cv, spec, ctx.llm, mode=settings.extraction_input,
                                max_output_tokens=settings.extraction_max_output_tokens)
        data = report_data(spec, extraction.data, today=_today(ctx), **context)
        docx = render(ctx.store.get(template_key), spec, data)
    except (NotACv, UnreadableCv) as exc:
        _end_trial(ctx, trial_id, str(exc))
        return
    except LlmError as exc:
        if exc.retryable:
            raise RetryLater(str(exc)) from exc
        _end_trial(ctx, trial_id, f"The AI service could not process this CV: {exc}")
        return
    except RenderError as exc:
        log.exception("Rendering failed for trial %s", trial_id)
        _end_trial(ctx, trial_id, f"The report could not be written: {exc}")
        return

    key = new_key("trials", ".docx")
    ctx.store.put(key, docx)
    with ctx.db.session() as s:
        trial = s.get(TemplateTrial, trial_id)
        if trial is None:  # replaced or deleted meanwhile
            ctx.store.delete(key)
            return
        trial.status = ReportStatus.ready
        trial.blob_key = key
        trial.warnings = extraction.warnings
        trial.finished_at = _now()


def _end_trial(ctx: AppContext, trial_id: int, message: str) -> None:
    with ctx.db.session() as s:
        trial = s.get(TemplateTrial, trial_id)
        if trial is not None:
            trial.status = ReportStatus.failed
            trial.message = message
            trial.finished_at = _now()


def trial_waiting(ctx: AppContext, trial_id: int, message: str) -> None:
    with ctx.db.session() as s:
        trial = s.get(TemplateTrial, trial_id)
        if trial is not None:
            trial.status = ReportStatus.queued
            trial.message = message


HANDLERS = {
    "generate_report": (run_report, report_waiting, report_gave_up),
    "template_trial": (run_trial, trial_waiting, _end_trial),
    "interpret_template": (run_interpretation, None, template_gave_up),
}
