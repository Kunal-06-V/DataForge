from datetime import datetime, time, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.datasets import attachment, temporary_download
from app.core.db import now
from app.core.security import access, audit, db_dep, scoped
from app.models import AuditLog, Dataset, Pipeline, PipelineRun, ProcessingJob, QualityReport, Report
from app.services import jobs
from app.services.pipelines import run_view
from app.services.queries import paginate
from app.services.reports import ReportInput, data_rows

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Analytics and reports"])
read = access()
write = access("Analyst", "jobs:write")


@router.get("/analytics")
def overview(
    workspace_id: UUID, days: Annotated[int, Query(ge=1, le=90)] = 30,
    db: Session = db_dep, _principal=read,
):
    today = now().date()
    since = today - timedelta(days=days - 1)
    start = datetime.combine(since, time.min, timezone.utc)
    run_filter = [PipelineRun.workspace_id == workspace_id, PipelineRun.created_at >= start]
    status = {name: {"count": count, "records": records} for name, count, records in db.execute(
        select(ProcessingJob.status, func.count(), func.coalesce(func.sum(ProcessingJob.records), 0))
        .select_from(PipelineRun).join(ProcessingJob).where(*run_filter).group_by(ProcessingJob.status)
    )}
    series = {str(day): {"date": str(day), "success": 0, "failed": 0, "records": 0, "quality": None}
              for day in (since + timedelta(days=index) for index in range(days))}
    day = func.date(PipelineRun.created_at)
    for stamp, state, count, volume in db.execute(select(
        day, ProcessingJob.status, func.count(), func.coalesce(func.sum(ProcessingJob.records), 0)
    ).select_from(PipelineRun).join(ProcessingJob).where(*run_filter).group_by(day, ProcessingJob.status)):
        point = series.get(str(stamp))
        if point and state in {"success", "failed"}:
            point[state] = count
            point["records"] += volume
    quality_day = func.date(QualityReport.created_at)
    quality_filter = (QualityReport.workspace_id == workspace_id, QualityReport.created_at >= start)
    for stamp, score in db.execute(select(
        quality_day, func.avg(QualityReport.score)
    ).where(*quality_filter).group_by(quality_day)):
        if str(stamp) in series:
            series[str(stamp)]["quality"] = round(score, 2)
    recent = db.scalars(select(PipelineRun).options(joinedload(PipelineRun.job)).where(
        PipelineRun.workspace_id == workspace_id,
    ).order_by(PipelineRun.created_at.desc()).limit(6))
    count = lambda model: db.scalar(select(func.count()).select_from(model).where(model.workspace_id == workspace_id))
    score = db.scalar(select(func.avg(QualityReport.score)).where(*quality_filter))
    activity = db.scalars(select(AuditLog).where(AuditLog.workspace_id == workspace_id)
                          .order_by(AuditLog.created_at.desc()).limit(6))
    return {
        "datasets": count(Dataset), "pipelines": count(Pipeline),
        "successful_runs": status.get("success", {}).get("count", 0),
        "failed_runs": status.get("failed", {}).get("count", 0),
        "records": sum(item["records"] for item in status.values()),
        "quality_score": round(score, 2) if score is not None else None,
        "status": status, "series": list(series.values()),
        "recent_runs": [run_view(item) for item in recent],
        "activity": [jobs.fields(item, "id action created_at") for item in activity],
    }


def report_view(report):
    return jobs.fields(report, "id job_id name kind format row_count created_at")


@router.get("/reports/preview")
def preview(
    workspace_id: UUID, kind: Literal["quality", "performance", "errors"] = "quality",
    days: Annotated[int, Query(ge=1, le=365)] = 30, db: Session = db_dep, _principal=read,
):
    headers, rows = data_rows(db, workspace_id, kind, days, limit=15)
    return {"columns": headers, "rows": rows}


@router.get("/reports")
def list_reports(
    workspace_id: UUID, page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20, db: Session = db_dep, _principal=read,
):
    query = select(Report).where(Report.workspace_id == workspace_id).order_by(Report.created_at.desc(), Report.id)
    return paginate(db, query, page, limit, transform=report_view)


@router.post("/reports", status_code=202)
def generate(workspace_id: UUID, data: ReportInput, tasks: BackgroundTasks, db: Session = db_dep, principal=write):
    job = jobs.submit(db, workspace_id, "report", data.name, data.model_dump())
    audit(db, workspace_id, principal, "report.requested", job.id, kind=data.kind, format=data.format)
    db.commit()
    tasks.add_task(jobs.dispatch, job.id)
    return jobs.job_view(job)


@router.get("/reports/{report_id}/download")
def download(workspace_id: UUID, report_id: UUID, db: Session = db_dep, _principal=read):
    item = scoped(db, Report, workspace_id, report_id)
    return attachment(item.storage_key, f"{item.name}.{item.format}", item.format)


@router.get("/reports/{report_id}/download-link")
def signed_download(workspace_id: UUID, report_id: UUID, db: Session = db_dep, _principal=read):
    item = scoped(db, Report, workspace_id, report_id)
    return temporary_download(item.storage_key, f"{item.name}.{item.format}")
