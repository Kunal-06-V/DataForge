import csv
import io
from contextlib import closing
import json
from itertools import islice
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import access, audit, db_dep, scoped
from app.engines.operations import Operation, cleaning, operation_config, transformation
from app.engines.tabular import DataError, csv_cell, read_table, noop, write_json
from app.engines.validation import Rule, check_config
from app.models import Dataset, QualityReport, ValidationResult, ValidationRule
from app.schemas import Input, Name
from app.services import jobs, storage
from app.services.datasets import ready
from app.services.processing import configured_rules, sequence
from app.services.queries import paginate

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Data processing"])
read = access()
write = access("Analyst", "jobs:write")
error_fields = ("row", "column", "value", "rule", "severity", "message")


class ProcessInput(Input):
    name: Name
    mode: Literal["cleaning", "transformation"]
    operations: Annotated[list[Operation], Field(min_length=1, max_length=20)]


def rule_view(item):
    return jobs.fields(item, "id column kind severity config created_at updated_at")


def dataset_rules(db, workspace_id, dataset_id):
    return select(ValidationRule).where(
        ValidationRule.workspace_id == workspace_id, ValidationRule.dataset_id == dataset_id,
    )


@router.get("/datasets/{dataset_id}/rules")
def rules(workspace_id: UUID, dataset_id: UUID, db: Session = db_dep, _principal=read):
    scoped(db, Dataset, workspace_id, dataset_id)
    return [rule_view(item) for item in db.scalars(dataset_rules(db, workspace_id, dataset_id)
                                                   .order_by(ValidationRule.created_at))]


@router.post("/datasets/{dataset_id}/rules", status_code=201)
def add_rule(workspace_id: UUID, dataset_id: UUID, data: Rule, db: Session = db_dep, principal=write):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id, lock=True))
    check_config(data, [column.name for column in item.columns])
    count = db.scalar(select(func.count()).select_from(dataset_rules(db, workspace_id, dataset_id).subquery()))
    if count >= 100:
        raise HTTPException(422, "A dataset may have up to 100 validation rules")
    rule = ValidationRule(workspace_id=workspace_id, dataset_id=dataset_id, **data.model_dump())
    db.add(rule)
    db.flush()
    audit(db, workspace_id, principal, "validation.rule_created", rule.id)
    db.commit()
    return rule_view(rule)


@router.put("/datasets/{dataset_id}/rules/{rule_id}")
def update_rule(
    workspace_id: UUID, dataset_id: UUID, rule_id: UUID, data: Rule, db: Session = db_dep, principal=write,
):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    rule = scoped(db, ValidationRule, workspace_id, rule_id, lock=True)
    if rule.dataset_id != dataset_id:
        raise HTTPException(404, "Rule not found")
    check_config(data, [column.name for column in item.columns])
    for key, value in data.model_dump().items():
        setattr(rule, key, value)
    audit(db, workspace_id, principal, "validation.rule_updated", rule.id)
    db.commit()
    return rule_view(rule)


@router.delete("/datasets/{dataset_id}/rules/{rule_id}")
def remove_rule(workspace_id: UUID, dataset_id: UUID, rule_id: UUID, db: Session = db_dep, principal=write):
    rule = scoped(db, ValidationRule, workspace_id, rule_id, lock=True)
    if rule.dataset_id != dataset_id:
        raise HTTPException(404, "Rule not found")
    db.delete(rule)
    audit(db, workspace_id, principal, "validation.rule_deleted", rule.id)
    db.commit()
    return {"deleted": True}


@router.post("/datasets/{dataset_id}/validate", status_code=202)
def validate(workspace_id: UUID, dataset_id: UUID, tasks: BackgroundTasks, db: Session = db_dep, principal=write):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    payload = {
        "dataset_id": str(item.id),
        "rules": [rule.model_dump() for rule in configured_rules(db, workspace_id, item.id)],
    }
    job = jobs.submit(db, workspace_id, "validate", f"Validate {item.name}", payload)
    audit(db, workspace_id, principal, "validation.requested", item.id)
    db.commit()
    tasks.add_task(jobs.dispatch, job.id)
    return jobs.job_view(job)


def check_operations(db, workspace_id, dataset, data):
    supported = cleaning if data.mode == "cleaning" else transformation
    for index, operation in enumerate(data.operations):
        if operation.type not in supported:
            raise DataError("Operation is unavailable in this studio")
        operation_config(operation, [c.name for c in dataset.columns] if not index else None)
        if operation.type == "join":
            right = ready(scoped(db, Dataset, workspace_id, UUID(operation.config["dataset_id"])))
            if operation.config["right_on"] not in {column.name for column in right.columns}:
                raise DataError("Join key is missing from the right dataset")


@router.post("/datasets/{dataset_id}/process/preview")
def preview(workspace_id: UUID, dataset_id: UUID, data: ProcessInput, db: Session = db_dep, _principal=write):
    item = ready(scoped(db, Dataset, workspace_id, dataset_id))
    check_operations(db, workspace_id, item, data)
    if any(operation.type == "join" for operation in data.operations):
        raise HTTPException(422, "Join previews are unavailable. Run the join as a background job.")
    with TemporaryDirectory(prefix="dataforge-preview-") as directory:
        directory = Path(directory)
        sample = directory / "input.json"
        with storage.local_blob(item.storage_key) as path, read_table(path, item.format) as (_, rows):
            before = list(islice(rows, 25))
        columns = [column.name for column in item.columns]
        write_json(sample, before, noop)
        output, _ = sequence(db, workspace_id, sample, "json", columns, data.operations, directory, noop)
        with read_table(output, "json") as (_, rows):
            after = list(islice(rows, 25))
    return {"before": before, "after": after, "sample_size": len(before)}


@router.post("/datasets/{dataset_id}/process", status_code=202)
def apply(workspace_id: UUID, dataset_id: UUID, data: ProcessInput, tasks: BackgroundTasks, db: Session = db_dep, principal=write):
    dataset = ready(scoped(db, Dataset, workspace_id, dataset_id))
    check_operations(db, workspace_id, dataset, data)
    job = jobs.submit(db, workspace_id, "process", data.name, {"dataset_id": str(dataset_id), **data.model_dump()})
    audit(db, workspace_id, principal, f"{data.mode}.requested", dataset_id)
    db.commit()
    tasks.add_task(jobs.dispatch, job.id)
    return jobs.job_view(job)


def report_view(report):
    return jobs.fields(report, "id dataset_id job_id score metrics created_at")


@router.get("/quality")
def quality(
    workspace_id: UUID, dataset_id: UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1, limit: Annotated[int, Query(ge=1, le=100)] = 25,
    db: Session = db_dep, _principal=read,
):
    query = select(QualityReport).where(QualityReport.workspace_id == workspace_id)
    if dataset_id:
        scoped(db, Dataset, workspace_id, dataset_id)
        query = query.where(QualityReport.dataset_id == dataset_id)
    return paginate(db, query.order_by(QualityReport.created_at.desc(), QualityReport.id),
                    page, limit, transform=report_view)


@router.get("/quality/{report_id}")
def report_detail(workspace_id: UUID, report_id: UUID, db: Session = db_dep, _principal=read):
    report = scoped(db, QualityReport, workspace_id, report_id)
    dataset = scoped(db, Dataset, workspace_id, report.dataset_id)
    issues = [jobs.fields(issue, "column kind severity affected_records") for issue in db.scalars(
        select(ValidationResult).where(ValidationResult.report_id == report.id)
        .order_by(ValidationResult.affected_records.desc())
    )]
    return {
        **report_view(report), "dataset_name": dataset.name, "issues": issues,
        "columns": [jobs.fields(column, "name data_type missing_count distinct_count") for column in dataset.columns],
    }


def error_records(report):
    if report.errors_key:
        with storage.open_blob(report.errors_key) as stream:
            for line in stream.iter_lines() if hasattr(stream, "iter_lines") else stream:
                yield json.loads(line)


@router.get("/quality/{report_id}/errors")
def errors(
    workspace_id: UUID, report_id: UUID, offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25, db: Session = db_dep, _principal=read,
):
    report = scoped(db, QualityReport, workspace_id, report_id)
    with closing(error_records(report)) as records:
        items = list(islice(records, offset, offset + limit))
    return {"items": items, "total": report.metrics.get("failure_count", 0)}


@router.get("/quality/{report_id}/errors.csv")
def export_errors(workspace_id: UUID, report_id: UUID, db: Session = db_dep, _principal=read):
    report = scoped(db, QualityReport, workspace_id, report_id)

    def stream():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(error_fields)
        yield buffer.getvalue()
        for row in error_records(report):
            buffer.seek(0)
            buffer.truncate(0)
            writer.writerow([csv_cell(row[key]) for key in error_fields])
            yield buffer.getvalue()
    return StreamingResponse(stream(), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="validation-errors.csv"'})
