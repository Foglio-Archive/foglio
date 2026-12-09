import warnings

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError

from app.core.db import Base, create_db_engine
from app.core.migrations import alembic_config

TABLES = {
    "users",
    "sessions",
    "email_otps",
    "genres",
    "providers",
    "user_genres",
    "user_providers",
    "movies",
    "people",
    "movie_genres",
    "movie_credits",
    "user_movie_records",
    "favorite_artists",
    "notifications",
    "batch_state",
}

INDEXES = {
    "idx_sessions_user_expires",
    "idx_sessions_expires",
    "idx_email_otps_email_created",
    "idx_email_otps_expires",
    "idx_records_watched",
    "idx_records_bookmarked",
    "idx_records_movie_status",
    "idx_movie_genres_genre_movie",
    "idx_movie_credits_person_movie_role",
    "idx_favorite_artists_user_added",
    "idx_favorite_artists_person_user",
    "idx_notifications_user_created",
    "idx_notifications_user_read_created",
}

# fmt: off
# SQLite reflection drops DESC expressions, so these are checked by DDL text instead.
DESC_INDEXES = {
    "idx_email_otps_email_created": (
        "email_otps",
        [("email", 0), ("created_at", 1)],
    ),
    "idx_records_watched": (
        "user_movie_records",
        [("user_id", 0), ("status", 0), ("watched_date", 1), ("watched_at", 1), ("movie_id", 0)],
    ),
    "idx_records_bookmarked": (
        "user_movie_records",
        [("user_id", 0), ("status", 0), ("bookmarked_at", 1)],
    ),
    "idx_favorite_artists_user_added": (
        "favorite_artists",
        [("user_id", 0), ("added_at", 1)],
    ),
    "idx_notifications_user_created": (
        "notifications",
        [("user_id", 0), ("created_at", 1)],
    ),
    "idx_notifications_user_read_created": (
        "notifications",
        [("user_id", 0), ("read_at", 0), ("created_at", 1)],
    ),
}
"""index name -> (table, [(column, desc)] in key order); desc is PRAGMA index_xinfo's flag."""

GENRE_IDS = {
    28, 12, 16, 35, 80, 99, 18, 10751, 14, 36,
    27, 10402, 9648, 10749, 878, 10770, 53, 10752, 37,
}
# fmt: on
PROVIDER_CODES = {
    "netflix",
    "disney_plus",
    "wavve",
    "watcha",
    "tving",
    "coupang_play",
    "apple_tv",
    "prime_video",
}


def business_tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def current_rev(engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def catalog(engine) -> tuple[list, list]:
    with engine.connect() as conn:
        genres = conn.execute(text("SELECT id, name_ko, name_en FROM genres")).all()
        providers = conn.execute(
            text(
                "SELECT code, name, tmdb_provider_ids_json, logo_path, available_for_filter "
                "FROM providers"
            )
        ).all()
    return genres, providers


def test_fresh_migration_creates_15_tables(migrated_engine) -> None:
    assert business_tables(migrated_engine) == TABLES
    assert current_rev(migrated_engine) == "0001"


def test_indexes_created(migrated_engine) -> None:
    with migrated_engine.connect() as conn:
        names = set(conn.scalars(text("SELECT name FROM sqlite_master WHERE type = 'index'")).all())
    assert INDEXES <= names


@pytest.mark.parametrize("name", sorted(DESC_INDEXES))
def test_desc_index_definition(migrated_engine, name) -> None:
    table, expected = DESC_INDEXES[name]
    with migrated_engine.connect() as conn:
        actual_table = conn.scalar(
            text("SELECT tbl_name FROM sqlite_master WHERE type = 'index' AND name = :n"),
            {"n": name},
        )
        # index_xinfo rows: (seqno, cid, name, desc, coll, key); key=1 are the indexed columns.
        rows = conn.exec_driver_sql(f'PRAGMA index_xinfo("{name}")').all()
    key_columns = [(r[2], r[3]) for r in sorted(rows) if r[5] == 1]
    assert actual_table == table
    assert key_columns == expected


def test_genre_seed(migrated_engine) -> None:
    genres, _ = catalog(migrated_engine)
    assert len(genres) == 19
    assert {g.id for g in genres} == GENRE_IDS
    assert (878, "SF", "Science Fiction") in genres


def test_provider_seed(migrated_engine) -> None:
    _, providers = catalog(migrated_engine)
    assert len(providers) == 8
    assert {p.code for p in providers} == PROVIDER_CODES
    # Unverified TMDB mapping: empty ids, no logo, not filterable.
    assert {(p.tmdb_provider_ids_json, p.logo_path, p.available_for_filter) for p in providers} == {
        ("[]", None, 0)
    }


def test_upgrade_rerun_is_noop(migrated_engine, db_url) -> None:
    before = catalog(migrated_engine)
    command.upgrade(alembic_config(db_url), "head")
    assert catalog(migrated_engine) == before
    assert current_rev(migrated_engine) == "0001"


def test_downgrade_and_reupgrade(migrated_engine, db_url) -> None:
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "base")
    assert business_tables(migrated_engine) == set()
    assert current_rev(migrated_engine) is None

    command.upgrade(cfg, "head")
    genres, providers = catalog(migrated_engine)
    assert business_tables(migrated_engine) == TABLES
    assert (len(genres), len(providers)) == (19, 8)


def test_failed_migration_rolls_back_entirely(db_url) -> None:
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (x)"))  # collides with revision 0001

    with pytest.raises(OperationalError):
        command.upgrade(alembic_config(db_url), "head")

    assert set(inspect(engine).get_table_names()) == {"users"}
    assert current_rev(engine) is None
    engine.dispose()


def test_models_match_migration(migrated_engine) -> None:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="autogenerate skipping")
        with migrated_engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    # DESC indexes show up as remove/add pairs (reflection limit); test_indexes_created covers them.
    real = [d for d in diff if not (d[0].endswith("_index") and d[1].name in DESC_INDEXES)]
    assert real == []
