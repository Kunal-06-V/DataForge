# Deployment

See the [Vercel and Render free deployment](managed-deployment.md) for the preconfigured hosted architecture.

A DataForge release needs a frontend, FastAPI, PostgreSQL, Redis, a Celery worker, one Celery Beat scheduler, and persistent file storage.

## HTTPS on a Docker host

1. Point a public DNS hostname at a Linux server with Docker Compose and allow inbound ports 80 and 443.
2. Copy `.env.example` to `.env` and generate independent values for `POSTGRES_PASSWORD`, `JWT_SECRET`, and `CREDENTIAL_SECRET`.
3. Set `APP_ENV=production`, `DATAFORGE_DOMAIN` to the hostname, and both `PUBLIC_APP_URL` and `CORS_ORIGINS` to the exact HTTPS origin.
4. Start the stack.

```bash
docker compose -f docker-compose.yml -f deployment/compose.https.yml up --build -d
docker compose -f docker-compose.yml -f deployment/compose.https.yml ps
```

Caddy manages HTTPS and forwards requests to Nginx. Nginx serves the React bundle and forwards `/api/` to FastAPI so the browser uses a same-origin cookie. Compose keeps PostgreSQL, Redis, and the API on the internal network. Set SMTP credentials for password reset email. Back up the PostgreSQL volume and dataset files together.

## Separate managed services

| Component | Configuration |
| --- | --- |
| PostgreSQL | Set `DATABASE_URL` and provider TLS options. Run `alembic upgrade head` from the backend image before release. |
| Redis | Configure `REDIS_URL` across API, worker, and scheduler. Use private access, authentication, and TLS when supported. |
| Backend | Build `backend/Dockerfile` and expose `/health`. Pass a port to Uvicorn if the host assigns one. |
| Worker | Use the backend image and run `celery -A app.workers.celery_app:celery worker --loglevel=INFO --concurrency=2`. |
| Scheduler | Run one `celery -A app.workers.celery_app:celery beat --loglevel=INFO --schedule /tmp/dataforge-celerybeat` process. |
| Storage | Mount a shared persistent volume or set S3-compatible storage settings across the API and workers. |
| Frontend | Run `npm ci && npm run build` in `frontend`. Serve `dist` with SPA fallback. Proxy `/api/*` and `/health` to your backend. The default browser API base is `/api/v1`. |

Keep secrets in provider settings. Match ingress body limits to `MAX_UPLOAD_MB`. Configure trusted reverse proxies before relying on forwarded client IPs for rate limits.

## Verify a release

- Open the public HTTPS frontend and check `/health` for `database: ok` and `worker: ok`.
- Open `/api/docs`, register, create a workspace, and reload to verify refresh.
- Upload synthetic data, run validation, create and run a pipeline, and download an authenticated report.
- Verify the scheduler and worker remain healthy after the deployment starts. Record the actual public frontend and backend URLs.
