import logging
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select

from app.core.config import settings
from app.core.db import now, session
from app.engines.tabular import DataError
from app.models import Dataset, Notification, PipelineRun, PipelineRunStep, ProcessingJob, Workspace
from app.services import storage

logger = logging.getLogger(__name__)
terminal = {"success", "failed", "cancelled"}


class Cancelled(Exception):
    pass


def fields(item, names):
    return {name: getattr(item, name) for name in names.split()}


def job_view(job):
    return fields(job, (
        "id kind label status result error progress records attempts cancel_requested "
        "created_at started_at completed_at"
    ))


def submit(db, workspace_id, kind, label, payload):
    job = ProcessingJob(workspace_id=workspace_id, kind=kind, label=label[:160], payload=payload)
    db.add(job)
    db.flush()
    return job


def dispatch(job_id):
    if settings().queue_mode == "database":
        from app.workers.database import wake_worker
        wake_worker()
        return
    if settings().app_env == "test":
        execute(job_id)
        return
    from app.workers.celery_app import execute_task

    try:
        execute_task.apply_async(args=[str(job_id)], retry=False, ignore_result=True)
    except Exception:
        logger.warning("Job dispatch unavailable, scheduler will retry")
    else:
        with session() as db:
            job = db.get(ProcessingJob, job_id)
            if job and job.status == "pending":
                job.dispatch_at = now()
                db.commit()


class JobContext:
    def __init__(self, job, directory, stop=None, timeout=None):
        self.id = job.id
        self.workspace_id = job.workspace_id
        self.directory = directory
        self.published = []
        self.last_check = 0.0
        self.stop = stop
        self.deadline = monotonic() + timeout if timeout else None

    def check(self, _records=0, *, force=False):
        timestamp = monotonic()
        if self.stop is not None and self.stop.is_set():
            raise DataError("Worker stopped before processing completed. Retry this job.")
        if self.deadline and timestamp >= self.deadline:
            raise DataError("Job exceeded its time limit")
        if not force and timestamp - self.last_check < 0.75:
            return
        self.last_check = timestamp
        with session() as db:
            job = db.get(ProcessingJob, self.id)
            if not job or job.cancel_requested or job.status != "running":
                raise Cancelled

    def progress(self, ratio):
        self.check(force=True)
        with session() as db:
            job = db.get(ProcessingJob, self.id)
            job.progress = max(job.progress, min(99, int(ratio)))
            db.commit()

    def publish(self, key, path):
        self.check(force=True)
        self.published.append(key)
        storage.put(key, path)

    def discard(self):
        for key in self.published:
            try:
                storage.delete(key)
            except Exception:
                logger.warning("Failed to remove an uncommitted object")


def ingestion(db, ctx, payload):
    from app.services.datasets import fill_profile

    item = db.get(Dataset, UUID(payload["dataset_id"]))
    if not item or item.workspace_id != ctx.workspace_id:
        raise DataError("Dataset no longer exists")
    with storage.local_blob(item.storage_key) as source:
        fill_profile(item, source, ctx.check)
    return {"dataset_id": str(item.id)}, item.record_count


def perform(db, ctx, job):
    if job.kind == "ingest":
        return ingestion(db, ctx, job.payload)
    if job.kind == "pipeline":
        from app.services.pipelines import execute_pipeline
        return execute_pipeline(db, ctx, job.payload)
    if job.kind in {"validate", "process", "restore"}:
        from app.services.processing import run_processing
        return run_processing(db, ctx, job.kind, job.payload)
    if job.kind == "source":
        from app.services.sources import run_sync
        return run_sync(db, ctx, job.payload)
    if job.kind == "report":
        from app.services.reports import run_report
        return run_report(db, ctx, job.payload)
    raise DataError("Unsupported job type")


def notify(db, job):
    workspace = db.get(Workspace, job.workspace_id)
    if workspace.preferences.get("job_notifications", True):
        db.add(Notification(
            workspace_id=job.workspace_id, job_id=job.id,
            title=job.label, body=job.error or f"Job {job.status}",
        ))


def finish_failed(job_id, status, message):
    with session() as db:
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update())
        if not job or job.status in terminal:
            return
        job.status = "cancelled" if job.cancel_requested else status
        job.error = "Job cancelled" if job.cancel_requested else message
        job.completed_at = now()
        if job.kind == "ingest":
            item = db.get(Dataset, UUID(job.payload["dataset_id"]))
            if item and item.status != "ready":
                item.status, item.error = job.status, job.error
        if job.kind == "pipeline":
            run = db.get(PipelineRun, UUID(job.payload["run_id"]))
            if run:
                for step in run.steps:
                    if step.status in {"pending", "running"}:
                        step.status = job.status if step.status == "running" else "skipped"
                        step.completed_at = now()
                        step.message = job.error
        notify(db, job)
        db.commit()


def execute(job_id, *, stop=None, timeout=None):
    job_id = UUID(str(job_id))
    with session() as db:
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update())
        if job is None or job.status != "pending" or job.cancel_requested:
            return
        job.status, job.started_at, job.progress = "running", now(), 1
        job.attempts += 1
        db.commit()
    with TemporaryDirectory(prefix="dataforge-job-") as directory:
        ctx = JobContext(job, Path(directory), stop, timeout)
        try:
            with session() as db:
                current = db.get(ProcessingJob, job_id)
                result, records = perform(db, ctx, current)
                ctx.check(force=True)
                final = db.scalar(
                    select(ProcessingJob).where(ProcessingJob.id == job_id)
                    .with_for_update().execution_options(populate_existing=True)
                )
                if final.cancel_requested or final.status != "running":
                    raise Cancelled
                final.status, final.progress, final.completed_at = "success", 100, now()
                final.result, final.records = result, records
                notify(db, final)
                db.commit()
        except Cancelled:
            ctx.discard()
            finish_failed(job_id, "cancelled", "Job cancelled")
        except (DataError, SoftTimeLimitExceeded) as error:
            ctx.discard()
            message = "Job exceeded its time limit" if isinstance(error, SoftTimeLimitExceeded) else str(error)
            finish_failed(job_id, "failed", message)
        except Exception as error:
            ctx.discard()
            logger.error("Job %s failed (%s)", job_id, type(error).__name__)
            finish_failed(job_id, "failed", "Processing failed. Review the dataset and job configuration.")


def reconcile_stale(max_age):
    with session() as db:
        stale = list(db.scalars(select(ProcessingJob.id).where(
            ProcessingJob.status == "running", ProcessingJob.started_at < now() - max_age
        ).limit(50)))
    for job_id in stale:
        finish_failed(job_id, "failed", "Worker stopped before processing completed")


def reconcile():
    reconcile_stale(timedelta(minutes=32))
    timestamp = now()
    with session() as db:
        pending = list(db.scalars(select(ProcessingJob.id).where(
            ProcessingJob.status == "pending", ProcessingJob.cancel_requested.is_(False),
            (ProcessingJob.dispatch_at.is_(None) & (ProcessingJob.created_at < timestamp - timedelta(seconds=15)))
            | (ProcessingJob.dispatch_at < timestamp - timedelta(minutes=5)),
        ).limit(50)))
    for job_id in pending:
        dispatch(job_id)
