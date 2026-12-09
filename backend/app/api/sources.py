from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import access, audit, db_dep, decrypt, scoped
from app.models import DataSource
from app.services import jobs
from app.services.sources import SourceInput, configuration, verify

router = APIRouter(prefix="/workspaces/{workspace_id}/sources", tags=["Data sources"])
read = access(scope=None)
write = access("Data Engineer", scope=None)


def view(source):
    return jobs.fields(source, "id name kind public_config last_sync_at created_at updated_at")


@router.get("")
def list_sources(workspace_id: UUID, db: Session = db_dep, _principal=read):
    return [view(source) for source in db.scalars(select(DataSource).where(
        DataSource.workspace_id == workspace_id,
    ).order_by(DataSource.created_at.desc()).limit(200))]


@router.post("", status_code=201)
def create(workspace_id: UUID, data: SourceInput, db: Session = db_dep, principal=write):
    public, encrypted = configuration(data.kind, data.config)
    source = DataSource(
        workspace_id=workspace_id, name=data.name, kind=data.kind,
        public_config=public, encrypted_config=encrypted,
    )
    db.add(source)
    db.flush()
    audit(db, workspace_id, principal, "source.created", source.id, kind=source.kind)
    db.commit()
    return view(source)


@router.post("/test")
def test_configuration(workspace_id: UUID, data: SourceInput, _principal=write):
    sample = verify(data.kind, data.config)
    return {"connected": True, "sample_records": sample}


@router.post("/{source_id}/test")
def test_source(workspace_id: UUID, source_id: UUID, db: Session = db_dep, _principal=write):
    source = scoped(db, DataSource, workspace_id, source_id)
    return {"connected": True, "sample_records": verify(source.kind, decrypt(source.encrypted_config))}


@router.post("/{source_id}/sync", status_code=202)
def sync(workspace_id: UUID, source_id: UUID, tasks: BackgroundTasks, db: Session = db_dep, principal=write):
    source = scoped(db, DataSource, workspace_id, source_id)
    job = jobs.submit(db, workspace_id, "source", f"Sync {source.name}", {"source_id": str(source.id)})
    audit(db, workspace_id, principal, "source.sync_requested", source.id)
    db.commit()
    tasks.add_task(jobs.dispatch, job.id)
    return jobs.job_view(job)


@router.delete("/{source_id}")
def delete(workspace_id: UUID, source_id: UUID, db: Session = db_dep, principal=write):
    source = scoped(db, DataSource, workspace_id, source_id, lock=True)
    audit(db, workspace_id, principal, "source.deleted", source.id)
    db.delete(source)
    db.commit()
    return {"deleted": True}
