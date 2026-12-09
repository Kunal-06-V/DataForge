import ipaddress
import json
import socket
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
import psycopg
from psycopg import sql
from pydantic import Field, ValidationError, field_validator

from app.core.config import settings
from app.core.security import decrypt, encrypt
from app.engines.tabular import DataError, write_json
from app.models import DataSource
from app.schemas import Input, Name
from app.services.datasets import version
from app.services.pipelines import referenced


class Postgres(Input):
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1000)
    schema_name: str = Field(default="public", min_length=1, max_length=63)
    table: str = Field(min_length=1, max_length=63)
    sslmode: Literal["verify-full", "require", "disable"] = "verify-full"

    @field_validator("host")
    @classmethod
    def host_name(cls, value):
        if any(char in value for char in "/\\@%, \t\n"):
            raise ValueError("Enter a DNS name or IP address")
        return value.lower().rstrip(".")


class Rest(Input):
    url: str = Field(min_length=1, max_length=2048)
    method: Literal["GET", "POST"] = "GET"
    headers: dict[str, str] = Field(default_factory=dict, max_length=20)
    bearer_token: str = Field(default="", max_length=4000)
    body: dict = Field(default_factory=dict)
    timeout: int = Field(default=10, ge=1, le=30)
    records_key: str = Field(default="", max_length=100)
    page_param: str = Field(default="", max_length=80)
    max_pages: int = Field(default=1, ge=1, le=100)

    @field_validator("url")
    @classmethod
    def secure_url(cls, value):
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.fragment or any(ord(char) < 33 for char in value)
                or parsed.port not in (None, 443)):
            raise ValueError("Enter an HTTPS URL on port 443 without embedded credentials")
        return value

    @field_validator("headers")
    @classmethod
    def safe_headers(cls, headers):
        import re
        forbidden = {"host", "content-length", "transfer-encoding", "connection", "upgrade",
                     "proxy-authorization", "te", "trailer"}
        for key, value in headers.items():
            if (key.lower() in forbidden or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key)
                    or len(value) > 4000 or any(not 32 <= ord(char) < 127 for char in value)):
                raise ValueError("An HTTP header is invalid or reserved")
        return headers


class SourceInput(Input):
    name: Name
    kind: Literal["postgres", "rest"]
    config: dict


def parsed_config(kind, data):
    try:
        return (Postgres if kind == "postgres" else Rest).model_validate(data)
    except ValidationError as exc:
        names = ", ".join(".".join(map(str, item["loc"])) for item in exc.errors())
        raise DataError(f"Invalid connector fields: {names}") from exc


def configuration(kind, data):
    config = parsed_config(kind, data)
    if kind == "postgres":
        public = config.model_dump(exclude={"password", "username"})
    else:
        url = urlsplit(config.url)
        public = {
            "endpoint": f"https://{url.hostname}", "method": config.method,
            "timeout": config.timeout, "max_pages": config.max_pages,
        }
    return public, encrypt(config.model_dump())


def address(host, port, *, private=False):
    try:
        addresses = list(dict.fromkeys(
            item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ))
    except OSError as exc:
        raise DataError("Source hostname could not be resolved") from exc

    def allowed(value):
        ip = ipaddress.ip_address(value)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return private or (ip.is_global and not ip.is_multicast and not ip.is_reserved)

    if not addresses or any(not allowed(value) for value in addresses):
        raise DataError("Source address is outside the configured network policy")
    return addresses[0]


def postgres_rows(config, check, sample):
    allowlist = {name.strip().lower() for name in settings().private_postgres_hosts.split(",")}
    private = config.host in allowlist
    if config.sslmode == "disable" and not private:
        raise DataError("TLS can only be disabled for explicitly configured private PostgreSQL hosts")
    ip = address(config.host, config.port, private=private)
    try:
        with psycopg.connect(
            host=config.host, hostaddr=ip, port=config.port, dbname=config.database,
            user=config.username, password=config.password, sslmode=config.sslmode,
            connect_timeout=5, options="-c statement_timeout=30000 -c default_transaction_read_only=on",
        ) as connection:
            with connection.cursor(name="dataforge_stream") as cursor:
                query = sql.SQL("SELECT * FROM {}.{}").format(
                    sql.Identifier(config.schema_name), sql.Identifier(config.table)
                )
                cursor.execute(query + sql.SQL(" LIMIT 1") if sample else query)
                rows = cursor.fetchmany(1 if sample else 500)
                fields = [column.name for column in cursor.description]
                while rows:
                    check(len(rows))
                    yield from (dict(zip(fields, values)) for values in rows)
                    rows = cursor.fetchmany(500)
    except psycopg.Error as exc:
        raise DataError("PostgreSQL connection or read failed. Verify access, TLS, and table settings.") from exc


def rest_rows(config, check, sample):
    source = httpx.URL(config.url)
    host = source.host
    endpoint = source.copy_with(host=address(host, 443))
    headers = {"Accept": "application/json", "Accept-Encoding": "identity", **config.headers, "Host": host}
    if config.bearer_token:
        headers["Authorization"] = f"Bearer {config.bearer_token}"
    try:
        with httpx.Client(
            timeout=config.timeout, follow_redirects=False, trust_env=False,
            transport=httpx.HTTPTransport(retries=1, trust_env=False),
        ) as client:
            for page in range(1, 2 if sample or not config.page_param else config.max_pages + 1):
                check(page)
                url = endpoint.copy_merge_params({config.page_param: page}) if config.page_param else endpoint
                options = {"json": config.body} if config.method == "POST" else {}
                with client.stream(
                    config.method, url, headers=headers,
                    extensions={"sni_hostname": host}, **options,
                ) as response:
                    response.raise_for_status()
                    body = bytearray()
                    for part in response.iter_bytes(chunk_size=65536):
                        body.extend(part)
                        if len(body) > 4 * 1024**2:
                            raise DataError("REST response page exceeds 4 MiB")
                data = json.loads(body)
                if config.records_key:
                    for field in config.records_key.split("."):
                        data = data.get(field) if isinstance(data, dict) else None
                if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
                    raise DataError("REST response must contain an array of record objects")
                if not data:
                    break
                yield from data[:1] if sample else data
    except (httpx.HTTPError, ValueError, UnicodeError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError("REST request failed. Verify the URL, credentials, and JSON response.") from exc


def records(kind, raw, check, *, sample=False):
    config = parsed_config(kind, raw)
    connector = postgres_rows if kind == "postgres" else rest_rows
    return connector(config, check, sample)


def verify(kind, raw):
    from app.engines.tabular import noop
    return sum(1 for _ in records(kind, raw, noop, sample=True))


def fetch(source, path, check):
    return write_json(path, records(source.kind, decrypt(source.encrypted_config), check), check)


def run_sync(db, ctx, payload):
    from app.core.db import now
    source = referenced(db, DataSource, ctx.workspace_id, payload["source_id"], "data source")
    path = ctx.directory / "sync.json"
    fetch(source, path, ctx.check)
    dataset = version(db, ctx, None, path, source.name, source_id=source.id)
    source.last_sync_at = now()
    return {"dataset_id": str(dataset.id)}, dataset.record_count
