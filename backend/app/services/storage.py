import re
import shutil
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from app.core.config import settings


@lru_cache
def object_store(endpoint: str, region: str):
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3", endpoint_url=endpoint or None, region_name=region,
        config=Config(connect_timeout=5, read_timeout=30, retries={"max_attempts": 2}),
    )


def key_for(extension: str) -> str:
    return f"{uuid4().hex}.{extension}"


def location(key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{1,8}", key):
        raise ValueError("Invalid storage identifier")
    return settings().storage_dir / key


def bucket():
    config = settings()
    return object_store(config.s3_endpoint, config.aws_region), config.s3_bucket


def put(key: str, source: Path):
    if settings().s3_bucket:
        client, name = bucket()
        client.upload_file(str(source), name, key)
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
            client.download_file(name, key, str(path))
            yield path
    else:
        yield location(key)


def chunks(key: str):
    with open_blob(key) as body:
        while block := body.read(1024 * 1024):
            yield block
