import re
import shutil
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4

from app.core.config import settings


@lru_cache
def object_store(endpoint: str, region: str):
    import boto3
    from botocore.config import Config

    credentials = settings()
    access_key = credentials.aws_access_key_id.get_secret_value()
    secret_key = credentials.aws_secret_access_key.get_secret_value()
    auth = {}
    if access_key and secret_key:
        auth = {
            "aws_access_key_id": access_key, "aws_secret_access_key": secret_key,
            "aws_session_token": credentials.aws_session_token.get_secret_value() or None,
        }
    return boto3.client(
        "s3", endpoint_url=endpoint or None, region_name=region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"} if endpoint else {},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=5, read_timeout=30, retries={"max_attempts": 2},
        ),
        **auth,
    )


def key_for(extension: str) -> str:
    return f"{uuid4().hex}.{extension}"


def location(key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{1,8}", key):
        raise ValueError("Invalid storage identifier")
    return settings().storage_dir / key


def bucket():
    config = settings()
    return object_store(config.object_endpoint, config.aws_region), config.s3_bucket


def object_metadata(key: str) -> dict:
    if not settings().s3_bucket:
        return {"size_bytes": location(key).stat().st_size}
    from botocore.exceptions import ClientError

    client, name = bucket()
    try:
        response = client.head_object(Bucket=name, Key=key)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            raise FileNotFoundError("Stored object is missing") from exc
        raise
    return {"size_bytes": response["ContentLength"], "etag": response.get("ETag")}


def download_url(key: str, filename: str, expires_in: int) -> str:
    client, name = bucket()
    disposition = "attachment; filename*=UTF-8''" + quote(filename, safe="")
    return client.generate_presigned_url("get_object", Params={
        "Bucket": name, "Key": key, "ResponseContentDisposition": disposition,
    }, ExpiresIn=expires_in)


def put(key: str, source: Path):
    if settings().s3_bucket:
        client, name = bucket()
        from boto3.s3.transfer import TransferConfig

        client.upload_file(
            str(source), name, key,
            Config=TransferConfig(use_threads=False),
        )
    else:
        target = location(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(f".{uuid4().hex}.tmp")
        try:
            shutil.copyfile(source, temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def delete(key: str):
    if settings().s3_bucket:
        client, name = bucket()
        client.delete_object(Bucket=name, Key=key)
    else:
        location(key).unlink(missing_ok=True)


@contextmanager
def open_blob(key: str):
    if settings().s3_bucket:
        client, name = bucket()
        body = client.get_object(Bucket=name, Key=key)["Body"]
        try:
            yield body
        finally:
            body.close()
    else:
        with location(key).open("rb") as reader:
            yield reader


@contextmanager
def local_blob(key: str):
    if settings().s3_bucket:
        with TemporaryDirectory(prefix="dataforge-read-") as temporary:
            path = Path(temporary) / key
            client, name = bucket()
            from boto3.s3.transfer import TransferConfig

            client.download_file(name, key, str(path), Config=TransferConfig(use_threads=False))
            yield path
    else:
        yield location(key)


def chunks(key: str):
    with open_blob(key) as body:
        while block := body.read(1024 * 1024):
            yield block
