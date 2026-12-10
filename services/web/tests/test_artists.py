"""FGL-08: favorite artists (03 §6, WF-10/14) and their links to people, filmography, home."""

import pytest
from sqlalchemy import delete, event, func, select
from sqlalchemy.orm import Session

from app.core import clock as clock_module
from app.core.cache import cache
from app.core.db import SessionLocal
from app.models import FavoriteArtist, Person, UserMovieRecord
from app.services import artists as artists_service
from tests.conftest import new_client, onboarded_client, register
from tests.test_auth import parallel
from tests.test_home import credits, ids, url
from tests.test_movies import add_record, user_id

NOLAN = 525


def person(fake, pid: int, name: str, *, cast=(), crew=(), **over) -> None:
    """TMDB /person and /person/{id}/movie_credits for one person."""
    raw = {"id": pid, "name": name, "known_for_department": "Directing",
           "profile_path": f"/pf{pid}.jpg"} | over  # fmt: skip
    fake.route(f"/person/{pid}", raw)
    fake.route(f"/person/{pid}/movie_credits", credits(cast=cast, crew=crew))


def put(client, pid=NOLAN):
    return client.put(f"/api/me/artists/{pid}")


def favorite(uid: str, pid=NOLAN) -> FavoriteArtist | None:
    with SessionLocal() as db:
        return db.get(FavoriteArtist, (uid, pid))


def stored(pid=NOLAN) -> Person | None:
    with SessionLocal() as db:
        return db.get(Person, pid)


def artist_ids(client, query="") -> list[int]:
    return [a["person"]["id"] for a in client.get(f"/api/me/artists?{query}").json()["items"]]


@pytest.fixture
def client(mail, fake_tmdb):
    person(fake_tmdb, NOLAN, "크리스토퍼 놀란", cast=(1,), crew=((1, "Director"), (2, "Director")))
    return onboarded_client(mail)


# --- PUT / DELETE ---------------------------------------------------------------------------


def test_first_put_stores_the_person_and_the_favorite(client):
    res = put(client)
    assert res.status_code == 200
    assert res.json() == {
        "person": {"id": NOLAN, "name": "크리스토퍼 놀란", "original_name": None,
                   "profile_url": "https://image.tmdb.org/t/p/w185/pf525.jpg",
                   "roles": ["director", "actor"]},
        "added_at": "2026-12-10T03:00:00Z",
        "watched_count": 0,
    }  # fmt: skip
    assert favorite(user_id(client)).added_at == "2026-12-10T03:00:00.000000Z"
    assert (stored().name, stored().profile_path) == ("크리스토퍼 놀란", "/pf525.jpg")


def test_repeat_put_keeps_added_at_and_refreshes_the_snapshot(client, fake_tmdb, clock):
    pid = 7001  # the shared test DB never stored this person
    with SessionLocal() as db:  # as a movie snapshot (credits) would have stored it
        now = clock_module.to_db(clock_module.now())
        db.add(Person(id=pid, name="옛 이름", original_name="Christopher Nolan",
                      metadata_updated_at=now))  # fmt: skip
        db.commit()
    person(fake_tmdb, pid, "크리스토퍼 놀란", cast=(1,), crew=((1, "Director"),))
    first = put(client, pid).json()
    clock.advance(hours=2)
    cache.clear()
    person(fake_tmdb, pid, "놀란", crew=((1, "Director"),), profile_path="/new.jpg")
    again = put(client, pid).json()
    assert again["added_at"] == first["added_at"] == "2026-12-10T03:00:00Z"
    assert again["person"]["name"] == "놀란" and again["person"]["roles"] == ["director"]
    assert again["person"]["original_name"] == "Christopher Nolan"  # not nulled by /person
    assert stored(pid).profile_path == "/new.jpg"


def test_concurrent_puts_leave_one_row(client):
    out = parallel(8, lambda: put(client))
    assert {r.status_code for r in out} == {200}
    assert len({r.json()["added_at"] for r in out}) == 1
    with SessionLocal() as db:
        mine = FavoriteArtist.user_id == user_id(client)
        assert db.scalar(select(func.count()).select_from(FavoriteArtist).where(mine)) == 1


def test_delete_only_removes_this_users_favorite(mail, client, fake_tmdb):
    other = onboarded_client(mail)
    put(client)
    put(other)
    add_record(user_id(client), 1, "watched", rating_half=8)
    calls = len(fake_tmdb.calls)
    path = f"/api/me/artists/{NOLAN}"
    assert client.delete(path).status_code == 204
    assert client.delete(path).status_code == 204  # repeat
    assert other.delete("/api/me/artists/999").status_code == 204  # never added
    assert len(fake_tmdb.calls) == calls  # no TMDB call
    assert favorite(user_id(client)) is None and favorite(user_id(other)) is not None
    assert stored() is not None  # people snapshot kept
    with SessionLocal() as db:
        assert db.get(UserMovieRecord, (user_id(client), 1)).rating_half == 8


def test_failure_inside_the_transaction_rolls_everything_back(client, fake_tmdb, monkeypatch):
    pid = 7002
    person(fake_tmdb, pid, "롤백")

    def boom(*_args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(artists_service, "_artist", boom)  # after person + favorite writes
    with pytest.raises(RuntimeError):
        put(client, pid)
    assert stored(pid) is None and favorite(user_id(client), pid) is None


@pytest.mark.parametrize(
    ("route", "status", "code"),
    [((404, {"status_code": 34}), 404, "NOT_FOUND"), ((503, {}), 503, "UPSTREAM_UNAVAILABLE"),
     ({"id": 1, "name": "다른 사람"}, 502, "UPSTREAM_ERROR"),
     ({"id": NOLAN, "name": "  "}, 502, "UPSTREAM_ERROR")],
    ids=["not-found", "outage", "wrong-id", "no-name"],
)  # fmt: skip
def test_tmdb_errors_write_nothing(client, fake_tmdb, route, status, code):
    put(client)
    before = (stored().name, stored().profile_path, favorite(user_id(client)).added_at)
    cache.clear()
    fake_tmdb.route(f"/person/{NOLAN}", route)
    res = put(client)
    assert res.status_code == status and res.json()["error"]["code"] == code
    assert (stored().name, stored().profile_path, favorite(user_id(client)).added_at) == before


def test_filmography_failure_is_not_registered(client, fake_tmdb):
    pid = 7003
    person(fake_tmdb, pid, "필모 오류")
    fake_tmdb.route(f"/person/{pid}/movie_credits", {"cast": "oops"})
    assert put(client, pid).status_code == 502
    assert stored(pid) is None and favorite(user_id(client), pid) is None


def test_put_race_answers_with_the_locked_row_and_survives_a_delete_after_commit(
    client, fake_tmdb, monkeypatch
):
    """A competing PUT commits while this one is outside the lock; a DELETE lands right
    after this commit. The response is the row seen under the lock (first added_at)."""
    pid = 7004
    person(fake_tmdb, pid, "경쟁")
    uid = user_id(client)
    early = "2026-12-10T01:00:00.000000Z"
    real = artists_service._locked_user
    armed = []

    def locked(db, user_id_):
        with SessionLocal() as other:
            other.add(Person(id=pid, name="경쟁", metadata_updated_at=early))
            other.flush()
            other.add(FavoriteArtist(user_id=uid, person_id=pid, added_at=early))
            other.commit()
        armed.append(True)
        return real(db, user_id_)

    def after_commit(_session):
        if armed:
            armed.clear()
            with SessionLocal() as other:
                other.execute(delete(FavoriteArtist).where(FavoriteArtist.person_id == pid))
                other.commit()

    monkeypatch.setattr(artists_service, "_locked_user", locked)
    event.listen(Session, "after_commit", after_commit)
    try:
        res = put(client, pid)
    finally:
        event.remove(Session, "after_commit", after_commit)
    assert res.status_code == 200 and res.json()["added_at"] == "2026-12-10T01:00:00Z"
    assert favorite(uid, pid) is None  # the later DELETE won, the response stayed consistent


def test_auth_onboarding_csrf_and_ids(mail, client):
    assert new_client().put(f"/api/me/artists/{NOLAN}").status_code == 401
    assert new_client().get("/api/me/artists").status_code == 401
    fresh = new_client()
    register(fresh, mail)
    assert fresh.get("/api/me/artists").json()["error"]["code"] == "ONBOARDING_REQUIRED"
    assert fresh.get("/api/me/report").json()["error"]["code"] == "ONBOARDING_REQUIRED"
    res = client.put(f"/api/me/artists/{NOLAN}", headers={"Origin": ""})
    assert res.status_code == 403 and res.json()["error"]["code"] == "CSRF_REJECTED"
    for bad in ("0", "-1", "abc", str(2**31)):
        assert client.put(f"/api/me/artists/{bad}").status_code == 422
    assert favorite(user_id(client)) is None


# --- GET /me/artists ------------------------------------------------------------------------


@pytest.fixture
def four(client, fake_tmdb, clock):
    """1 director (+writer), 2 actor, 3 director and actor (same movie 14), 4 writer only.
    Watched: 10, 14. Bookmarked: 13 (never counted). Added in order 1, 2, 3, 4."""
    person(fake_tmdb, 1, "다 감독", crew=((10, "Director"), (11, "Director"), (12, "Writer")))
    person(fake_tmdb, 2, "가 배우", cast=(10, 13))
    person(fake_tmdb, 3, "나 둘다", cast=(14, 10), crew=((14, "Director"),))
    person(fake_tmdb, 4, "라 작가", crew=((15, "Writer"),))
    uid = user_id(client)
    add_record(uid, 10, "watched")
    add_record(uid, 14, "watched", rating_half=9)
    add_record(uid, 13, "bookmarked")
    for pid in (1, 2, 3, 4):
        assert put(client, pid).status_code == 200
        clock.advance(seconds=1)
    return client


def test_roles_counts_and_watched_counts(four):
    body = four.get("/api/me/artists").json()
    assert body["counts"] == {"all": 4, "director": 2, "actor": 2}
    by_id = {a["person"]["id"]: a for a in body["items"]}
    assert {i: (a["person"]["roles"], a["watched_count"]) for i, a in by_id.items()} == {
        1: (["director"], 1), 2: (["actor"], 1), 3: (["director", "actor"], 2), 4: (["other"], 0)
    }  # fmt: skip
    assert body["total"] == 4 and body["truncated"] is False


@pytest.mark.parametrize(
    ("query", "expected"),
    [("", [4, 3, 2, 1]), ("role=director", [3, 1]), ("role=actor", [3, 2]),
     ("sort=name", [2, 3, 1, 4]), ("sort=watched_count", [3, 2, 1, 4]),
     ("role=actor&sort=name", [2, 3])],
)  # fmt: skip
def test_filters_and_sorts(four, query, expected):
    body = four.get(f"/api/me/artists?{query}").json()
    assert [a["person"]["id"] for a in body["items"]] == expected
    assert body["counts"] == {"all": 4, "director": 2, "actor": 2}  # independent of filters


def test_pages_do_not_overlap(four):
    pages = [four.get(f"/api/me/artists?page={n}&page_size=3").json() for n in (1, 2, 3)]
    assert [[a["person"]["id"] for a in p["items"]] for p in pages] == [[4, 3, 2], [1], []]
    assert [p["has_next"] for p in pages] == [True, False, False]
    assert {(p["total"], p["total_pages"]) for p in pages} == {(4, 2)}
    assert all(p["counts"]["all"] == 4 for p in pages)


def test_watched_count_matches_the_filmography(four):
    for pid in (1, 2, 3, 4):
        watched = four.get(f"/api/people/{pid}/movies?watched=yes").json()["total"]
        listed = {a["person"]["id"]: a["watched_count"] for a in four.get("/api/me/artists")
                  .json()["items"]}  # fmt: skip
        assert listed[pid] == watched


def test_watched_count_follows_watch_changes(four):
    add_record(user_id(four), 11, "watched")
    counts = {a["person"]["id"]: a["watched_count"] for a in four.get("/api/me/artists")
              .json()["items"]}  # fmt: skip
    assert counts[1] == 2
    with SessionLocal() as db:
        db.execute(delete(UserMovieRecord).where(UserMovieRecord.movie_id == 14))
        db.commit()
    assert {a["person"]["id"]: a["watched_count"] for a in four.get("/api/me/artists")
            .json()["items"]}[3] == 1  # fmt: skip


def test_empty_list_and_isolation(mail, four):
    other = onboarded_client(mail)
    body = other.get("/api/me/artists").json()
    assert body["items"] == [] and body["counts"] == {"all": 0, "director": 0, "actor": 0}
    assert body["total"] == 0


@pytest.mark.parametrize(
    "query", ["role=other", "sort=popular", "page=0", "page_size=51", "page_size=0"]
)
def test_invalid_queries(client, query):
    res = client.get(f"/api/me/artists?{query}")
    assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    ("route", "status"), [((503, {}), 503), ({"cast": "oops"}, 502)], ids=["outage", "bad"]
)
def test_unknown_filmography_is_an_error_not_zero(four, fake_tmdb, route, status):
    cache.clear()
    fake_tmdb.route("/person/2/movie_credits", route)
    res = four.get("/api/me/artists")
    assert res.status_code == status
    assert "items" not in res.json()


# --- links: person detail, filmography, home ------------------------------------------------


def test_person_detail_favorite_follows_put_and_delete(mail, client):
    other = onboarded_client(mail)
    detail = f"/api/people/{NOLAN}"
    assert client.get(detail).json()["favorite"] is False
    put(client)
    assert client.get(detail).json()["favorite"] is True
    assert other.get(detail).json()["favorite"] is False
    client.delete(f"/api/me/artists/{NOLAN}")
    assert client.get(detail).json()["favorite"] is False


def test_filmography_personal_fields(client):
    uid = user_id(client)
    add_record(uid, 1, "watched", rating_half=7)
    add_record(uid, 2, "bookmarked")
    items = {i["movie"]["id"]: i["movie"] for i in client.get(f"/api/people/{NOLAN}/movies")
             .json()["items"]}  # fmt: skip
    assert (items[1]["watched"], items[1]["bookmarked"], items[1]["personal_rating"]) == (
        True, False, 3.5
    )  # fmt: skip
    assert (items[2]["watched"], items[2]["bookmarked"]) == (False, True)


def test_home_artists_section_follows_favorites(mail, fake_tmdb, mapping):  # noqa: F811
    person(fake_tmdb, 1, "감독 일", crew=((10, "Director"), (11, "Director")))
    person(fake_tmdb, 2, "배우 이", cast=(10, 12))
    c = onboarded_client(mail)
    assert c.get(url("artists")).json()["state"] == "no_preferences"
    put(c, 1)
    put(c, 2)
    body = c.get(url("artists")).json()
    assert sorted(ids(body)) == [10, 11, 12]  # movie 10 once
    shared = next(m for m in body["items"] if m["id"] == 10)["related_artists"]
    assert sorted((a["id"], a["name"], tuple(a["roles"])) for a in shared) == [
        (1, "감독 일", ("director",)), (2, "배우 이", ("actor",))
    ]  # fmt: skip
    c.delete("/api/me/artists/1")
    assert sorted(ids(c.get(url("artists")).json())) == [10, 12]  # 11 was only via 1
    c.delete("/api/me/artists/2")
    assert c.get(url("artists")).json()["state"] == "no_preferences"


from tests.test_home import mapping  # noqa: E402, F401 - fixture

# --- R1: TMDB person / filmography validation (checked before caching) ---------------------

BAD_CREDITS = {
    "cast-null": {"cast": [None], "crew": []},
    "cast-string": {"cast": ["영화"], "crew": []},
    "cast-number": {"cast": [1], "crew": []},
    "crew-null": {"cast": [], "crew": [None]},
    "crew-string": {"cast": [], "crew": ["Director"]},
    "crew-list": {"cast": [], "crew": [[1]]},
    "cast-missing": {"crew": []},
    "crew-missing": {"cast": []},
    "cast-object": {"cast": {}, "crew": []},
    "crew-string-field": {"cast": [], "crew": "x"},
    "cast-null-field": {"cast": None, "crew": []},
    "id-string": {"cast": [{"id": "1", "title": "x"}], "crew": []},
    "id-bool": {"cast": [{"id": True, "title": "x"}], "crew": []},
    "id-float": {"cast": [], "crew": [{"id": 1.0, "job": "Director"}]},
    "id-zero": {"cast": [{"id": 0}], "crew": []},
    "id-missing": {"cast": [{"title": "x"}], "crew": []},
}


@pytest.mark.parametrize("body", BAD_CREDITS.values(), ids=BAD_CREDITS.keys())
def test_malformed_filmography_is_502_everywhere(client, fake_tmdb, body):
    pid = 7101
    person(fake_tmdb, pid, "필모 검증")
    fake_tmdb.route(f"/person/{pid}/movie_credits", body)
    for res in (client.get(f"/api/people/{pid}"), client.get(f"/api/people/{pid}/movies"),
                put(client, pid)):  # fmt: skip
        assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    assert favorite(user_id(client), pid) is None


def test_malformed_filmography_of_a_favorite_is_not_zero(client, fake_tmdb):
    pid = 7102
    person(fake_tmdb, pid, "즐겨찾기", cast=(1,))
    put(client, pid)
    cache.clear()
    fake_tmdb.route(f"/person/{pid}/movie_credits", BAD_CREDITS["cast-null"])
    assert client.get("/api/me/artists").status_code == 502
    assert client.get(url("artists")).status_code == 502  # its only favorite: not "empty"


def test_empty_filmography_is_valid(client, fake_tmdb):
    pid = 7103
    person(fake_tmdb, pid, "작품 없음")
    detail = client.get(f"/api/people/{pid}").json()
    assert (detail["roles"], detail["available_roles"]) == ([], [])
    assert client.get(f"/api/people/{pid}/movies").json()["items"] == []
    body = put(client, pid).json()
    assert (body["person"]["roles"], body["watched_count"]) == ([], 0)


BAD_PEOPLE = {
    "id-mismatch": {"id": 1, "name": "다른 사람"},
    "id-string": {"id": "7104", "name": "문자 ID"},
    "id-bool": {"id": True, "name": "참"},
    "name-missing": {"id": 7104},
    "name-null": {"id": 7104, "name": None},
    "name-number": {"id": 7104, "name": 7104},
    "name-blank": {"id": 7104, "name": "   "},
    "name-list": {"id": 7104, "name": ["이름"]},
    "profile-number": {"id": 7104, "name": "이름", "profile_path": 3},
    "profile-object": {"id": 7104, "name": "이름", "profile_path": {"p": "/a.jpg"}},
    "profile-bool": {"id": 7104, "name": "이름", "profile_path": False},
}


@pytest.mark.parametrize("body", BAD_PEOPLE.values(), ids=BAD_PEOPLE.keys())
def test_malformed_person_is_502_and_keeps_the_snapshot(client, fake_tmdb, body):
    pid = 7104
    person(fake_tmdb, pid, "원래 이름", cast=(1,))
    first = put(client, pid).json()
    cache.clear()
    fake_tmdb.route(f"/person/{pid}", body)
    for res in (client.get(f"/api/people/{pid}"), put(client, pid)):
        assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    assert (stored(pid).name, stored(pid).profile_path) == ("원래 이름", f"/pf{pid}.jpg")
    assert favorite(user_id(client), pid).added_at == "2026-12-10T03:00:00.000000Z"
    assert first["person"]["name"] == "원래 이름"


def test_null_profile_path_is_valid(client, fake_tmdb):
    pid = 7105
    person(fake_tmdb, pid, "사진 없음", cast=(1,), profile_path=None)
    body = put(client, pid).json()
    assert body["person"]["profile_url"] is None and stored(pid).profile_path is None


def test_malformed_person_is_not_cached(client, fake_tmdb):
    pid = 7106
    person(fake_tmdb, pid, "재조회", cast=(1,))
    fake_tmdb.route(f"/person/{pid}", {"id": 1, "name": "다른 사람"})
    assert client.get(f"/api/people/{pid}").status_code == 502
    person(fake_tmdb, pid, "재조회", cast=(1,))  # TMDB recovers; no cache.clear()
    assert client.get(f"/api/people/{pid}").json()["name"] == "재조회"
    assert put(client, pid).status_code == 200


def test_malformed_filmography_is_not_cached(client, fake_tmdb):
    pid = 7107
    person(fake_tmdb, pid, "재조회", cast=(1,))
    fake_tmdb.route(f"/person/{pid}/movie_credits", {"cast": "oops", "crew": []})
    assert client.get(f"/api/people/{pid}/movies").status_code == 502
    person(fake_tmdb, pid, "재조회", cast=(1,))  # TMDB recovers; no cache.clear()
    assert [i["movie"]["id"] for i in client.get(f"/api/people/{pid}/movies").json()["items"]] == [
        1
    ]


@pytest.mark.parametrize(
    ("cast", "crew", "roles"),
    [((1,), ((1, "Director"), (2, "Writer")), ["director", "actor"]),
     ((), ((2, "Director"),), ["director"]), ((3,), (), ["actor"]),
     ((), ((4, "Producer"),), ["other"]), ((), (), [])],
    ids=["both", "director", "actor", "other-only", "none"],
)  # fmt: skip
def test_detail_and_favorite_roles_match(client, fake_tmdb, cast, crew, roles):
    pid = 7108
    person(fake_tmdb, pid, "역할", cast=cast, crew=crew, known_for_department="Acting")
    detail = client.get(f"/api/people/{pid}").json()
    assert detail["roles"] == put(client, pid).json()["person"]["roles"] == roles
    assert all(r in detail["available_roles"] for r in roles)  # filter list stays complete
