"""initial schema and catalog seed

15 tables, indexes and constraints per "04. SQLite DB 및 ERD 설계 v1.1",
plus the fixed TMDB genre (19) and OTT provider (8) catalog.

Revision ID: 0001
Revises:
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen seed data: migrations must not import app code that can change later.
GENRES = [
    (28, "액션", "Action"),
    (12, "모험", "Adventure"),
    (16, "애니메이션", "Animation"),
    (35, "코미디", "Comedy"),
    (80, "범죄", "Crime"),
    (99, "다큐멘터리", "Documentary"),
    (18, "드라마", "Drama"),
    (10751, "가족", "Family"),
    (14, "판타지", "Fantasy"),
    (36, "역사", "History"),
    (27, "공포", "Horror"),
    (10402, "음악", "Music"),
    (9648, "미스터리", "Mystery"),
    (10749, "로맨스", "Romance"),
    (878, "SF", "Science Fiction"),
    (10770, "TV 영화", "TV Movie"),
    (53, "스릴러", "Thriller"),
    (10752, "전쟁", "War"),
    (37, "서부", "Western"),
]

# TMDB provider IDs and logos are unverified: [] / NULL / not filterable until checked
# against a real KR /watch/providers response.
PROVIDERS = [
    ("netflix", "넷플릭스"),
    ("disney_plus", "디즈니+"),
    ("wavve", "웨이브"),
    ("watcha", "왓챠"),
    ("tving", "티빙"),
    ("coupang_play", "쿠팡플레이"),
    ("apple_tv", "애플 TV+"),
    ("prime_video", "아마존 프라임 비디오"),
]


def _seed_catalog() -> None:
    genres = sa.table(
        "genres", sa.column("id", sa.Integer), sa.column("name_ko"), sa.column("name_en")
    )
    providers = sa.table(
        "providers",
        sa.column("code"),
        sa.column("name"),
        sa.column("tmdb_provider_ids_json"),
        sa.column("logo_path"),
        sa.column("available_for_filter", sa.Integer),
    )
    # ON CONFLICT DO NOTHING: re-running the seed never duplicates or overwrites rows.
    op.execute(
        sqlite_insert(genres)
        .values([{"id": i, "name_ko": ko, "name_en": en} for i, ko, en in GENRES])
        .on_conflict_do_nothing()
    )
    op.execute(
        sqlite_insert(providers)
        .values(
            [
                {
                    "code": code,
                    "name": name,
                    "tmdb_provider_ids_json": "[]",
                    "logo_path": None,
                    "available_for_filter": 0,
                }
                for code, name in PROVIDERS
            ]
        )
        .on_conflict_do_nothing()
    )


def upgrade() -> None:
    op.create_table(
        "batch_state",
        sa.Column("job_name", sa.Text(), nullable=False),
        sa.Column("last_success_date", sa.Text(), nullable=True),
        sa.Column("lease_until", sa.Text(), nullable=True),
        sa.Column("lease_token", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("job_name", name=op.f("pk_batch_state")),
    )
    op.create_table(
        "email_otps",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("code_mac", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("resend_after", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("verified_at", sa.Text(), nullable=True),
        sa.Column("invalidated_at", sa.Text(), nullable=True),
        sa.Column("proof_hash", sa.Text(), nullable=True),
        sa.Column("proof_expires_at", sa.Text(), nullable=True),
        sa.Column("consumed_at", sa.Text(), nullable=True),
        sa.CheckConstraint("attempts BETWEEN 0 AND 5", name=op.f("ck_email_otps_attempts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_otps")),
        sa.UniqueConstraint("proof_hash", name=op.f("uq_email_otps_proof_hash")),
    )
    op.create_index("idx_email_otps_expires", "email_otps", ["expires_at"])

    op.create_table(
        "genres",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("name_ko", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_genres")),
    )
    op.create_table(
        "people",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("original_name", sa.Text(), nullable=True),
        sa.Column("profile_path", sa.Text(), nullable=True),
        sa.Column("metadata_updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_people")),
    )
    op.create_table(
        "providers",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "tmdb_provider_ids_json", sa.Text(), server_default=sa.text("'[]'"), nullable=False
        ),
        sa.Column("logo_path", sa.Text(), nullable=True),
        sa.Column(
            "available_for_filter", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.CheckConstraint(
            "available_for_filter IN (0, 1)", name=op.f("ck_providers_available_for_filter")
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_providers")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("nickname", sa.Text(), nullable=False),
        sa.Column("avatar_id", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "onboarding_completed", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("next_ticket_no", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("avatar_id BETWEEN 1 AND 8", name=op.f("ck_users_avatar_id")),
        sa.CheckConstraint("next_ticket_no >= 1", name=op.f("ck_users_next_ticket_no")),
        sa.CheckConstraint(
            "onboarding_completed IN (0, 1)", name=op.f("ck_users_onboarding_completed")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "favorite_artists",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_favorite_artists_person_id_people"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_favorite_artists_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "person_id", name=op.f("pk_favorite_artists")),
    )
    op.create_index(
        "idx_favorite_artists_person_user", "favorite_artists", ["person_id", "user_id"]
    )

    op.create_table(
        "movies",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("original_title", sa.Text(), nullable=False),
        sa.Column("release_date", sa.Text(), nullable=True),
        sa.Column("kr_release_date", sa.Text(), nullable=True),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("backdrop_path", sa.Text(), nullable=True),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("runtime_minutes", sa.Integer(), nullable=True),
        sa.Column("rating_10", sa.Float(), nullable=True),
        sa.Column("vote_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("popularity", sa.Float(), nullable=True),
        sa.Column("primary_genre_id", sa.Integer(), nullable=True),
        sa.Column("certification", sa.Text(), nullable=True),
        sa.Column("metadata_updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("rating_10 BETWEEN 0 AND 10", name=op.f("ck_movies_rating_10")),
        sa.CheckConstraint("runtime_minutes >= 0", name=op.f("ck_movies_runtime_minutes")),
        sa.CheckConstraint("vote_count >= 0", name=op.f("ck_movies_vote_count")),
        sa.ForeignKeyConstraint(
            ["primary_genre_id"],
            ["genres.id"],
            name=op.f("fk_movies_primary_genre_id_genres"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_movies")),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("revoked_at", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_index("idx_sessions_expires", "sessions", ["expires_at"])
    op.create_index("idx_sessions_user_expires", "sessions", ["user_id", "expires_at"])

    op.create_table(
        "user_genres",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("genre_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["genre_id"],
            ["genres.id"],
            name=op.f("fk_user_genres_genre_id_genres"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_genres_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "genre_id", name=op.f("pk_user_genres")),
    )
    op.create_table(
        "user_providers",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("provider_code", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["provider_code"],
            ["providers.code"],
            name=op.f("fk_user_providers_provider_code_providers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_providers_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "provider_code", name=op.f("pk_user_providers")),
    )
    op.create_table(
        "movie_credits",
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("cast_order", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "role IN ('actor', 'director', 'other')", name=op.f("ck_movie_credits_role")
        ),
        sa.CheckConstraint("cast_order >= 0", name=op.f("ck_movie_credits_cast_order")),
        sa.ForeignKeyConstraint(
            ["movie_id"],
            ["movies.id"],
            name=op.f("fk_movie_credits_movie_id_movies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_movie_credits_person_id_people"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("movie_id", "person_id", "role", name=op.f("pk_movie_credits")),
    )
    op.create_index(
        "idx_movie_credits_person_movie_role", "movie_credits", ["person_id", "movie_id", "role"]
    )

    op.create_table(
        "movie_genres",
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("genre_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("position >= 0", name=op.f("ck_movie_genres_position")),
        sa.ForeignKeyConstraint(
            ["genre_id"],
            ["genres.id"],
            name=op.f("fk_movie_genres_genre_id_genres"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["movie_id"],
            ["movies.id"],
            name=op.f("fk_movie_genres_movie_id_movies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("movie_id", "genre_id", name=op.f("pk_movie_genres")),
    )
    op.create_index("idx_movie_genres_genre_movie", "movie_genres", ["genre_id", "movie_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("artist_reason", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("watchlist_reason", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("read_at", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "artist_reason + watchlist_reason >= 1", name=op.f("ck_notifications_has_reason")
        ),
        sa.CheckConstraint("artist_reason IN (0, 1)", name=op.f("ck_notifications_artist_reason")),
        sa.CheckConstraint(
            "watchlist_reason IN (0, 1)", name=op.f("ck_notifications_watchlist_reason")
        ),
        sa.ForeignKeyConstraint(
            ["movie_id"],
            ["movies.id"],
            name=op.f("fk_notifications_movie_id_movies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint("user_id", "movie_id", name=op.f("uq_notifications_user_id_movie_id")),
    )
    op.create_table(
        "user_movie_records",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("movie_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("bookmarked_at", sa.Text(), nullable=True),
        sa.Column("ticket_id", sa.Text(), nullable=True),
        sa.Column("ticket_number", sa.Integer(), nullable=True),
        sa.Column("watched_at", sa.Text(), nullable=True),
        sa.Column("watched_date", sa.Text(), nullable=True),
        sa.Column("rating_half", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint(
            """
(status = 'watched' AND bookmarked_at IS NULL
  AND ticket_id IS NOT NULL AND ticket_number IS NOT NULL
  AND watched_at IS NOT NULL AND watched_date IS NOT NULL)
OR
(status = 'bookmarked' AND bookmarked_at IS NOT NULL
  AND ticket_id IS NULL AND ticket_number IS NULL
  AND watched_at IS NULL AND watched_date IS NULL
  AND rating_half IS NULL)
""",
            name=op.f("ck_user_movie_records_status_shape"),
        ),
        sa.CheckConstraint(
            "rating_half IS NULL OR "
            "(typeof(rating_half) = 'integer' AND rating_half BETWEEN 1 AND 10)",
            name=op.f("ck_user_movie_records_rating_half"),
        ),
        sa.CheckConstraint(
            "status IN ('watched', 'bookmarked')", name=op.f("ck_user_movie_records_status")
        ),
        sa.CheckConstraint("ticket_number > 0", name=op.f("ck_user_movie_records_ticket_number")),
        sa.ForeignKeyConstraint(
            ["movie_id"],
            ["movies.id"],
            name=op.f("fk_user_movie_records_movie_id_movies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_movie_records_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "movie_id", name=op.f("pk_user_movie_records")),
        sa.UniqueConstraint("ticket_id", name=op.f("uq_user_movie_records_ticket_id")),
        sa.UniqueConstraint(
            "user_id", "ticket_number", name=op.f("uq_user_movie_records_user_id_ticket_number")
        ),
    )
    op.create_index("idx_records_movie_status", "user_movie_records", ["movie_id", "status"])

    # Descending indexes (autogenerate cannot reflect these on SQLite, so they are explicit).
    op.create_index(
        "idx_email_otps_email_created", "email_otps", ["email", sa.text("created_at DESC")]
    )
    op.create_index(
        "idx_records_watched",
        "user_movie_records",
        ["user_id", "status", sa.text("watched_date DESC"), sa.text("watched_at DESC"), "movie_id"],
    )
    op.create_index(
        "idx_records_bookmarked",
        "user_movie_records",
        ["user_id", "status", sa.text("bookmarked_at DESC")],
    )
    op.create_index(
        "idx_favorite_artists_user_added", "favorite_artists", ["user_id", sa.text("added_at DESC")]
    )
    op.create_index(
        "idx_notifications_user_created", "notifications", ["user_id", sa.text("created_at DESC")]
    )
    op.create_index(
        "idx_notifications_user_read_created",
        "notifications",
        ["user_id", "read_at", sa.text("created_at DESC")],
    )

    _seed_catalog()


def downgrade() -> None:
    # Children before parents; indexes are dropped with their tables.
    op.drop_table("user_movie_records")
    op.drop_table("notifications")
    op.drop_table("movie_genres")
    op.drop_table("movie_credits")
    op.drop_table("user_providers")
    op.drop_table("user_genres")
    op.drop_table("sessions")
    op.drop_table("movies")
    op.drop_table("favorite_artists")
    op.drop_table("users")
    op.drop_table("providers")
    op.drop_table("people")
    op.drop_table("genres")
    op.drop_table("email_otps")
    op.drop_table("batch_state")
