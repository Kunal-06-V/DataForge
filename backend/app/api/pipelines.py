from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.security import access, audit, db_dep, scoped
from app.models import Pipeline, PipelineRun, ProcessingJob
from app.services import jobs
from app.services.pipelines import PipelineInput, Workflow, enqueue, pipeline_view, run_view, set_pipeline, validate_graph
from app.services.queries import literal_contains, paginate

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Pipelines"])
read = access()
write = access("Data Engineer", scope=None)
execute = access("Data Engineer", "jobs:write")


@router.get("/pipelines")
def list_pipelines(
    workspace_id: UUID, search: Annotated[str, Query(max_length=120)] = "",
    page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = db_dep, _principal=read,
):
    query = select(Pipeline).where(Pipeline.workspace_id == workspace_id)
    if search:
        query = query.where(literal_contains(Pipeline.name, search))
    return paginate(db, query.order_by(Pipeline.created_at.desc(), Pipeline.id), page, limit, transform=pipeline_view)


@router.post("/pipelines/validate")
def validate(workspace_id: UUID, data: Workflow, db: Session = db_dep, _principal=write):
    _, order, _ = validate_graph(data, db, workspace_id)
    return {"valid": True, "execution_order": order}


def save(db, pipeline, workspace_id, data, principal, action):
    try:
        set_pipeline(db, pipeline, data, workspace_id)
        audit(db, workspace_id, principal, action, pipeline.id, name=pipeline.name)
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "A pipeline with this name already exists") from exc
    return pipeline_view(pipeline)


@router.post("/pipelines", status_code=201)
def create(workspace_id: UUID, data: PipelineInput, db: Session = db_dep, principal=write):
    pipeline = Pipeline(workspace_id=workspace_id, name=data.name, workflow=data.workflow.model_dump())
    db.add(pipeline)
    return save(db, pipeline, workspace_id, data, principal, "pipeline.created")


@router.get("/pipelines/{pipeline_id}")
def detail(workspace_id: UUID, pipeline_id: UUID, db: Session = db_dep, _principal=read):
    return pipeline_view(scoped(db, Pipeline, workspace_id, pipeline_id))


@router.put("/pipelines/{pipeline_id}")
def update(workspace_id: UUID, pipeline_id: UUID, data: PipelineInput, db: Session = db_dep, principal=write):
    pipeline = scoped(db, Pipeline, workspace_id, pipeline_id, lock=True)
    return save(db, pipeline, workspace_id, data, principal, "pipeline.updated")


@router.delete("/pipelines/{pipeline_id}")
def delete(workspace_id: UUID, pipeline_id: UUID, db: Session = db_dep, principal=write):
    pipeline = scoped(db, Pipeline, workspace_id, pipeline_id, lock=True)
    audit(db, workspace_id, principal, "pipeline.deleted", pipeline.id)
    db.delete(pipeline)
    db.commit()
    return {"deleted": True}


@router.post("/pipelines/{pipeline_id}/runs", status_code=202)
def run(workspace_id: UUID, pipeline_id: UUID, tasks: BackgroundTasks, db: Session = db_dep, principal=execute):
    pipeline = scoped(db, Pipeline, workspace_id, pipeline_id)
    validate_graph(Workflow.model_validate(pipeline.workflow), db, workspace_id)
    result = enqueue(db, pipeline, "api" if principal.api_key else "manual")
    audit(db, workspace_id, principal, "pipeline.run_requested", result.id)
    db.commit()
    tasks.add_task(jobs.dispatch, result.job_id)
    return run_view(result)


@router.get("/runs")
def runs(
    workspace_id: UUID, status: str | None = None, pipeline_id: UUID | None = None,
    search: Annotated[str, Query(max_length=120)] = "",
    page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = db_dep, _principal=read,
):
    query = select(PipelineRun).join(ProcessingJob).options(joinedload(PipelineRun.job)).where(
        PipelineRun.workspace_id == workspace_id,
    )
    if status:
        query = query.where(ProcessingJob.status == status)
    if pipeline_id:
        query = query.where(PipelineRun.pipeline_id == pipeline_id)
    if search:
        query = query.where(literal_contains(PipelineRun.pipeline_name, search))
    return paginate(db, query.order_by(PipelineRun.created_at.desc(), PipelineRun.id), page, limit, transform=run_view)


@router.get("/runs/{run_id}")
def run_detail(workspace_id: UUID, run_id: UUID, db: Session = db_dep, _principal=read):
    return run_view(scoped(db, PipelineRun, workspace_id, run_id), detailed=True)
