"""FGL-05: people APIs, DB snapshots and the verified OTT mapping sync."""

import json
import sqlite3

import pytest
from sqlalchemy import func, select, update

from app.clients.tmdb import TmdbError
from app.core import clock as clock_module
from app.core.config import settings
from app.core.db import SessionLocal
from app.models import (
    FavoriteArtist,
    Movie,
    MovieCredit,
    MovieGenre,
    Person,
    Provider,
    UserProvider,
)
from app.services import providers as provider_sync
from app.services.snapshots import refresh_movie_snapshot
from tests.conftest import onboarded_client, tmdb_movie
from tests.test_movies import add_record, kr_release, movie_detail, rd, user_id

# --- people ---------------------------------------------------------------------------------

PERSON = {
    "id": 525,
    "name": "Christopher Nolan",
    "known_for_department": "Directing",
    "birthday": "1970-07-30",
    "place_of_birth": "London, England, UK",
    "biography": "",
    "profile_path": "/nolan.jpg",
}


def credits_payload():
    return {
        "cast": [
            {**tmdb_movie(1, release_date="2010-07-16"), "character": "Himself"},
            {**tmdb_movie(1, release_date="2010-07-16"), "character": "Himself"},
            {**tmdb_movie(1, release_date="2010-07-16"), "character": "Narrator"},
            {**tmdb_movie(9, adult=True), "character": "x"},
        ],
        "crew": [
            {**tmdb_movie(1, release_date="2010-07-16"), "job": "Director"},
            {**tmdb_movie(1, release_date="2010-07-16"), "job": "Writer"},
            {**tmdb_movie(2, release_date="2014-11-05"), "job": "Director"},
            {**tmdb_movie(3, release_date=""), "job": "Producer"},
            {**tmdb_movie(3, release_date=""), "job": "Producer"},
        ],
    }


@pytest.fixture
def client(mail, fake_tmdb):
    fake_tmdb.route("/person/525", PERSON)
    fake_tmdb.route("/person/525/movie_credits", credits_payload())
    return onboarded_client(mail)


def test_person_detail(client, mail, fake_tmdb):
    body = client.get("/api/people/525").json()
    assert set(body) == {
        "id", "name", "original_name", "profile_url", "roles", "birthday", "birthplace",
        "biography", "favorite", "available_roles",
    }  # fmt: skip
    # FGL-08-R1: roles come from the filmography (acted in movie 1 too), like favorite cards
    assert body["roles"] == ["director", "actor"] and body["available_roles"] == [
        "actor",
        "director",
        "other",
    ]
    assert body["profile_url"] == "https://image.tmdb.org/t/p/w185/nolan.jpg"
    assert body["biography"] is None and body["birthday"] == "1970-07-30"
    assert body["favorite"] is False


def test_person_favorite_is_per_user(client, mail, fake_tmdb):
    other = onboarded_client(mail)
    now = clock_module.to_db(clock_module.now())
    with SessionLocal() as db:
        db.merge(Person(id=525, name="Nolan", metadata_updated_at=now))
        db.flush()
        db.add(FavoriteArtist(user_id=user_id(client), person_id=525, added_at=now))
        db.commit()
    assert client.get("/api/people/525").json()["favorite"] is True
    assert other.get("/api/people/525").json()["favorite"] is False


def test_filmography_merges_roles_per_movie(client):
    body = client.get("/api/people/525/movies").json()
    by_id = {i["movie"]["id"]: i for i in body["items"]}
    assert list(by_id) == [2, 1, 3]  # release_desc, undated last; adult movie 9 removed
    assert by_id[1]["roles"] == ["actor", "director", "other"]
    assert by_id[1]["characters"] == ["Himself", "Narrator"]
    assert by_id[1]["jobs"] == ["Director", "Writer"]
    assert by_id[3]["roles"] == ["other"] and by_id[3]["jobs"] == ["Producer"]
    assert body["total"] == 3 and body["truncated"] is False


@pytest.mark.parametrize(
    ("query", "ids"),
    [
        ("role=actor", [1]),
        ("role=director", [2, 1]),
        ("role=other", [1, 3]),
        ("sort=release_asc", [1, 2, 3]),
        ("sort=popular", [3, 2, 1]),
    ],
)
def test_filmography_filters_and_sorts(client, query, ids):
    body = client.get(f"/api/people/525/movies?{query}").json()
    assert [i["movie"]["id"] for i in body["items"]] == ids


def test_filmography_watched_filter_before_pagination(client):
    add_record(user_id(client), 2, "watched", rating_half=8)
    add_record(user_id(client), 3, "bookmarked")
    yes = client.get("/api/people/525/movies?watched=yes").json()
    assert [i["movie"]["id"] for i in yes["items"]] == [2] and yes["total"] == 1
    assert yes["items"][0]["movie"]["personal_rating"] == 4.0
    no = client.get("/api/people/525/movies?watched=no&page_size=1").json()
    assert [i["movie"]["id"] for i in no["items"]] == [1]
    assert no["total"] == 2 and no["total_pages"] == 2 and no["has_next"] is True


def test_person_not_found_and_bad_ids(client, fake_tmdb):
    assert client.get("/api/people/404404").json()["error"]["code"] == "NOT_FOUND"
    assert client.get("/api/people/0").status_code == 422
    assert client.get("/api/people/525/movies?role=writer").status_code == 422
    fake_tmdb.route("/person/525/movie_credits", {"cast": "oops"})
    assert client.get("/api/people/525/movies").status_code == 502


# --- snapshots ------------------------------------------------------------------------------

MOVIE_ID = 880001


def counts(db):
    return (
        db.scalar(
            select(func.count()).select_from(MovieGenre).where(MovieGenre.movie_id == MOVIE_ID)
        ),
        db.scalar(
            select(func.count()).select_from(MovieCredit).where(MovieCredit.movie_id == MOVIE_ID)
        ),
    )


def route_snapshot(fake, base=None, release=None):
    fake.route(f"/movie/{MOVIE_ID}", base or movie_detail(MOVIE_ID))
    fake.route(f"/movie/{MOVIE_ID}/release_dates", release or kr_release(rd(3, cert="12")))


def test_snapshot_is_atomic_and_idempotent(fake_tmdb):
    route_snapshot(fake_tmdb)
    with SessionLocal() as db:
        refresh_movie_snapshot(db, MOVIE_ID)
        refresh_movie_snapshot(db, MOVIE_ID)
        movie = db.get(Movie, MOVIE_ID)
        assert (movie.title, movie.kr_release_date, movie.certification) == (
            f"영화 {MOVIE_ID}",
            "2014-11-06",
            "12",
        )
        assert movie.primary_genre_id == 878 and movie.rating_10 == 8.6
        assert counts(db) == (2, 11)  # 2 genres; 1 director + 10 cast
        assert db.get(Person, 500).name == "감독"

    # A later complete response replaces relations (genre removed, cast shrunk).
    smaller = movie_detail(MOVIE_ID, genres=[{"id": 18, "name": "드라마"}])
    smaller["credits"]["cast"] = smaller["credits"]["cast"][-2:]
    route_snapshot(fake_tmdb, base=smaller)
    from app.core.cache import cache

    cache.clear()
    with SessionLocal() as db:
        refresh_movie_snapshot(db, MOVIE_ID)
        assert counts(db) == (1, 3)
        assert db.get(Movie, MOVIE_ID).primary_genre_id == 18


def test_partial_failure_keeps_existing_snapshot(fake_tmdb):
    route_snapshot(fake_tmdb)
    with SessionLocal() as db:
        refresh_movie_snapshot(db, MOVIE_ID)
        before = counts(db)
    from app.core.cache import cache

    cache.clear()
    route_snapshot(fake_tmdb, release=(503, {}))
    with SessionLocal() as db, pytest.raises(TmdbError):
        refresh_movie_snapshot(db, MOVIE_ID)
    with SessionLocal() as db:
        assert counts(db) == before and db.get(Movie, MOVIE_ID).certification == "12"


def test_snapshot_fetch_holds_no_db_write_lock(fake_tmdb):
    db_path = settings.database_url.removeprefix("sqlite:///")
    seen = []

    def base(_params):
        conn = sqlite3.connect(db_path, timeout=0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")  # fails at once if a writer holds the lock
            conn.execute("ROLLBACK")
            seen.append("free")
        finally:
            conn.close()
        return movie_detail(MOVIE_ID)

    route_snapshot(fake_tmdb, base=base)
    with SessionLocal() as db:
        db.scalar(select(func.count()).select_from(Movie))  # an open read transaction
        refresh_movie_snapshot(db, MOVIE_ID)
    assert seen == ["free"]


# --- provider mapping sync ------------------------------------------------------------------

KR_LIST = {
    "results": [
        {"provider_id": 8, "provider_name": "Netflix", "logo_path": "/netflix.png"},
        {"provider_id": 1796, "provider_name": "Netflix Standard with Ads", "logo_path": "/a.png"},
    ]
}


@pytest.fixture
def restore_providers():
    with SessionLocal() as db:
        saved = [
            (p.code, p.tmdb_provider_ids_json, p.logo_path, p.available_for_filter)
            for p in db.scalars(select(Provider))
        ]
    yield
    with SessionLocal() as db:
        for code, ids, logo, available in saved:
            db.execute(
                update(Provider)
                .where(Provider.code == code)
                .values(tmdb_provider_ids_json=ids, logo_path=logo, available_for_filter=available)
            )
        db.commit()


LIVE_KR = {  # ids/names as in the live TMDB KR list (2026-12-10), plus unrelated entries
    "results": [
        {"provider_id": i, "provider_name": n, "logo_path": f"/{i}.png"}
        for i, n in [(8, "Netflix"), (11, "MUBI"), (97, "Watcha"), (119, "Amazon Prime Video"),
                     (337, "Disney Plus"), (350, "Apple TV"), (356, "wavve"),
                     (1796, "Netflix Standard with Ads"), (1883, "TVING")]
    ]
}  # fmt: skip


def test_verified_mapping_enables_seven_and_keeps_coupang_off(fake_tmdb, restore_providers):
    fake_tmdb.route("/watch/providers/movie", LIVE_KR)
    assert provider_sync.VERIFIED["netflix"] == [8]  # ad tier 1796 deliberately not mapped
    assert "coupang_play" not in provider_sync.VERIFIED
    with SessionLocal() as db:
        assert sorted(provider_sync.sync(db)) == sorted(
            ["netflix", "disney_plus", "wavve", "watcha", "tving", "apple_tv", "prime_video"]
        )
        assert provider_sync.sync(db) == []  # idempotent
        rows = {p.code: p for p in db.scalars(select(Provider))}
    assert {c: (json.loads(p.tmdb_provider_ids_json), p.available_for_filter)
            for c, p in rows.items()} == {
        "netflix": ([8], 1), "disney_plus": ([337], 1), "wavve": ([356], 1),
        "watcha": ([97], 1), "tving": ([1883], 1), "apple_tv": ([350], 1),
        "prime_video": ([119], 1), "coupang_play": ([], 0),
    }  # fmt: skip
    assert all(1796 not in json.loads(p.tmdb_provider_ids_json) for p in rows.values())
    assert rows["wavve"].logo_path == "/356.png"


def test_verified_mapping_sync_is_idempotent_and_keeps_subscriptions(
    mail, fake_tmdb, restore_providers
):
    client = onboarded_client(mail, providers=("netflix", "wavve"))
    fake_tmdb.route("/watch/providers/movie", KR_LIST)
    verified = {"netflix": [8], "wavve": [356]}  # 356 is not in the live list
    with SessionLocal() as db:
        assert provider_sync.sync(db, verified) == ["netflix"]
        assert provider_sync.sync(db, verified) == []  # second run changes nothing
        netflix, wavve = db.get(Provider, "netflix"), db.get(Provider, "wavve")
        assert (json.loads(netflix.tmdb_provider_ids_json), netflix.available_for_filter) == (
            [8],
            1,
        )
        assert netflix.logo_path == "/netflix.png"
        assert (wavve.tmdb_provider_ids_json, wavve.available_for_filter) == ("[]", 0)
        subs = set(
            db.scalars(
                select(UserProvider.provider_code).where(UserProvider.user_id == user_id(client))
            )
        )
    assert subs == {"netflix", "wavve"}
    assert fake_tmdb.params("/watch/providers/movie")[0]["watch_region"] == "KR"


def test_sync_outage_keeps_existing_mapping(fake_tmdb, restore_providers):
    fake_tmdb.route("/watch/providers/movie", KR_LIST)
    with SessionLocal() as db:
        provider_sync.sync(db, {"netflix": [8]})
    from app.core.cache import cache

    cache.clear()
    fake_tmdb.route("/watch/providers/movie", (503, {}))
    with SessionLocal() as db, pytest.raises(TmdbError):
        provider_sync.sync(db, {"netflix": [8]})
    with SessionLocal() as db:
        assert db.get(Provider, "netflix").available_for_filter == 1


def test_sync_cli_reports_upstream_error_without_traceback(fake_tmdb, capsys, restore_providers):
    fake_tmdb.route("/watch/providers/movie", (503, {}))
    assert provider_sync.main(["providers", "sync"]) == 1
    assert "UPSTREAM_UNAVAILABLE" in capsys.readouterr().err
    fake_tmdb.route("/watch/providers/movie", KR_LIST)
    from app.core.cache import cache

    cache.clear()
    assert provider_sync.main(["providers", "report"]) == 0
    assert "8\tNetflix" in capsys.readouterr().out
