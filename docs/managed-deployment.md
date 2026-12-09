# DataForge on Vercel and Render

This deployment targets a personal, non-commercial portfolio on a ₹0 budget. Keep the existing local `.env` and Celery setup for development.

| Approach | Cost and operation |
| --- | --- |
| Separate Render web, worker, and cron services | Paid workers and cron are outside the budget. The Docker Compose setup remains available for dedicated infrastructure. |
| Celery and Beat inside a Free web instance | Real jobs run only while the instance is awake. An idle Redis consumer and Beat add broker traffic and more processes within the same memory allowance. |
| Selected configuration | One Render Free web instance in Singapore. A single background thread claims durable jobs from Neon PostgreSQL. Upstash TLS Redis handles production rate limiting. Vercel serves the React build on Hobby. |

The service can sleep after 15 minutes without traffic. Jobs persist while it sleeps. On wake the worker processes queued jobs and coalesces missed intervals into one due run per pipeline. Interrupted jobs become eligible for manual retry after reconciliation. The Blueprint limits uploads to 4 MiB and expanded dataset processing to 32 MiB. SMTP ports 25, 465, and 587 are blocked on Render Free. Password recovery email will need a separate supported transport or SMTP on an allowed port.

[Render Free limits](https://render.com/docs/free) · [Vercel Hobby terms](https://vercel.com/docs/plans/hobby) · [Neon Free limits](https://neon.com/pricing) · [Upstash Celery integration](https://upstash.com/docs/redis/integrations/celery)

## GitHub authorization on your own PC

Open [DataForge deploy keys](https://github.com/Kunal-06-V/DataForge/settings/keys), click **Add deploy key**, paste the supplied public key, and allow write access. The repository-specific private key stays under the local Git metadata directory. The source is pushed normally with no force-push. Remove the deploy key after the final push if it is no longer needed.

## Render on your own PC

The official integration is **Codex → Plugins → Render → Install**, followed by OAuth consent. To apply without Codex access, sign into [Render](https://dashboard.render.com/), choose **New → Blueprint**, select only `Kunal-06-V/DataForge`, and select the `main` branch. Review the plan before selecting **Deploy Blueprint**. It should contain one Free web service in Singapore and zero other resources. If the workspace has a payment method, verify that overage charges are disabled before deploying. Leave all other services alone.

On the Blueprint prompt or the new service’s **Environment** tab, set these values directly in Render.

| Variable | Value or source |
| --- | --- |
| `DATABASE_URL` | Neon Console → **DataForge** → **Connect** → branch **production** → **Connection string**, with pooling turned off for migrations. Copy the direct URI with TLS options intact. The app uses a small SQLAlchemy pool and the startup runs Alembic. |
| `REDIS_URL` | Upstash Console → **dataforge-redis** → **Details** → **Redis URL** (TCP/TLS). Use the `rediss` scheme, keep the supplied host, port, username, and encoded password. The app requires certificate verification and fills in `ssl_cert_reqs=required` if omitted. |
| `AWS_ENDPOINT_URL_S3` | Neon Console → **DataForge** → **Connect** → **Storage** → branch **production** → **Parameters only**. Copy the endpoint exactly. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Neon **Settings → Credentials** → create a production-branch credential with storage write access, which includes reads. This credential can access storage on the selected branch and its descendants. |
| `PUBLIC_APP_URL` | The final Vercel HTTPS origin. If you need to bootstrap Render before Vercel exists, set `https://frontend.example.invalid` temporarily, then replace it as soon as Vercel assigns the real domain. |

The Blueprint generates `JWT_SECRET` and `CREDENTIAL_SECRET` and sets `QUEUE_MODE=database`, `AWS_REGION=ap-southeast-1`, `S3_BUCKET=dataforge-uploads`, and the upload bounds. Keep the bucket private and store every production secret in Render. The app supports authenticated streaming and short-lived signed download links. Neon Free currently includes 5 GB object storage per project and 5 GB monthly public network transfer shared by Postgres, storage, and functions.

[Render Codex setup](https://render.com/agents/codex-desktop.md) · [Neon storage setup](https://neon.com/docs/storage/get-started) · [Neon pricing](https://neon.com/pricing) · [Upstash with Render](https://upstash.com/docs/redis/quickstarts/render)

## Vercel on your own PC

1. In the [Vercel dashboard](https://vercel.com/dashboard), select **aumn-ex → Add New → Project** and import only the DataForge repository. Name the separate project **DataForge**. The existing `aumnex-02` project has no role in this deployment.
2. Set **Root Directory** to `frontend`, **Framework** to Vite, and **Node.js** to 24.x. The checked-in configuration runs `npm ci`, builds with `npm run build`, and serves `dist`.
3. Under **Environment Variables**, add `DATAFORGE_API_ORIGIN` for Production and copy the exact HTTPS origin displayed on the Render service page, without a path. Deploy with **Deploy**. The browser uses same-origin `/api/v1`, with Vercel forwarding requests to Render. Keep all database, storage, Redis, and JWT credentials off Vercel.
4. Copy the production origin from **Settings → Domains** to Render’s `PUBLIC_APP_URL` and redeploy the backend. `CORS_ORIGINS` can stay empty because the public app origin is automatically allowed.

## Verify the public release

- Open both actual provider URLs and verify `/health` through Vercel and Render. Expect `database: ok`, `worker: ok`, and `queue_mode: database`.
- Register a synthetic account and create a workspace. Reload a nested page to exercise routing, refresh cookies, and persistence.
- Upload a synthetic CSV, confirm the asynchronous profile job finishes, and download it. Run validation, then clean or transform it through a pipeline. Check the resulting dataset, the failed-run path, and export a report.
- Use a second workspace or role to confirm unauthorized reads fail. Test a temporary signed link and confirm the original object cannot be fetched anonymously. Delete disposable verification artifacts if desired.
- Redeploy Render once and verify persisted sessions and dataset bytes still work. Check Neon, Upstash, Render, and Vercel usage in their dashboards.

For the existing browser checks, run `npm run test:e2e` in `frontend` with `DATAFORGE_E2E_URL` set to the verified HTTPS frontend URL. The tests create a synthetic verification account and workspace.
