# Architecture

React renders a shared shell based on the supplied Stitch screens. The central HTTP client attaches access tokens, handles refresh, and manages authenticated downloads.

FastAPI enforces workspace access and owns API contracts. PostgreSQL stores metadata, authorization, audit history, jobs, profiles, and results. Local shared storage or an S3-compatible bucket holds original uploads and generated artifacts. The browser keeps access tokens in memory. The server hashes refresh tokens and API keys and encrypts connector credentials with an independent secret.

## Job lifecycle

1. Upload streams to temporary storage, saves the original file, and creates a pending dataset and ingestion job.
2. Redis carries Celery messages. A worker claims the job in PostgreSQL, profiles the data, or runs the requested operations. Sorting, grouping, joins, and exact distinct counts use disk-backed scratch tables.
3. A pipeline run retains the saved DAG. Its executor traverses nodes topologically and records each step. Destination outputs publish as versioned workspace datasets.
4. The terminal database transaction stores results and successful status together. Cancellation and failures preserve run logs and discard known uncommitted artifacts. Beat submits scheduled pipelines and reconciles stale jobs.

Validation uses the configured rules against actual rows. Completeness counts filled cells, uniqueness counts non-duplicate rows, consistency estimates conformity to the dominant inferred type, and validity counts rows with zero error-severity violations. Overall quality averages available metrics. Accuracy requires a reference measure.
