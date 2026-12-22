"""Background worker: `python -m app.worker`.

Run exactly one worker process: the model quota is shared, and the token budget that
keeps us under it lives in this process.
"""

from __future__ import annotations

import logging
import signal
import threading
import time

from . import jobs
from .config import get_settings
from .context import AppContext, build_context
from .pipeline import HANDLERS, RetryLater

log = logging.getLogger("app.worker")


def run_once(ctx: AppContext) -> bool:
    """Process one due job. Returns False when there was nothing to do."""
    job = jobs.claim_next(ctx.db)
    if job is None:
        return False
    run, on_wait, on_give_up = HANDLERS[job.kind]
    started = time.monotonic()
    try:
        run(ctx, job.target_id)
    except RetryLater as exc:
        if job.attempts >= ctx.settings.job_max_attempts:
            on_give_up(ctx, job.target_id,
                       f"The AI service stayed unavailable after {job.attempts} attempts. "
                       "Try generating it again later.")
            jobs.finish(ctx.db, job.id, error=str(exc))
        else:
            delay = min(30 * 2 ** (job.attempts - 1), 600)
            if on_wait:
                on_wait(ctx, job.target_id,
                        f"Waiting for the AI service (busy); retrying in about {delay} s.")
            jobs.retry_later(ctx.db, job.id, delay, str(exc))
        log.warning("job %s %s will retry: %s", job.id, job.kind, exc)
        return True
    except Exception as exc:  # unexpected: record it, never leave the item stuck
        log.exception("job %s %s crashed", job.id, job.kind)
        on_give_up(ctx, job.target_id, "An unexpected error occurred. Try generating it again.")
        jobs.finish(ctx.db, job.id, error=repr(exc))
        return True
    jobs.finish(ctx.db, job.id)
    log.info("job %s %s done in %.1fs", job.id, job.kind, time.monotonic() - started)
    return True


def run_forever(ctx: AppContext, stop: threading.Event) -> None:
    last_sweep = 0.0
    while not stop.is_set():
        if time.monotonic() - last_sweep > 60:
            if n := jobs.requeue_stale(ctx.db):
                log.warning("requeued %d stale job(s)", n)
            last_sweep = time.monotonic()
        try:
            busy = run_once(ctx)
        except Exception:
            log.exception("worker loop error")
            busy = False
        if not busy:
            stop.wait(ctx.settings.worker_poll_seconds)


def start_in_thread(ctx: AppContext) -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_forever, args=(ctx, stop), name="worker", daemon=True).start()
    return stop


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ctx = build_context(get_settings())
    ctx.db.create_all()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    log.info("worker started")
    run_forever(ctx, stop)


if __name__ == "__main__":
    main()
