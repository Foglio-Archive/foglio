"""Container start gate: storage check -> alembic upgrade head -> seed check.

Exits non-zero on any failure so uvicorn never starts on an unmigrated DB.
Run as: python -m app.prestart && exec uvicorn ...
"""

import logging
import os
import sys
from pathlib import Path

from alembic import command
from sqlalchemy import func, make_url, select

from app.core.config import settings
from app.core.db import engine
from app.core.migrations import alembic_config
from app.models import Genre, Provider

# Minimum catalog seeded by revision 0001.
MIN_GENRES = 19
MIN_PROVIDERS = 8

log = logging.getLogger("prestart")


def check_storage(database_url: str) -> None:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        return
    directory = Path(url.database).resolve().parent
    if not directory.is_dir():
        raise RuntimeError(f"SQLite directory does not exist: {directory}")
    if not os.access(directory, os.W_OK | os.X_OK):
        raise RuntimeError(f"SQLite directory is not writable: {directory}")


def check_seed() -> None:
    with engine.connect() as conn:
        genres = conn.scalar(select(func.count()).select_from(Genre))
        providers = conn.scalar(select(func.count()).select_from(Provider))
    if genres < MIN_GENRES or providers < MIN_PROVIDERS:
        raise RuntimeError(f"catalog seed incomplete: genres={genres}, providers={providers}")
    log.info("catalog seed ok: genres=%s providers=%s", genres, providers)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    log.setLevel(logging.INFO)  # alembic.ini lowers the root logger to WARN
    try:
        check_storage(settings.database_url)
        command.upgrade(alembic_config(), "head")
        check_seed()
    except Exception:
        log.exception("prestart failed; not starting the API")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
