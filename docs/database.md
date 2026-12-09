# Database schema

PostgreSQL stores application state. Alembic versions live under `backend/migrations`. Public entity identifiers are UUIDs. Workspace-owned tables carry an indexed workspace foreign key and entities include creation and update timestamps.

| Tables | Responsibility |
| --- | --- |
| `users`, `workspaces`, `workspace_members` | Identity, tenant, and unique user membership |
| `auth_sessions`, `password_resets` | Refresh token and password recovery digests |
| `datasets`, `dataset_columns` | Original and processed artifacts, schema, profiles, parent/root lineage |
| `data_sources` | Connector metadata and encrypted credentials |
| `pipeline_definitions`, `pipeline_steps` | Saved DAG, schedule, and ordered definitions |
| `processing_jobs` | Queue state, cancellation, attempts, progress, and outputs |
| `pipeline_runs`, `pipeline_run_steps` | Workflow snapshots and per-stage outcomes |
| `validation_rules`, `validation_results`, `data_quality_reports` | Rules, aggregated issues, and calculated scores |
| `transformation_logs` | Processing operations tied to input and output versions |
| `reports`, `notifications` | Export metadata and workspace job updates |
| `api_keys`, `audit_logs` | Scoped integration key hashes and audit activity |

Database transactions link terminal job success to its outputs. Independent stage transactions retain pipeline logs when a later step fails. Use `alembic current` and `alembic history` to inspect versions, and `alembic upgrade head` to apply changes.
