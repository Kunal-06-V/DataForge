import logging
from threading import Lock
from time import monotonic

from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse

from app.core.config import settings

logger = logging.getLogger(__name__)
rate_script = """
local attempts = redis.call('INCR', KEYS[1])
if attempts == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return attempts
"""


class RequestLimits:
    def __init__(self, app):
        self.app = app
        self.config = settings()
        self.redis = Redis.from_url(self.config.redis_url, socket_connect_timeout=1, socket_timeout=1)
        self.local = {}
        self.lock = Lock()

    def local_count(self, key, period):
        timestamp = int(monotonic())
        with self.lock:
            if len(self.local) >= 4096:
                self.local = {key: entry for key, entry in self.local.items() if entry[0] > timestamp}
                if len(self.local) >= 4096 and key not in self.local:
                    return 10000
            expiry, count = self.local.get(key, (0, 0))
            entry = (expiry, count + 1) if expiry > timestamp else (timestamp + period, 1)
            self.local[key] = entry
            return entry[1]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        special = scope["method"] == "POST" and scope["path"] in {
            "/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/forgot-password",
            "/api/v1/auth/reset-password",
        }
        limit = (
            (self.config.max_upload_mb * 1024 * 1024 + 65536)
            if headers.get(b"content-type", b"").startswith(b"multipart/form-data")
            else 1024 * 1024
        )
        sent = False

        async def secure_send(event):
            nonlocal sent
            if event["type"] == "http.response.start":
                sent = True
                event["headers"] = list(event.get("headers", [])) + [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                ]
                if self.config.app_env == "production":
                    event["headers"].append((b"strict-transport-security", b"max-age=31536000"))
            await send(event)

        async def reject(status, detail, **response_headers):
            await JSONResponse({"detail": detail}, status_code=status, headers=response_headers)(
                scope, receive, secure_send
            )

        try:
            length = int(headers.get(b"content-length", b"0"))
            if length < 0:
                return await reject(400, "Invalid content length")
        except ValueError:
            return await reject(400, "Invalid content length")
        if length > limit:
            return await reject(413, "Request exceeds the configured size limit")

        if self.config.app_env != "test" and scope["path"].startswith("/api/"):
            ip = (scope.get("client") or ("local", 0))[0]
            period, maximum = (60, 20) if special else (60, 600)
            key = f"dataforge:rate:{'auth' if special else 'api'}:{ip}"
            try:
                count = (await self.redis.eval(rate_script, 1, key, period)
                         if self.config.app_env == "production" else self.local_count(key, period))
            except RedisError:
                logger.warning("Rate limiter unavailable")
                return await reject(503, "Service temporarily unavailable")
            if count > maximum:
                return await reject(429, "Too many requests", **{"Retry-After": str(period)})

        seen = 0

        async def bounded_receive():
            nonlocal seen
            event = await receive()
            if event["type"] == "http.request":
                seen += len(event.get("body", b""))
                if seen > limit:
                    return {"type": "http.disconnect"}
            return event

        async def checked_send(event):
            if seen > limit:
                if not sent:
                    await reject(413, "Request exceeds the configured size limit")
            else:
                await secure_send(event)

        await self.app(scope, bounded_receive, checked_send)
