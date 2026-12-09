from datetime import timedelta
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from app.core.db import aware, now
from app.engines.tabular import csv_cell
from app.models import Dataset, PipelineRun, ProcessingJob, QualityReport, Report
from app.schemas import Input, Name
from app.services import storage

titles = {
    "quality": "Dataset quality report",
    "performance": "Pipeline performance report",
    "errors": "Processing error summary",
}
export_limit = 5000


class ReportInput(Input):
    name: Name
    kind: Literal["quality", "performance", "errors"]
    format: Literal["csv", "xlsx", "pdf"]
    days: int = Field(default=30, ge=1, le=365)


def duration(job):
    return round((aware(job.completed_at) - aware(job.started_at)).total_seconds(), 2) if (
        job.started_at and job.completed_at
    ) else None


def data_rows(db, workspace_id, kind, days, limit=export_limit):
    since = now() - timedelta(days=days)
    if kind == "quality":
        headers = ["Dataset", "Quality score", "Completeness", "Validity", "Uniqueness",
                   "Consistency", "Invalid records", "Date"]
        rows = db.execute(select(QualityReport, Dataset.name).join(Dataset).where(
            QualityReport.workspace_id == workspace_id, QualityReport.created_at >= since,
        ).order_by(QualityReport.created_at.desc()).limit(limit))
        return headers, [[name, report.score, *[
            report.metrics.get(key) for key in (
                "completeness", "validity", "uniqueness", "consistency", "invalid_records"
            )], aware(report.created_at).isoformat()] for report, name in rows]
    if kind == "performance":
        headers = ["Pipeline", "Status", "Records", "Duration seconds", "Trigger", "Date"]
        rows = db.execute(select(PipelineRun, ProcessingJob).join(ProcessingJob).where(
            PipelineRun.workspace_id == workspace_id, PipelineRun.created_at >= since,
        ).order_by(PipelineRun.created_at.desc()).limit(limit))
        return headers, [[run.pipeline_name, job.status, job.records, duration(job), run.trigger,
                          aware(run.created_at).isoformat()] for run, job in rows]
    headers = ["Job", "Type", "Status", "Failure reason", "Date"]
    rows = db.scalars(select(ProcessingJob).where(
        ProcessingJob.workspace_id == workspace_id, ProcessingJob.created_at >= since,
        ProcessingJob.status.in_(["failed", "cancelled"]),
    ).order_by(ProcessingJob.created_at.desc()).limit(limit))
    return headers, [[job.label, job.kind, job.status, job.error, aware(job.created_at).isoformat()] for job in rows]


def pdf(path, name, headers, rows):
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    style = getSampleStyleSheet()
    body = style["BodyText"].clone("Report cell", fontSize=8, leading=11)
    document = SimpleDocTemplate(str(path), pagesize=landscape(A4))
    content = [Paragraph(escape(name), style["Title"]), Spacer(1, 18)]
    if rows:
        cells = [[Paragraph(escape(str(value if value is not None else "")), body) for value in row]
                 for row in [headers, *rows]]
        table = Table(cells, colWidths=[document.width / len(headers)] * len(headers), repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        content.append(table)
    else:
        content.append(Paragraph("No records in this date range.", body))
    document.build(content)


def run_report(db, ctx, payload):
    import pandas as pd

    data = ReportInput.model_validate(payload)
    headers, rows = data_rows(db, ctx.workspace_id, data.kind, data.days,
                              limit=200 if data.format == "pdf" else export_limit)
    path = ctx.directory / f"report.{data.format}"
    if data.format == "pdf":
        pdf(path, data.name, headers, rows)
    else:
        frame = pd.DataFrame([[csv_cell(value) for value in row] for row in rows], columns=headers)
        if data.format == "csv":
            frame.to_csv(path, index=False)
        else:
            frame.to_excel(path, index=False, engine="openpyxl")
    key = storage.key_for(data.format)
    ctx.publish(key, path)
    report = Report(
        workspace_id=ctx.workspace_id, job_id=ctx.id, name=data.name, kind=data.kind,
        format=data.format, row_count=len(rows), storage_key=key,
    )
    db.add(report)
    db.flush()
    return {"report_id": str(report.id)}, len(rows)
