from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import SplitResult, parse_qs, urlencode, urlsplit, urlunsplit

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict

postgres_schemes = {"postgres", "postgresql", "postgresql+psycopg"}
safe_categories = {
    "missing", "literal_error", "string_too_short", "int_parsing", "bool_parsing",
    "greater_than_equal", "less_than_equal",
    "invalid_postgres_uri", "postgres_tls_required", "invalid_redis_uri",
    "redis_tls_required", "redis_certificate_verification_required",
    "https_origin_required", "invalid_storage_endpoint", "storage_endpoint_required",
    "storage_bucket_required", "storage_region_required", "credentials_required",
    "app_secrets_must_differ",
}


def network_url(value: str, schemes: set[str]) -> SplitResult | None:
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in schemes or not parsed.hostname or port == 0 or parsed.fragment:
        return None
    return parsed


def https_origin(value: str) -> bool:
    parsed = network_url(value, {"https"})
    return bool(parsed and parsed.username is None and not parsed.query and parsed.path in {"", "/"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = Field(default="postgresql+psycopg://dataforge@127.0.0.1:5432/dataforge", repr=False)
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", repr=False)
    queue_mode: Literal["celery", "database"] = "celery"
    database_job_timeout_seconds: int = Field(default=240, ge=30, le=1800)
    jwt_secret: str = Field(min_length=32, repr=False)
    credential_secret: str = Field(min_length=32, repr=False)
    public_app_url: str = "http://localhost:5173"
    cors_origins: str = ""
    storage_dir: Path = Path("./var/data")
    max_upload_mb: int = Field(default=100, ge=1, le=2048)
    max_expanded_mb: int = Field(default=512, ge=1, le=8192)
    s3_bucket: str = ""
    s3_endpoint: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "us-east-1"
    aws_access_key_id: SecretStr = Field(default=SecretStr(""), repr=False, exclude=True)
    aws_secret_access_key: SecretStr = Field(default=SecretStr(""), repr=False, exclude=True)
    aws_session_token: SecretStr = Field(default=SecretStr(""), repr=False, exclude=True)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = Field(default="", repr=False)
    smtp_from: str = ""
    smtp_starttls: bool = True
    private_postgres_hosts: str = ""

    @model_validator(mode="after")
    def validate_settings(self):
        errors: list[InitErrorDetails] = []

        def issue(field, category, message):
            errors.append({
                "loc": (field,), "type": PydanticCustomError(category, message), "input": None,
            })

        redis = network_url(self.redis_url, {"redis", "rediss"})
        if redis is None:
            issue("redis_url", "invalid_redis_uri", "Use a Redis TCP URI")
        elif redis.scheme == "rediss":
            params = parse_qs(redis.query, keep_blank_values=True)
            if params.get("ssl_cert_reqs", ["required"]) != ["required"]:
                issue("redis_url", "redis_certificate_verification_required", "Redis TLS must verify the server certificate")
            else:
                params["ssl_cert_reqs"] = ["required"]
                self.redis_url = urlunsplit(redis._replace(query=urlencode(params, doseq=True)))

        if self.app_env == "production":
            database = network_url(self.database_url, postgres_schemes)
            if database is None or database.path in {"", "/"}:
                issue("database_url", "invalid_postgres_uri", "Use a PostgreSQL URI including the database name")
            if not https_origin(self.public_app_url):
                issue("public_app_url", "https_origin_required", "Use the public HTTPS frontend origin")
            if any(not https_origin(origin.strip()) for origin in self.cors_origins.split(",") if origin.strip()):
                issue("cors_origins", "https_origin_required", "Use comma-separated HTTPS origins")
            if self.jwt_secret == self.credential_secret:
                issue("jwt_secret", "app_secrets_must_differ", "JWT_SECRET and CREDENTIAL_SECRET must differ")

            if self.queue_mode == "database":
                if redis and redis.scheme != "rediss":
                    issue("redis_url", "redis_tls_required", "Use a rediss URI for managed Redis")
                if database and parse_qs(database.query).get("sslmode") not in (
                    ["require"], ["verify-ca"], ["verify-full"],
                ):
                    issue("database_url", "postgres_tls_required", "PostgreSQL TLS is required")
                endpoint_field = "s3_endpoint" if self.s3_endpoint else "aws_endpoint_url_s3"
                if not self.object_endpoint:
                    issue(endpoint_field, "storage_endpoint_required", "Provide the object storage HTTPS endpoint")
                elif not https_origin(self.object_endpoint):
                    issue(endpoint_field, "invalid_storage_endpoint", "Use an HTTPS endpoint origin without credentials")
                if not self.s3_bucket.strip():
                    issue("s3_bucket", "storage_bucket_required", "Provide the object storage bucket")
                if not self.aws_region.strip():
                    issue("aws_region", "storage_region_required", "Provide the object storage signing region")
                for field in ("aws_access_key_id", "aws_secret_access_key"):
                    if not getattr(self, field).get_secret_value().strip():
                        issue(field, "credentials_required", "Provide a private object storage credential")
        if errors:
            raise ValidationError.from_exception_data("Settings", errors, hide_input=True)
        return self

    @property
    def object_endpoint(self) -> str:
        return self.s3_endpoint or self.aws_endpoint_url_s3

    @property
    def allowed_origins(self) -> list[str]:
        origins = [self.public_app_url, *self.cors_origins.split(",")]
        if self.app_env == "development" and not self.cors_origins.strip():
            origins.extend(("http://localhost:5173", "http://127.0.0.1:5173"))
        return list(dict.fromkeys(origin.strip().rstrip("/") for origin in origins if origin.strip()))

    @property
    def sqlalchemy_url(self) -> str:
        for scheme in ("postgres://", "postgresql://"):
            if self.database_url.startswith(scheme):
                return "postgresql+psycopg://" + self.database_url[len(scheme):]
        return self.database_url


def configuration_issues(error: ValidationError) -> str:
    """Format only recognized environment names and fixed category identifiers."""
    issues = []
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        location = item["loc"]
        name = location[0] if location and location[0] in Settings.model_fields else None
        field = name.upper() if name else "CONFIGURATION"
        category = item["type"] if item["type"] in safe_categories else "invalid_value"
        issues.append(f"{field} [{category}]")
    return ", ".join(dict.fromkeys(issues))


@lru_cache
def settings() -> Settings:
    return Settings()
