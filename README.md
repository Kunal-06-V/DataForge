# DataForge

Transform Raw Data Into Reliable Intelligence.

DataForge is a workspace-based ETL platform. It uses React, Vite, Tailwind CSS, React Flow, and Recharts on the frontend, and FastAPI, SQLAlchemy, Alembic, PostgreSQL, Celery, and Redis on the backend. Original datasets and exports live in a shared filesystem or S3-compatible object storage.

## Features

- Registration, login, rotating sessions, email password reset, five workspace roles, scoped API keys, and an audit trail.
- CSV, XLSX, and JSON ingestion with schema detection, data profiles, preview, download, and immutable processing versions.
- Validation rules, row-level errors, quality metrics, cleaning, joins, aggregation, and an allowlisted expression parser.
- Visual pipeline DAGs, UTC cron schedules, asynchronous execution, stage logs, cancellation, and retry.
- PostgreSQL and HTTPS JSON connectors, workspace analytics, and CSV, Excel, and PDF report exports.

## Run with Docker Compose

Copy `.env.example` to `.env`. Set separate values for `JWT_SECRET`, `CREDENTIAL_SECRET`, and `POSTGRES_PASSWORD`. Generate each value with the command below and keep it private.

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build -d
docker compose ps
curl http://localhost:8080/health
```

Open [DataForge locally](http://localhost:8080), register, and create a workspace. Compose runs database migrations before starting the API. The health response includes PostgreSQL status and a Redis-backed worker heartbeat.

## Run natively

Use Python 3.14, Node.js 24, a PostgreSQL database, and Redis. Set `DATABASE_URL` and `REDIS_URL` in `.env`. Set `PUBLIC_APP_URL` and `CORS_ORIGINS` to include the frontend origin, such as `http://localhost:5173`. Use a shared `STORAGE_DIR` for the API and worker.

```bash
python -m venv .venv
# Activate .venv for your shell.
cd backend
python -m pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --port 8000
```

From `backend`, start the worker and scheduler in separate terminals.

```bash
celery -A app.workers.celery_app:celery worker --loglevel=INFO
celery -A app.workers.celery_app:celery beat --loglevel=INFO
```

On native Windows, use `--pool=solo` for the worker. Use Linux workers in production. From `frontend`, start the browser app.

```bash
npm ci
npm run dev
```

Vite proxies same-origin `/api` requests to `http://127.0.0.1:8000`. Set `DATAFORGE_DEV_API` to target a different backend.

## Environment variables

| Variables | Purpose |
| --- | --- |
| `JWT_SECRET`, `CREDENTIAL_SECRET` | Independent secrets of at least 32 characters for tokens and source credential encryption |
| `APP_ENV`, `PUBLIC_APP_URL`, `CORS_ORIGINS` | Runtime mode, password reset link origin, and allowed browser origins |
| `DATABASE_URL`, `REDIS_URL` | Native PostgreSQL and Redis connections |
| `POSTGRES_PASSWORD`, `COMPOSE_DATABASE_URL`, `COMPOSE_REDIS_URL` | Compose password and optional managed service connections |
| `STORAGE_DIR`, `S3_BUCKET`, `S3_ENDPOINT`, `AWS_REGION` | Local or object storage. Export AWS credentials or supply an IAM role. |
| `MAX_UPLOAD_MB`, `MAX_EXPANDED_MB` | Raw upload and expanded/processed file limits in MiB |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` | Email delivery for password recovery |
| `PRIVATE_POSTGRES_HOSTS` | Comma-separated private PostgreSQL host allowlist |
| `DATAFORGE_PORT`, `DATAFORGE_DOMAIN` | Local Compose frontend port and public HTTPS domain |

## Synthetic demo

Run `python -m app.seed` from `backend`, or `docker compose exec api python -m app.seed` in Compose. The seed creates fictional customers, products, sales, and transactions alongside quality results and successful and failed pipeline runs. The default email is `demo@example.com`. Choose the password when prompted or set `DEMO_PASSWORD` in the environment.

## Tests and API

Run `python -m pytest` from `backend`. Pytest uses a temporary SQLite database by default. Point `DATAFORGE_TEST_DATABASE_URL` at an empty, disposable PostgreSQL database to run the same suite against PostgreSQL.

Run `npm test` and `npm run build` from `frontend`. For browser tests, run `npx playwright install chromium` once, start the app and worker, then run `npm run test:e2e`. Override the app URL with `DATAFORGE_E2E_URL` or use an installed Edge browser with `DATAFORGE_E2E_BROWSER=msedge`.

Swagger UI is at `/api/docs`, ReDoc at `/api/redoc`, and the OpenAPI schema at `/api/openapi.json`. See [API guide](docs/api.md), [architecture](docs/architecture.md), [database schema](docs/database.md), and [deployment](docs/deployment.md).

## Screenshots

![DataForge overview with synthetic demo data](docs/screenshots/overview.png)

The [Stitch references](design/stitch_dataforge_enterprise_data_platform) include the overview, dataset inspector, pipeline builder, quality dashboard, reports, and settings.

## Hosted deployment

See the [Vercel and Render deployment guide](docs/managed-deployment.md).

## Known limitations

- XLSX reads the first worksheet. JSON ingestion expects a top-level array of record objects.
- Each pipeline processing node accepts one upstream input. Branches may fan out. Joins select a second workspace dataset and destinations write workspace datasets.
- Studio previews use up to 25 source rows. Joins run against the full input in a worker.
- PDF exports include up to 200 rows. CSV and Excel exports include up to 5,000.
- Accuracy requires reference data. Password reset email requires SMTP. Team access is assigned to registered accounts.
- Public deployment requires a host and domain. Follow the [HTTPS deployment guide](docs/deployment.md).
