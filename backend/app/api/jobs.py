from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import now
from app.core.security import access, audit, db_dep, scoped
from app.models import Dataset, Pipeline, PipelineRun, ProcessingJob
from app.services import jobs
from app.services.pipelines import enqueue
from app.services.queries import literal_contains, paginate

router = APIRouter(prefix="/workspaces/{workspace_id}/jobs", tags=["Monitoring"])
read = access()
write = access("Analyst", "jobs:write")


@router.get("")
def list_jobs(
    workspace_id: UUID, status: Literal["pending", "running", "success", "failed", "cancelled"] | None = None,
    search: Annotated[str, Query(max_length=120)] = "",
    page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = db_dep, _principal=read,
):
    query = select(ProcessingJob).where(ProcessingJob.workspace_id == workspace_id)
    if status:
        query = query.where(ProcessingJob.status == status)
    if search:
        query = query.where(literal_contains(ProcessingJob.label, search))
    return paginate(db, query.order_by(ProcessingJob.created_at.desc(), ProcessingJob.id),
                    page, limit, transform=jobs.job_view)


@router.get("/{job_id}")
def detail(workspace_id: UUID, job_id: UUID, db: Session = db_dep, _principal=read):
    return jobs.job_view(scoped(db, ProcessingJob, workspace_id, job_id))


def manage_allowed(principal, job):
    if principal.role == "Analyst" and job.kind in {"ingest", "pipeline", "source"}:
        raise HTTPException(403, "Data Engineer role is required to manage this job")


@router.post("/{job_id}/cancel")
def cancel(workspace_id: UUID, job_id: UUID, db: Session = db_dep, principal=write):
    job = scoped(db, ProcessingJob, workspace_id, job_id, lock=True)
    manage_allowed(principal, job)
    if job.status in jobs.terminal:
        raise HTTPException(409, "This job already finished")
    job.cancel_requested = True
    if job.status == "pending":
        job.status, job.completed_at, job.error = "cancelled", now(), "Job cancelled"
        if job.kind == "ingest":
            item = db.get(Dataset, UUID(job.payload["dataset_id"]))
            if item:
                item.status, item.error = "cancelled", job.error
        if job.kind == "pipeline":
            run = db.get(PipelineRun, UUID(job.payload["run_id"]))
            for step in run.steps:
                step.status, step.completed_at, step.message = "skipped", now(), job.error
        jobs.notify(db, job)
    audit(db, workspace_id, principal, "job.cancel_requested", job.id)
    db.commit()
    return jobs.job_view(job)


@router.post("/{job_id}/retry", status_code=202)
def retry(workspace_id: UUID, job_id: UUID, tasks: BackgroundTasks, db: Session = db_dep, principal=write):
    old = scoped(db, ProcessingJob, workspace_id, job_id, lock=True)
    manage_allowed(principal, old)
    if old.status not in {"failed", "cancelled"}:
        raise HTTPException(409, "Only failed or cancelled jobs can be retried")
    if old.kind == "pipeline":
        original = scoped(db, PipelineRun, workspace_id, UUID(old.payload["run_id"]))
        pipeline = db.get(Pipeline, original.pipeline_id) if original.pipeline_id else None
        replacement = enqueue(db, pipeline, "retry", snapshot=original.workflow,
                              workspace_id=workspace_id, name=original.pipeline_name).job
    else:
        if old.kind == "ingest":
            item = scoped(db, Dataset, workspace_id, UUID(old.payload["dataset_id"]), lock=True)
            if item.status not in {"failed", "cancelled"}:
                raise HTTPException(409, "The dataset already has an ingestion job or is ready")
            item.status, item.error = "pending", None
        replacement = jobs.submit(db, workspace_id, old.kind, old.label, dict(old.payload))
    audit(db, workspace_id, principal, "job.retried", replacement.id, original_job_id=str(old.id))
    db.commit()
    tasks.add_task(jobs.dispatch, replacement.id)
    return jobs.job_view(replacement)
