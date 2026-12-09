from collections import defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from croniter import croniter
from pydantic import Field, ValidationError
from sqlalchemy import select

from app.core.db import now, session
from app.engines.operations import Operation, cleaning, operation_config, transformation
from app.engines.tabular import DataError, profile, read_table
from app.engines.validation import Rule, check_config, evaluate
from app.models import DataSource, Dataset, Pipeline, PipelineRun, PipelineRunStep, PipelineStep, TransformationLog
from app.schemas import Input, Name
from app.services import jobs, storage
from app.services.datasets import job_dataset, version
from app.services.processing import configured_rules, persist_validation, sequence

Kind = Literal["source", "validation", "cleaning", "transformation", "aggregation", "destination"]
NodeID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


class Node(Input):
    id: NodeID
    type: Kind
    config: dict = Field(default_factory=dict)
    x: float = Field(default=0, ge=-100000, le=100000)
    y: float = Field(default=0, ge=-100000, le=100000)


class Edge(Input):
    source: NodeID
    target: NodeID


class Workflow(Input):
    nodes: Annotated[list[Node], Field(min_length=2, max_length=40)]
    edges: Annotated[list[Edge], Field(min_length=1, max_length=60)]


class PipelineInput(Input):
    name: Name
    description: str = Field(default="", max_length=2000)
    workflow: Workflow
    schedule: str | None = Field(default=None, max_length=120)


def next_run(expression, after):
    if not expression:
        return None
    from datetime import datetime

    if len(expression.split()) != 5 or not croniter.is_valid(expression):
        raise DataError("Use a five-field UTC cron schedule")
    try:
        return croniter(expression, after).get_next(datetime)
    except (ValueError, OverflowError) as exc:
        raise DataError("Schedule does not match a supported date") from exc


def referenced(db, model, workspace_id, identifier, label):
    try:
        identifier = UUID(str(identifier))
    except ValueError as exc:
        raise DataError(f"Select a valid {label}") from exc
    query = select(model).where(model.id == identifier, model.workspace_id == workspace_id)
    if model is Dataset:
        query = query.where(Dataset.status == "ready")
    item = db.scalar(query)
    if item is None:
        raise DataError(f"The {label} is unavailable in this workspace")
    return item


def ops(node):
    raw = node.config.get("operations")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise DataError(f"Configure between 1 and 20 operations for {node.type}")
    supported = cleaning if node.type == "cleaning" else transformation
    if node.type == "aggregation":
        supported = {"group"}
    parsed = []
    for operation in raw:
        try:
            item = Operation.model_validate(operation)
        except ValidationError as exc:
            raise DataError("Invalid processing operation") from exc
        if item.type not in supported:
            raise DataError(f"{item.type} is unavailable in a {node.type} node")
        operation_config(item)
        parsed.append(item)
    return parsed


def node_rules(node):
    config = node.config
    raw = config.get("rules", [])
    if not isinstance(raw, list) or len(raw) > 100:
        raise DataError("Configure up to 100 validation rules")
    if "reject_errors" in config and type(config["reject_errors"]) is not bool:
        raise DataError("reject_errors must be true or false")
    try:
        rules = [Rule.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise DataError("Invalid validation rule in pipeline") from exc
    for rule in rules:
        check_config(rule)
    return rules


def destination_name(node):
    name = node.config.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise DataError("A destination requires a dataset name")
    if node.config.get("type", "workspace") != "workspace":
        raise DataError("Destination must be a versioned workspace dataset")
    return name.strip()


def validate_graph(workflow, db=None, workspace_id=None):
    nodes = {node.id: node for node in workflow.nodes}
    if len(nodes) != len(workflow.nodes):
        raise DataError("Workflow node IDs must be unique")
    parents, children = defaultdict(set), defaultdict(set)
    for edge in workflow.edges:
        if edge.source not in nodes or edge.target not in nodes:
            raise DataError("A connection refers to a missing node")
        if edge.source in parents[edge.target]:
            raise DataError("Duplicate workflow connection")
        parents[edge.target].add(edge.source)
        children[edge.source].add(edge.target)
    try:
        order = list(TopologicalSorter({key: tuple(sorted(parents[key])) for key in nodes}).static_order())
    except CycleError as exc:
        raise DataError("Workflow contains a circular dependency") from exc
    if not any(node.type == "source" for node in nodes.values()):
        raise DataError("A source node is required")
    if not any(node.type == "destination" for node in nodes.values()):
        raise DataError("A destination node is required")
    for key in order:
        node = nodes[key]
        if node.type == "source":
            if parents[key] or not children[key]:
                raise DataError("Sources require an outgoing connection and accept no incoming connections")
            dataset, source = node.config.get("dataset_id"), node.config.get("source_id")
            if bool(dataset) == bool(source):
                raise DataError("Select one dataset or connected data source per source node")
            if db is not None:
                referenced(db, Dataset if dataset else DataSource, workspace_id, dataset or source, "source")
        else:
            if len(parents[key]) != 1:
                raise DataError(f"{node.type.title()} nodes require one incoming connection")
            if node.type == "destination":
                if children[key]:
                    raise DataError("Destinations terminate a workflow branch")
                destination_name(node)
            else:
                if not children[key]:
                    raise DataError("Connect every processing node to a destination")
                if node.type == "validation":
                    node_rules(node)
                else:
                    for operation in ops(node):
                        if db is not None and operation.type == "join":
                            referenced(db, Dataset, workspace_id, operation.config["dataset_id"], "join dataset")
    return nodes, order, {key: next(iter(value)) for key, value in parents.items() if value}


def pipeline_view(item):
    return jobs.fields(item, "id name description workflow schedule next_run_at created_at updated_at")


def set_pipeline(db, item, data, workspace_id):
    nodes, order, _ = validate_graph(data.workflow, db, workspace_id)
    schedule = data.schedule.strip() if data.schedule else None
    item.name, item.description = data.name, data.description
    item.workflow = data.workflow.model_dump()
    item.schedule, item.next_run_at = schedule, next_run(schedule, now())
    item.steps.clear()
    db.flush()
    item.steps = [PipelineStep(
        node_id=key, kind=nodes[key].type, config=nodes[key].config, position=index,
    ) for index, key in enumerate(order)]


def enqueue(db, pipeline, trigger, *, snapshot=None, workspace_id=None, name=None):
    workflow = Workflow.model_validate(snapshot if snapshot is not None else pipeline.workflow)
    nodes, order, _ = validate_graph(workflow)
    workspace_id = workspace_id or pipeline.workspace_id
    name = name or pipeline.name
    job = jobs.submit(db, workspace_id, "pipeline", name, {})
    run = PipelineRun(
        workspace_id=workspace_id, pipeline_id=pipeline.id if pipeline else None,
        job_id=job.id, pipeline_name=name, workflow=workflow.model_dump(), trigger=trigger,
        steps=[PipelineRunStep(node_id=key, kind=nodes[key].type, position=index)
               for index, key in enumerate(order)],
    )
    db.add(run)
    db.flush()
    job.payload = {"run_id": str(run.id)}
    return run


def run_view(run, detailed=False):
    result = {
        **jobs.job_view(run.job), "id": run.id, "job_id": run.job_id, "pipeline_id": run.pipeline_id,
        "pipeline_name": run.pipeline_name, "trigger": run.trigger,
    }
    if detailed:
        result["steps"] = [jobs.fields(step, "node_id kind position status records started_at completed_at message")
                           for step in run.steps]
    return result


def log_step(run_id, node_id, status, records=0, message=None):
    with session() as db:
        step = db.scalar(select(PipelineRunStep).where(
            PipelineRunStep.run_id == run_id, PipelineRunStep.node_id == node_id
        ).with_for_update())
        step.status, step.records, step.message = status, records, message
        if status == "running":
            step.started_at = now()
        else:
            step.completed_at = now()
        db.commit()


@dataclass
class Artifact:
    path: Path
    format: str
    columns: list[str]
    records: int
    parent: Dataset | None
    source_id: UUID | None = None
    original: bool = False


def execute_pipeline(db, ctx, payload):
    run = db.get(PipelineRun, UUID(payload["run_id"]))
    if not run or run.workspace_id != ctx.workspace_id:
        raise DataError("Pipeline run is unavailable")
    nodes, order, parents = validate_graph(Workflow.model_validate(run.workflow))
    artifacts, destinations, validations, outputs = {}, [], [], []
    with ExitStack() as stack:
        for position, key in enumerate(order):
            ctx.progress(5 + 80 * position / len(order))
            node = nodes[key]
            log_step(run.id, key, "running")
            source = artifacts.get(parents.get(key))
            if node.type == "source":
                if dataset_id := node.config.get("dataset_id"):
                    data = job_dataset(db, ctx.workspace_id, dataset_id)
                    path = stack.enter_context(storage.local_blob(data.storage_key))
                    source = Artifact(path, data.format, [c.name for c in data.columns], data.record_count,
                                      data, data.source_id, True)
                else:
                    from app.services.sources import fetch
                    connection = referenced(db, DataSource, ctx.workspace_id, node.config["source_id"], "data source")
                    path = ctx.directory / f"{position}-source.json"
                    fetch(connection, path, ctx.check)
                    total, schema, _ = profile(path, "json", ctx.check)
                    source = Artifact(path, "json", [c["name"] for c in schema], total, None, connection.id)
                message = "Source loaded"
            elif node.type == "destination":
                destinations.append((key, node, source))
                continue
            elif node.type == "validation":
                rules = node_rules(node)
                if not rules and source.parent:
                    rules = configured_rules(db, ctx.workspace_id, source.parent.id)
                file = ctx.directory / f"{position}-validation.ndjson"
                with read_table(source.path, source.format) as (_, rows):
                    metrics, _ = evaluate(rows, rules, source.columns, file, ctx.check)
                if source.original:
                    validations.append((source, rules))
                if metrics["invalid_records"] and node.config.get("reject_errors", True):
                    raise DataError(f"Validation rejected {metrics['invalid_records']} records")
                message = f"{metrics['invalid_records']} invalid records; {metrics['warning_count']} warnings"
            else:
                folder = ctx.directory / str(position)
                folder.mkdir()
                path, count = sequence(
                    db, ctx.workspace_id, source.path, source.format, source.columns, ops(node), folder, ctx.check,
                )
                _, schema, _ = profile(path, "json", ctx.check)
                source = Artifact(path, "json", [c["name"] for c in schema], count, source.parent, source.source_id)
                message = "Processing complete"
            artifacts[key] = source
            log_step(run.id, key, "success", source.records, message)
        for source, rules in validations:
            persist_validation(db, ctx, source.parent, source.path, source.format, source.columns, rules)
        for key, node, source in destinations:
            result = version(db, ctx, source.parent, source.path, destination_name(node),
                             format=source.format, source_id=source.source_id)
            db.add(TransformationLog(
                workspace_id=ctx.workspace_id, input_id=source.parent.id if source.parent else None,
                output_id=result.id, job_id=ctx.id, operation="pipeline", config={"run_id": str(run.id)},
            ))
            step = db.scalar(select(PipelineRunStep).where(
                PipelineRunStep.run_id == run.id, PipelineRunStep.node_id == key
            ))
            step.status, step.records, step.completed_at = "success", result.record_count, now()
            step.message = "Workspace dataset created"
            outputs.append(result)
    return {"run_id": str(run.id), "dataset_ids": [str(item.id) for item in outputs]}, sum(item.record_count for item in outputs)


def schedule_due():
    timestamp = now()
    with session() as db:
        pending = list(db.scalars(select(Pipeline).where(
            Pipeline.next_run_at <= timestamp
        ).order_by(Pipeline.next_run_at).limit(50).with_for_update(skip_locked=True)))
        job_ids = []
        for pipeline in pending:
            run = enqueue(db, pipeline, "scheduled")
            job_ids.append(run.job_id)
            pipeline.next_run_at = next_run(pipeline.schedule, timestamp)
        db.commit()
    for job_id in job_ids:
        jobs.dispatch(job_id)
