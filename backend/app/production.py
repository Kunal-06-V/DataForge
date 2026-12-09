"""Render startup. Apply migrations before serving application traffic."""

import logging
import os
import sys

import uvicorn
from alembic import command
from alembic.config import Config

from app.core.config import settings


def main():
    logging.basicConfig(level=logging.INFO)
    try:
        settings()
        command.upgrade(Config("alembic.ini"), "head")
        port = int(os.getenv("PORT", "10000"))
    except Exception as exc:
        sys.exit(f"DataForge startup failed ({type(exc).__name__}). Check environment and database access.")
    uvicorn.run(
        "app.main:app", host="0.0.0.0", port=port,
        workers=1, limit_concurrency=32, timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
