from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, now


class Entity:
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Scoped(Entity):
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )


class User(Entity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text)
    memberships: Mapped[list["WorkspaceMember"]] = relationship(back_populates="user")


class Workspace(Entity, Base):
    __tablename__ = "workspaces"
    name: Mapped[str] = mapped_column(String(120))
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    members: Mapped[list["WorkspaceMember"]] = relationship(
        back_populates="workspace", passive_deletes=True
    )


class WorkspaceMember(Scoped, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(24))
    user: Mapped[User] = relationship(back_populates="memberships")
    workspace: Mapped[Workspace] = relationship(back_populates="members")


class AuthSession(Entity, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    label: Mapped[str] = mapped_column(String(180))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PasswordReset(Entity, Base):
    __tablename__ = "password_resets"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DataSource(Scoped, Base):
    __tablename__ = "data_sources"
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))
    public_config: Mapped[dict] = mapped_column(JSON, default=dict)
    encrypted_config: Mapped[str] = mapped_column(Text, default="")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Dataset(Scoped, Base):
    __tablename__ = "datasets"
    __table_args__ = (Index("ix_datasets_workspace_created", "workspace_id", "created_at"),)
    name: Mapped[str] = mapped_column(String(160))
    filename: Mapped[str] = mapped_column(String(200))
    format: Mapped[str] = mapped_column(String(12))
    source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL"), index=True
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("datasets.id", ondelete="SET NULL"), index=True
    )
    root_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(18), default="pending", index=True)
    record_count: Mapped[int] = mapped_column(BigInteger, default=0)
    column_count: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    columns: Mapped[list["DatasetColumn"]] = relationship(
        back_populates="dataset", order_by="DatasetColumn.position",
        cascade="all, delete-orphan", passive_deletes=True
    )


class DatasetColumn(Entity, Base):
    __tablename__ = "dataset_columns"
    __table_args__ = (UniqueConstraint("dataset_id", "name"),)
    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    data_type: Mapped[str] = mapped_column(String(24))
    missing_count: Mapped[int] = mapped_column(BigInteger, default=0)
    distinct_count: Mapped[int] = mapped_column(BigInteger, default=0)
    dataset: Mapped[Dataset] = relationship(back_populates="columns")


class Pipeline(Scoped, Base):
    __tablename__ = "pipeline_definitions"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    workflow: Mapped[dict] = mapped_column(JSON)
    schedule: Mapped[str | None] = mapped_column(String(120))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    steps: Mapped[list["PipelineStep"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="PipelineStep.position"
    )


class PipelineStep(Entity, Base):
    __tablename__ = "pipeline_steps"
    __table_args__ = (UniqueConstraint("pipeline_id", "node_id"),)
    pipeline_id: Mapped[UUID] = mapped_column(
        ForeignKey("pipeline_definitions.id", ondelete="CASCADE"), index=True
    )
    node_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    config: Mapped[dict] = mapped_column(JSON)
    position: Mapped[int] = mapped_column(Integer)


class ProcessingJob(Scoped, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_jobs_workspace_created", "workspace_id", "created_at"),)
    kind: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(18), default="pending", index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    records: Mapped[int] = mapped_column(BigInteger, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    dispatch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)


class PipelineRun(Scoped, Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (Index("ix_runs_workspace_created", "workspace_id", "created_at"),)
    pipeline_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pipeline_definitions.id", ondelete="SET NULL"), index=True
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), unique=True)
    pipeline_name: Mapped[str] = mapped_column(String(120))
    workflow: Mapped[dict] = mapped_column(JSON)
    trigger: Mapped[str] = mapped_column(String(18), default="manual")
    job: Mapped[ProcessingJob] = relationship()
    steps: Mapped[list["PipelineRunStep"]] = relationship(
        order_by="PipelineRunStep.position", cascade="all, delete-orphan", passive_deletes=True
    )


class PipelineRunStep(Entity, Base):
    __tablename__ = "pipeline_run_steps"
    __table_args__ = (UniqueConstraint("run_id", "node_id"),)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    position: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(18), default="pending")
    records: Mapped[int] = mapped_column(BigInteger, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str | None] = mapped_column(Text)


class ValidationRule(Scoped, Base):
    __tablename__ = "validation_rules"
    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    column: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(12), default="error")
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class QualityReport(Scoped, Base):
    __tablename__ = "data_quality_reports"
    __table_args__ = (Index("ix_quality_workspace_created", "workspace_id", "created_at"),)
    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"))
    score: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict] = mapped_column(JSON)
    errors_key: Mapped[str | None] = mapped_column(String(100))


class ValidationResult(Scoped, Base):
    __tablename__ = "validation_results"
    report_id: Mapped[UUID] = mapped_column(
        ForeignKey("data_quality_reports.id", ondelete="CASCADE"), index=True
    )
    column: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(12))
    affected_records: Mapped[int] = mapped_column(BigInteger)


class TransformationLog(Scoped, Base):
    __tablename__ = "transformation_logs"
    input_id: Mapped[UUID | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"))
    output_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"))
    operation: Mapped[str] = mapped_column(String(24))
    config: Mapped[dict] = mapped_column(JSON)


class Notification(Scoped, Base):
    __tablename__ = "notifications"
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), unique=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiKey(Scoped, Base):
    __tablename__ = "api_keys"
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Scoped, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_workspace_created", "workspace_id", "created_at"),)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    resource: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Report(Scoped, Base):
    __tablename__ = "reports"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(24))
    format: Mapped[str] = mapped_column(String(12))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    row_count: Mapped[int] = mapped_column(BigInteger, default=0)
    job: Mapped[ProcessingJob] = relationship()
