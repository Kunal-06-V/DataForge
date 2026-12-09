from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

from app.engines.operations import Operation, transform
from app.engines.tabular import profile, read_table, write_json
from app.engines.validation import Rule, evaluate
from app.models import QualityReport, TransformationLog, ValidationResult, ValidationRule
from app.services import storage
from app.services.datasets import job_dataset, version


def configured_rules(db, workspace_id, dataset_id):
    return [Rule(
        column=item.column, kind=item.kind, severity=item.severity, config=item.config,
    ) for item in db.scalars(select(ValidationRule).where(
        ValidationRule.workspace_id == workspace_id, ValidationRule.dataset_id == dataset_id
    ).order_by(ValidationRule.created_at, ValidationRule.id))]


def quality_score(metrics):
    values = [
        metrics.get(name) for name in ("completeness", "validity", "uniqueness", "consistency", "accuracy")
    ]
    available = [value for value in values if value is not None]
    return round(sum(available) / len(available), 2) if available else None


def persist_validation(db, ctx, dataset, path, format, columns, rules):
    errors = ctx.directory / f"{dataset.id}-errors.ndjson"
    with read_table(path, format) as (_, rows):
        result, counts = evaluate(rows, rules, columns, errors, ctx.check)
    metrics = {**dataset.profile, **result}
    key = storage.key_for("ndjson") if errors.stat().st_size else None
    if key:
        ctx.publish(key, errors)
    report = QualityReport(
        workspace_id=ctx.workspace_id, dataset_id=dataset.id, job_id=ctx.id,
        score=quality_score(metrics), metrics=metrics, errors_key=key,
    )
    db.add(report)
    db.flush()
    db.add_all([ValidationResult(
        workspace_id=ctx.workspace_id, report_id=report.id, column=column,
        kind=kind, severity=severity, affected_records=affected,
    ) for (column, kind, severity), affected in counts.items()])
    return report


def dataset_lookup(db, workspace_id):
    @contextmanager
    def lookup(dataset_id):
        item = job_dataset(db, workspace_id, dataset_id)
        with storage.local_blob(item.storage_key) as path, read_table(path, item.format) as (_, rows):
            yield [column.name for column in item.columns], rows
    return lookup


def sequence(db, workspace_id, source, initial_format, initial_columns, operations, directory: Path, check):
    current, format, columns = source, initial_format, initial_columns
    lookup = dataset_lookup(db, workspace_id)
    count = 0
    for index, operation in enumerate(operations):
        target = directory / f"processed-{index}.json"
        with read_table(current, format) as (_, rows):
            count = write_json(target, transform(rows, columns, operation, check, lookup), check)
        if index:
            current.unlink()
        current, format = target, "json"
        if index + 1 < len(operations):
            _, schema, _ = profile(target, format, check)
            columns = [column["name"] for column in schema]
    return current, count


def run_processing(db, ctx, kind, payload):
    dataset = job_dataset(db, ctx.workspace_id, payload["dataset_id"])
    columns = [column.name for column in dataset.columns]
    with storage.local_blob(dataset.storage_key) as source:
        if kind == "validate":
            rules = [Rule.model_validate(rule) for rule in payload["rules"]]
            report = persist_validation(db, ctx, dataset, source, dataset.format, columns, rules)
            return {"report_id": str(report.id), "dataset_id": str(dataset.id)}, dataset.record_count
        if kind == "restore":
            output = version(db, ctx, dataset, source, f"{dataset.name[:145]} · restored", format=dataset.format)
        else:
            operations = [Operation.model_validate(operation) for operation in payload["operations"]]
            path, _ = sequence(db, ctx.workspace_id, source, dataset.format, columns, operations, ctx.directory, ctx.check)
            output = version(db, ctx, dataset, path, payload["name"])
    db.add(TransformationLog(
        workspace_id=ctx.workspace_id, input_id=dataset.id, output_id=output.id,
        job_id=ctx.id, operation=kind if kind == "restore" else payload["mode"],
        config={"operations": payload.get("operations", [])},
    ))
    return {"dataset_id": str(output.id)}, output.record_count
