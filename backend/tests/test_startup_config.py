from urllib.parse import urlunsplit

import pytest
from pydantic import ValidationError

from app.core.config import Settings, configuration_issues
from app import production


def redis_uri(scheme="rediss", query=""):
    return urlunsplit((scheme, "default:sample%40password@redis.example.invalid:6379", "/0", query, ""))


def hosted_settings(**changes):
    return {
        "_env_file": None, "app_env": "production", "queue_mode": "database",
        "jwt_secret": "a" * 32, "credential_secret": "b" * 32,
        "database_url": "postgresql://db.example.invalid/dataforge?sslmode=require",
        "redis_url": redis_uri(),
        "public_app_url": "https://frontend.example.invalid",
        "s3_bucket": "dataforge-uploads",
        "aws_endpoint_url_s3": "https://storage.example.invalid",
        "aws_region": "ap-southeast-1", "aws_access_key_id": "sample-access",
        "aws_secret_access_key": "sample-secret",
        **changes,
    }


def test_production_cors_can_be_omitted(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    config = Settings(**hosted_settings())
    assert config.allowed_origins == ["https://frontend.example.invalid"]
    assert config.redis_url == (
        redis_uri(query="ssl_cert_reqs=required")
    )
    assert config.sqlalchemy_url.startswith("postgresql+psycopg://")


@pytest.mark.parametrize(("change", "diagnostic"), [
    ({"redis_url": "private-redis-credential-without-uri"}, "REDIS_URL [invalid_redis_uri]"),
    ({"redis_url": redis_uri(scheme="redis")}, "REDIS_URL [redis_tls_required]"),
    ({"redis_url": redis_uri(query="ssl_cert_reqs=none")},
     "REDIS_URL [redis_certificate_verification_required]"),
    ({"database_url": "postgresql://private@db.example.invalid/dataforge"}, "DATABASE_URL [postgres_tls_required]"),
    ({"cors_origins": "http://private.example.invalid"}, "CORS_ORIGINS [https_origin_required]"),
    ({"public_app_url": "https://private.example.invalid/path"}, "PUBLIC_APP_URL [https_origin_required]"),
    ({"aws_secret_access_key": ""}, "AWS_SECRET_ACCESS_KEY [credentials_required]"),
    ({"aws_endpoint_url_s3": "https://private:password@storage.example.invalid"},
     "AWS_ENDPOINT_URL_S3 [invalid_storage_endpoint]"),
])
def test_startup_reports_only_field_and_category(monkeypatch, change, diagnostic):
    monkeypatch.setattr(production, "settings", lambda: Settings(**hosted_settings(**change)))
    with pytest.raises(SystemExit) as exc:
        production.main()
    assert str(exc.value) == f"DataForge startup configuration error: {diagnostic}"


def test_startup_reports_multiple_configuration_fields():
    with pytest.raises(ValidationError) as exc:
        Settings(**hosted_settings(redis_url="private", public_app_url="http://frontend.example.invalid"))
    assert configuration_issues(exc.value) == "REDIS_URL [invalid_redis_uri], PUBLIC_APP_URL [https_origin_required]"
