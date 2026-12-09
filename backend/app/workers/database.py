"""Single-worker runtime for hosting that suspends the entire web instance."""

import logging
from datetime import timedelta
from threading import Event, Thread
from time import monotonic

from sqlalchemy import select

from app.core.db import session
from app.models import ProcessingJob
from app.services import jobs
from app.services.pipelines import schedule_due

logger = logging.getLogger(__name__)
work_available = Event()
schedule_interval = 30


def wake_worker():
    work_available.set()


def oldest_pending():
    with session() as db:
        return db.scalar(select(ProcessingJob.id).where(
            ProcessingJob.status == "pending", ProcessingJob.cancel_requested.is_(False),
        ).order_by(ProcessingJob.created_at, ProcessingJob.id).limit(1))


class DatabaseWorker:
    def __init__(self, timeout):
        self.timeout = timeout
        self.stop = Event()
        self.thread = Thread(target=self.run, name="dataforge-db-worker", daemon=True)

    @property
    def alive(self):
        return self.thread.is_alive()

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        wake_worker()
        self.thread.join(timeout=5)

    def run(self):
        next_tick = 0.0
        while not self.stop.is_set():
            work_available.clear()
            try:
                timestamp = monotonic()
                if timestamp >= next_tick:
                    jobs.reconcile_stale(timedelta(seconds=self.timeout + 60))
                    schedule_due()
                    next_tick = timestamp + schedule_interval
                job = oldest_pending()
                if job and not self.stop.is_set():
                    jobs.execute(job, stop=self.stop, timeout=self.timeout)
                    continue
            except Exception as exc:
                logger.warning("Database worker iteration failed (%s)", type(exc).__name__)
                work_available.wait(5)
                continue
            work_available.wait(max(0, next_tick - monotonic()))
