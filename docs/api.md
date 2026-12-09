# API reference

OpenAPI JSON lives at `/api/openapi.json`, Swagger UI at `/api/docs`, and ReDoc at `/api/redoc`. Resources use the prefix `/api/v1`.

Register or sign in through `/auth/register` or `/auth/login`. Send the returned access token as `Authorization: Bearer <token>`. Browser refresh and logout use the HttpOnly cookie, an allowed origin, and the `X-DataForge-Client: browser` header.

Workspace Owners and Admins can issue API keys. The key is displayed once and is sent as `X-API-Key`. Available scopes are `read`, `datasets:write`, and `jobs:write`.

| Path relative to `/api/v1/workspaces/{workspace_id}` | Purpose |
| --- | --- |
| `GET /datasets` | Search, filter, sort, and paginate datasets |
| `POST /datasets` | Upload multipart `file` with optional `name` |
| `GET /datasets/{id}/preview` | Read rows using `offset` and `limit` |
| `GET /datasets/{id}/history` | Read version and processing history |
| `POST /datasets/{id}/restore` | Create a version from a prior file |
| `POST /datasets/{id}/rules` | Add a column validation rule |
| `POST /datasets/{id}/validate` | Validate using the current rule snapshot |
| `POST /datasets/{id}/process/preview` | Preview a cleaning or transformation operation |
| `POST /datasets/{id}/process` | Run a processing sequence and create a version |
| `GET /quality/{id}/errors.csv` | Stream row-level validation failures |
| `POST /pipelines/validate` | Validate the workflow graph |
| `POST /pipelines/{id}/runs` | Queue execution of the saved pipeline |
| `GET /runs/{id}` | Read per-stage status, duration, record counts, and messages |
| `GET /jobs/{id}` | Check progress, status, and result IDs |
| `POST /jobs/{id}/cancel` | Cancel a queued job or request cooperative cancellation |
| `POST /jobs/{id}/retry` | Retry failed or cancelled work |
| `GET /analytics` | Read workspace statistics and trends |
| `POST /reports` | Queue a CSV, Excel, or PDF export |

Async endpoints return HTTP 202. Poll the job until it reaches `success`, `failed`, or `cancelled`. Output dataset or report IDs appear in the successful result.

On S3-backed deployments, request a workspace-authorized `/datasets/{id}/download-link` or `/reports/{id}/download-link` for a two-minute download URL. Keep this bearer URL private until it expires.

Calculated fields use expressions such as `quantity * price` or `round(col("Order amount"), 2)`. Supported functions include `abs`, `round`, `min`, `max`, `sqrt`, `ceil`, and `floor`.
