from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.tabular import profile
from app.models import Dataset, DatasetColumn
from app.services import storage


def dataset_view(item: Dataset, *, detailed=False) -> dict:
    result = {name: getattr(item, name) for name in (
        "id", "name", "filename", "format", "source_id", "parent_id", "root_id", "status",
        "record_count", "column_count", "size_bytes", "profile", "error", "created_at", "updated_at",
    )}
    if detailed:
        result["columns"] = [{name: getattr(column, name) for name in (
            "name", "data_type", "position", "missing_count", "distinct_count",
        )} for column in item.columns]
    return result


def ready(item: Dataset) -> Dataset:
    if item.status != "ready":
        raise HTTPException(409, "Processing requires a ready dataset")
    return item


def job_dataset(db: Session, workspace_id: UUID, dataset_id: str) -> Dataset:
    from app.engines.tabular import DataError

    item = db.scalar(select(Dataset).where(
        Dataset.workspace_id == workspace_id, Dataset.id == UUID(dataset_id), Dataset.status == "ready",
    ))
    if item is None:
        raise DataError("A required dataset is missing or unavailable")
    return item


def fill_profile(item: Dataset, path: Path, check) -> None:
    count, columns, metrics = profile(path, item.format, check)
    item.record_count = count
    item.column_count = len(columns)
    item.profile = metrics
    item.columns = [DatasetColumn(**column) for column in columns]
    item.status = "ready"
    item.error = None


def version(db, ctx, parent, path, name, *, format="json", source_id=None):
    filename = f"{name[:150]}.{format}"
    item = Dataset(
        workspace_id=ctx.workspace_id, name=name, filename=filename, format=format,
        parent_id=parent.id if parent else None,
        root_id=(parent.root_id or parent.id) if parent else None,
        source_id=source_id or (parent.source_id if parent else None),
        storage_key=storage.key_for(format), size_bytes=path.stat().st_size,
    )
    fill_profile(item, path, ctx.check)
    ctx.publish(item.storage_key, path)
    db.add(item)
    db.flush()
    return item
