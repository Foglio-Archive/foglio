"""DB-level integrity rules from 04. SQLite DB 설계 §4-5, checked against the migrated schema."""

from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    EmailOtp,
    FavoriteArtist,
    Genre,
    Movie,
    MovieCredit,
    MovieGenre,
    Notification,
    Person,
    User,
    UserGenre,
    UserMovieRecord,
    UserProvider,
)
from app.models import Session as LoginSession

NOW = "2026-12-10T00:00:00Z"
TODAY = "2026-12-10"


@pytest.fixture
def db(migrated_engine):
    with Session(migrated_engine) as session:
        session.add_all([user("u1", "a@example.com"), user("u2", "b@example.com")])
        session.add_all([movie(1), movie(2)])
        session.add(Person(id=100, name="감독", metadata_updated_at=NOW))
        session.commit()
        yield session


def user(uid: str, email: str, **kw) -> User:
    fields = dict(
        id=uid, email=email, password_hash="x", nickname="nick", created_at=NOW, updated_at=NOW
    )
    return User(**(fields | kw))


def movie(mid: int, **kw) -> Movie:
    return Movie(id=mid, title="영화", original_title="Movie", metadata_updated_at=NOW, **kw)


def watched(uid: str, mid: int, number: int, **kw) -> UserMovieRecord:
    fields = dict(
        user_id=uid,
        movie_id=mid,
        status="watched",
        ticket_id=str(uuid4()),
        ticket_number=number,
        watched_at=NOW,
        watched_date=TODAY,
        updated_at=NOW,
    )
    return UserMovieRecord(**(fields | kw))


def bookmarked(uid: str, mid: int, **kw) -> UserMovieRecord:
    fields = dict(user_id=uid, movie_id=mid, status="bookmarked", bookmarked_at=NOW, updated_at=NOW)
    return UserMovieRecord(**(fields | kw))


def otp(**kw) -> EmailOtp:
    fields = dict(
        id=str(uuid4()),
        email="a@example.com",
        code_mac="mac",
        created_at=NOW,
        expires_at=NOW,
        resend_after=NOW,
    )
    return EmailOtp(**(fields | kw))


def login(token: str, uid: str = "u1") -> LoginSession:
    return LoginSession(
        id=str(uuid4()), user_id=uid, token_hash=token, created_at=NOW, expires_at=NOW
    )


def notification(mid: int = 1, artist: int = 1, watchlist: int = 0) -> Notification:
    return Notification(
        id=str(uuid4()),
        user_id="u1",
        movie_id=mid,
        artist_reason=artist,
        watchlist_reason=watchlist,
        created_at=NOW,
    )


def assert_rejected(db: Session, *rows) -> None:
    db.add_all(rows)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def assert_accepted(db: Session, *rows) -> None:
    db.add_all(rows)
    db.flush()
    db.rollback()


def raw_rejected(db: Session, sql: str, **params) -> None:
    with pytest.raises(IntegrityError):
        db.execute(text(sql), params)
    db.rollback()


# --- users / sessions / OTP -------------------------------------------------


def test_user_defaults(db) -> None:
    row = db.get(User, "u1")
    assert (row.avatar_id, row.onboarding_completed, row.next_ticket_no) == (1, 0, 1)


def test_duplicate_email_rejected(db) -> None:
    assert_rejected(db, user("u3", "a@example.com"))


@pytest.mark.parametrize(
    "field,value", [("avatar_id", 0), ("avatar_id", 9), ("onboarding_completed", 2)]
)
def test_user_checks(db, field, value) -> None:
    assert_rejected(db, user("u3", "c@example.com", **{field: value}))


def test_session_token_hash_unique(db) -> None:
    assert_rejected(db, login("same"), login("same"))


def test_otp_proof_hash_unique_but_nullable(db) -> None:
    assert_accepted(db, otp(), otp())  # many challenges without proof
    assert_rejected(db, otp(proof_hash="p"), otp(proof_hash="p"))


def test_otp_attempts_range(db) -> None:
    assert_accepted(db, otp(attempts=5))
    assert_rejected(db, otp(attempts=6))


# --- foreign keys -------------------------------------------------------------


def test_fk_violations_rejected(db) -> None:
    assert_rejected(db, login("t", uid="nobody"))
    assert_rejected(db, UserGenre(user_id="u1", genre_id=999999))
    assert_rejected(db, UserProvider(user_id="u1", provider_code="unknown_ott"))
    assert_rejected(db, watched("u1", 999, 1))


def test_delete_user_cascades(db) -> None:
    db.add_all(
        [
            login("t"),
            UserGenre(user_id="u1", genre_id=18),
            UserProvider(user_id="u1", provider_code="netflix"),
            watched("u1", 1, 1),
            FavoriteArtist(user_id="u1", person_id=100, added_at=NOW),
            notification(),
        ]
    )
    db.commit()
    db.execute(delete(User).where(User.id == "u1"))
    db.commit()
    for model in (LoginSession, UserGenre, UserProvider, UserMovieRecord, FavoriteArtist):
        assert db.scalars(select(model).where(model.user_id == "u1")).all() == []
    assert db.scalars(select(Notification)).all() == []


def test_delete_movie_restricted_by_records(db) -> None:
    db.add(watched("u1", 1, 1))
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(delete(Movie).where(Movie.id == 1))
    db.rollback()


def test_delete_movie_cascades_genres_and_credits(db) -> None:
    db.add_all(
        [
            MovieGenre(movie_id=2, genre_id=18, position=0),
            MovieCredit(movie_id=2, person_id=100, role="director"),
        ]
    )
    db.commit()
    db.execute(delete(Movie).where(Movie.id == 2))
    db.commit()
    assert db.scalars(select(MovieGenre)).all() == []
    assert db.scalars(select(MovieCredit)).all() == []


def test_genre_restrict_and_primary_genre_set_null(db) -> None:
    db.add(UserGenre(user_id="u1", genre_id=28))
    db.add(movie(3, primary_genre_id=37))
    db.commit()

    with pytest.raises(IntegrityError):
        db.execute(delete(Genre).where(Genre.id == 28))  # referenced by user_genres
    db.rollback()

    db.execute(delete(Genre).where(Genre.id == 37))  # only movies.primary_genre_id
    db.commit()
    assert db.get(Movie, 3).primary_genre_id is None


def test_delete_person_restricted(db) -> None:
    db.add(FavoriteArtist(user_id="u1", person_id=100, added_at=NOW))
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(delete(Person).where(Person.id == 100))
    db.rollback()


# --- composite PK / UNIQUE ------------------------------------------------------


def test_composite_primary_keys(db) -> None:
    assert_rejected(db, UserGenre(user_id="u1", genre_id=18), UserGenre(user_id="u1", genre_id=18))
    assert_rejected(
        db,
        UserProvider(user_id="u1", provider_code="netflix"),
        UserProvider(user_id="u1", provider_code="netflix"),
    )
    assert_rejected(
        db,
        FavoriteArtist(user_id="u1", person_id=100, added_at=NOW),
        FavoriteArtist(user_id="u1", person_id=100, added_at=NOW),
    )
    assert_rejected(
        db,
        MovieGenre(movie_id=1, genre_id=18, position=0),
        MovieGenre(movie_id=1, genre_id=18, position=1),
    )


def test_movie_credit_same_person_multiple_roles(db) -> None:
    assert_accepted(
        db,
        MovieCredit(movie_id=1, person_id=100, role="director"),
        MovieCredit(movie_id=1, person_id=100, role="actor", cast_order=0),
    )
    assert_rejected(
        db,
        MovieCredit(movie_id=1, person_id=100, role="actor"),
        MovieCredit(movie_id=1, person_id=100, role="actor"),
    )
    assert_rejected(db, MovieCredit(movie_id=1, person_id=100, role="writer"))


# --- watched / bookmarked / ticket / rating -------------------------------------


def test_one_record_per_user_movie(db) -> None:
    # Watched and bookmarked cannot coexist: same PK.
    assert_rejected(db, watched("u1", 1, 1), bookmarked("u1", 1))


def test_valid_watched_and_bookmarked(db) -> None:
    assert_accepted(db, watched("u1", 1, 1, rating_half=9), bookmarked("u1", 2))


@pytest.mark.parametrize(
    "row",
    [
        lambda: watched("u1", 1, 1, bookmarked_at=NOW),
        lambda: watched("u1", 1, 1, ticket_id=None),
        lambda: watched("u1", 1, None),
        lambda: watched("u1", 1, 1, watched_date=None),
        lambda: bookmarked("u1", 1, ticket_id=str(uuid4())),
        lambda: bookmarked("u1", 1, ticket_number=1),
        lambda: bookmarked("u1", 1, watched_date=TODAY),
        lambda: bookmarked("u1", 1, rating_half=8),
        lambda: bookmarked("u1", 1, bookmarked_at=None),
        lambda: watched("u1", 1, 1, status="liked"),
    ],
    ids=[
        "watched+bookmarked_at",
        "watched-no-ticket-id",
        "watched-no-ticket-number",
        "watched-no-date",
        "bookmarked+ticket-id",
        "bookmarked+ticket-number",
        "bookmarked+watched-date",
        "bookmarked+rating",
        "bookmarked-no-time",
        "unknown-status",
    ],
)
def test_record_status_shape(db, row) -> None:
    assert_rejected(db, row())


def test_ticket_number_unique_per_user(db) -> None:
    assert_rejected(db, watched("u1", 1, 1), watched("u1", 2, 1))
    assert_accepted(db, watched("u1", 1, 1), watched("u2", 1, 1))
    assert_rejected(db, watched("u1", 1, 0))


def test_ticket_id_unique(db) -> None:
    tid = str(uuid4())
    assert_rejected(db, watched("u1", 1, 1, ticket_id=tid), watched("u2", 1, 1, ticket_id=tid))


@pytest.mark.parametrize("value", [1, 10])
def test_rating_half_bounds_accepted(db, value) -> None:
    assert_accepted(db, watched("u1", 1, 1, rating_half=value))


@pytest.mark.parametrize("value", [0, 11, -1, 4.5, "abc"])
def test_rating_half_rejected(db, value) -> None:
    raw_rejected(
        db,
        "INSERT INTO user_movie_records (user_id, movie_id, status, ticket_id, ticket_number, "
        "watched_at, watched_date, rating_half, updated_at) "
        "VALUES ('u1', 1, 'watched', :tid, 1, :now, :today, :rating, :now)",
        tid=str(uuid4()),
        now=NOW,
        today=TODAY,
        rating=value,
    )


# --- notifications --------------------------------------------------------------


def test_notification_unique_per_user_movie(db) -> None:
    assert_rejected(db, notification(1), notification(1, artist=0, watchlist=1))
    assert_accepted(db, notification(1), notification(2))


@pytest.mark.parametrize("artist,watchlist", [(0, 0), (2, 0), (0, 2)])
def test_notification_reason_flags(db, artist, watchlist) -> None:
    assert_rejected(db, notification(artist=artist, watchlist=watchlist))


# --- movies ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "field,value", [("runtime_minutes", -1), ("rating_10", 10.5), ("vote_count", -1)]
)
def test_movie_checks(db, field, value) -> None:
    assert_rejected(db, movie(9, **{field: value}))
