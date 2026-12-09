import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Isolated file DB for the app engine; must be set before app modules are imported.
_TMP = Path(tempfile.mkdtemp(prefix="foglio-test-"))
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'app.db').as_posix()}"
os.environ["APP_ENV"] = "test"

import pytest  # noqa: E402
from alembic import command  # noqa: E402

from app.core.db import create_db_engine  # noqa: E402
from app.core.migrations import alembic_config  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def app_db() -> None:
    """Migrate the app engine's test DB once (the API under test reads it)."""
    command.upgrade(alembic_config(), "head")


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    """A fresh, empty file DB per test."""
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def migrated_engine(db_url: str):
    command.upgrade(alembic_config(db_url), "head")
    engine = create_db_engine(db_url)
    yield engine
    engine.dispose()
