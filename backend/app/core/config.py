from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://dataforge@127.0.0.1:5432/dataforge"
    redis_url: str = "redis://127.0.0.1:6379/0"
    queue_mode: Literal["celery", "database"] = "celery"
    database_job_timeout_seconds: int = Field(default=240, ge=30, le=1800)
    jwt_secret: str = Field(min_length=32)
    credential_secret: str = Field(min_length=32)
    public_app_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    storage_dir: Path = Path("./var/data")
    max_upload_mb: int = Field(default=100, ge=1, le=2048)
    max_expanded_mb: int = Field(default=512, ge=1, le=8192)
    s3_bucket: str = ""
    s3_endpoint: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "us-east-1"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    private_postgres_hosts: str = ""

    @model_validator(mode="after")
    def validate_settings(self):
        if self.redis_url.startswith("rediss://"):
            url = urlsplit(self.redis_url)
            params = parse_qs(url.query, keep_blank_values=True)
            if params.get("ssl_cert_reqs", ["required"]) != ["required"]:
                raise ValueError("Redis TLS must verify the server certificate")
            params["ssl_cert_reqs"] = ["required"]
            self.redis_url = urlunsplit(url._replace(query=urlencode(params, doseq=True)))
        if self.app_env == "production":
            if any(not origin.startswith("https://") for origin in self.allowed_origins):
                raise ValueError("Production browser origins must use HTTPS")
            if not self.public_app_url.startswith("https://"):
                raise ValueError("PUBLIC_APP_URL must use HTTPS in production")
            if self.jwt_secret == self.credential_secret:
                raise ValueError("JWT_SECRET and CREDENTIAL_SECRET must be distinct")
            if not self.database_url.startswith(("postgresql", "postgres://")):
                raise ValueError("Production requires PostgreSQL")
            if self.queue_mode == "database":
                if not self.redis_url.startswith("rediss://"):
                    raise ValueError("The hosted worker requires TLS Redis for rate limiting")
                if not self.s3_bucket or not self.object_endpoint.startswith("https://"):
                    raise ValueError("The hosted worker requires persistent HTTPS object storage")
                pg = parse_qs(urlsplit(self.database_url).query)
                if pg.get("sslmode", [""])[0] not in {"require", "verify-ca", "verify-full"}:
                    raise ValueError("The hosted worker requires PostgreSQL TLS")
        return self

    @property
    def object_endpoint(self) -> str:
        return self.s3_endpoint or self.aws_endpoint_url_s3

    @property
    def allowed_origins(self) -> list[str]:
        origins = [self.public_app_url, *self.cors_origins.split(",")]
        return list(dict.fromkeys(origin.strip().rstrip("/") for origin in origins if origin.strip()))

    @property
    def sqlalchemy_url(self) -> str:
        for scheme in ("postgres://", "postgresql://"):
            if self.database_url.startswith(scheme):
                return "postgresql+psycopg://" + self.database_url[len(scheme):]
        return self.database_url


@lru_cache
def settings() -> Settings:
    return Settings()
