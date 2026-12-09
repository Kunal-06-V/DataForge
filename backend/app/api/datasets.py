import logging
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import access, audit, db_dep, scoped
from app.engines.tabular import read_table
from app.models import Dataset, QualityReport, TransformationLog
from app.services import jobs, storage
from app.services.datasets import dataset_view, ready
from app.services.queries import literal_contains, paginate

router = APIRouter(prefix="/workspaces/{workspace_id}/datasets", tags=["Datasets"])
read = access()
write = access("Data Engineer", "datasets:write")
process = access("Analyst", "jobs:write")
logger = logging.getLogger(__name__)
media_types = {
    "csv": "text/csv", "json": "application/json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def attachment(key: str, filename: str, format: str):
    return StreamingResponse(storage.chunks(key), media_type=media_types.get(format, "application/pdf" if format == "pdf" else "application/octet-stream"),
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"})


def temporary_download(key: str, filename: str):
    if not settings().s3_bucket:
        raise HTTPException(409, "Use the authenticated download endpoint for local file storage")
    try:
        metadata = storage.object_metadata(key)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Stored file not found") from exc
    expires_in = 120
    return JSONResponse({
        "url": storage.download_url(key, filename, expires_in),
        "expires_in": expires_in, "size_bytes": metadata["size_bytes"],
    }, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("")
def list_datasets(
    workspace_id: UUID, search: Annotated[str, Query(max_length=120)] = "",
    format: Literal["csv", "json", "xlsx"] | None = None,
    status: Literal["pending", "ready", "failed", "cancelled"] | None = None,
    sort: Literal["newest", "oldest", "name", "records"] = "newest",
    page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = db_dep, _principal=read,
):
    query = select(Dataset).where(Dataset.workspace_id == workspace_id)
    if search:
        query = query.where(literal_contains(Dataset.name, search))
    if format:
        query = query.where(Dataset.format == format)
    if status:
        query = query.where(Dataset.status == status)
    order = {"newest": Dataset.created_at.desc(), "oldest": Dataset.created_at,
             "name": Dataset.name, "records": Dataset.record_count.desc()}[sort]
    return paginate(db, query.order_by(order, Dataset.id), page, limit, transform=dataset_view)


@router.post("", status_code=202)
def upload(
    workspace_id: UUID, tasks: BackgroundTasks, file: Annotated[UploadFile, File()],
    name: Annotated[str | None, Form(max_length=160)] = None, db: Session = db_dep, principal=write,
):
    original = (file.filename or "").replace("\\", "/").split("/")[-1]
    filename = "".join(char for char in original if char.isprintable())[-200:]
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in media_types:
        raise HTTPException(415, "Upload a CSV, XLSX, or JSON file")
    size = 0
    limit = settings().max_upload_mb * 1024**2
    key = storage.key_for(extension)
    with TemporaryDirectory(prefix="dataforge-upload-") as temporary:
        path = Path(temporary) / key
        with path.open("wb") as output:
            while block := file.file.read(1024**2):
                size += len(block)
                if size > limit:
                    raise HTTPException(413, "File exceeds the configured size limit")
                output.write(block)
        if not size:
            raise HTTPException(422, "File is empty")
        storage.put(key, path)
    try:
        dataset = Dataset(
            workspace_id=workspace_id, name=(name or "").strip() or Path(filename).stem[:160],
            filename=filename, format=extension, storage_key=key, size_bytes=size,
        )
        db.add(dataset)
        db.flush()
        job = jobs.submit(db, workspace_id, "ingest", f"Inspect {dataset.name}", {"dataset_id": str(dataset.id)})
        audit(db, workspace_id, principal, "dataset.uploaded", dataset.id, format=extension, bytes=size)
        db.commit()
    except Exception:
        try:
            storage.delete(key)
        except Exception:
            logger.warning("Unable to remove failed upload")
        raise
    tasks.add_task(jobs.dispatch, job.id)
    return {"dataset": dataset_view(dataset), "job": jobs.job_view(job)}


@router.get("/{dataset_id}")
def detail(workspace_id: UUID, dataset_id: UUID, db: Session = db_dep, _principal=read):
    return dataset_view(scoped(db, Dataset, workspace_id, dataset_id), detailed=True)


@router.get("/{dataset_id}/preview")
def preview(
    workspace_id: UUID, dataset_id: UUID, offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25, db: Session = db_dep, _principal=read,
):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    with storage.local_blob(item.storage_key) as path, read_table(path, item.format) as (_, rows):
        records = list(islice(rows, offset, offset + limit))
    return {"columns": [column.name for column in item.columns], "rows": records, "total": item.record_count}


@router.get("/{dataset_id}/download")
def download(workspace_id: UUID, dataset_id: UUID, db: Session = db_dep, _principal=read):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    return attachment(item.storage_key, item.filename, item.format)


@router.get("/{dataset_id}/download-link")
def signed_download(workspace_id: UUID, dataset_id: UUID, db: Session = db_dep, _principal=read):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    return temporary_download(item.storage_key, item.filename)


@router.get("/{dataset_id}/history")
def history(workspace_id: UUID, dataset_id: UUID, db: Session = db_dep, _principal=read):
    item = scoped(db, Dataset, workspace_id, dataset_id)
    root = item.root_id or item.id
    versions = list(db.scalars(select(Dataset).where(
        Dataset.workspace_id == workspace_id, or_(Dataset.id == root, Dataset.root_id == root)
    ).order_by(Dataset.created_at.desc()).limit(200)))
    logs = db.scalars(select(TransformationLog).where(
        TransformationLog.workspace_id == workspace_id, TransformationLog.output_id.in_([v.id for v in versions]),
    ))
    operations = {log.output_id: {"operation": log.operation, "config": log.config} for log in logs}
    return [{**dataset_view(version), **operations.get(version.id, {})} for version in versions]


@router.post("/{dataset_id}/restore", status_code=202)
def restore(
    workspace_id: UUID, dataset_id: UUID, tasks: BackgroundTasks,
    db: Session = db_dep, principal=process,
):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    job = jobs.submit(db, workspace_id, "restore", f"Restore {item.name}", {"dataset_id": str(item.id)})
    audit(db, workspace_id, principal, "dataset.restore_requested", item.id)
    db.commit()
    tasks.add_task(jobs.dispatch, job.id)
    return jobs.job_view(job)


@router.delete("/{dataset_id}")
def delete(
    workspace_id: UUID, dataset_id: UUID, tasks: BackgroundTasks, db: Session = db_dep, principal=write,
):
    item = scoped(db, Dataset, workspace_id, dataset_id, lock=True)
    if item.status == "pending":
        raise HTTPException(409, "Cancel ingestion before deleting this dataset")
    keys = [item.storage_key, *db.scalars(select(QualityReport.errors_key).where(
        QualityReport.workspace_id == workspace_id, QualityReport.dataset_id == dataset_id,
        QualityReport.errors_key.is_not(None),
    ))]
    audit(db, workspace_id, principal, "dataset.deleted", dataset_id)
    db.delete(item)
    db.commit()
    for key in keys:
        tasks.add_task(clean_blob, key)
    return {"deleted": True}


def clean_blob(key):
    try:
        storage.delete(key)
    except Exception:
        logger.warning("Unable to remove deleted dataset object")
