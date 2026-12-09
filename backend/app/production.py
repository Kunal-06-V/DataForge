"""Render startup. Apply migrations before serving application traffic."""

import logging
import os
import sys

import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from app.core.config import configuration_issues, settings


def main():
    logging.basicConfig(level=logging.INFO)
    try:
        settings()
    except ValidationError as exc:
        sys.exit(f"DataForge startup configuration error: {configuration_issues(exc)}")
    except Exception:
        sys.exit("DataForge startup configuration error: CONFIGURATION [load_failed]")

    try:
        port = int(os.getenv("PORT", "10000"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        sys.exit("DataForge startup configuration error: PORT [invalid_port]")

    try:
        command.upgrade(Config("alembic.ini"), "head")
    except Exception:
        sys.exit("DataForge startup failed: DATABASE_URL [migration_failed]")
    uvicorn.run(
        "app.main:app", host="0.0.0.0", port=port,
        workers=1, limit_concurrency=32, timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
