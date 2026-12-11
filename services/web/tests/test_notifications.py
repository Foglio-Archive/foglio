"""FGL-11: notification list / read APIs (03 §10, WF-16). N-01..N-14."""

import uuid

import pytest
from sqlalchemy import select

from app.core import clock as clock_module
from app.core.db import SessionLocal
from app.models import Movie, Notification
from tests.conftest import new_client, onboarded_client, register
from tests.test_movies import user_id

URL = "/api/me/notifications"


def add_movie(movie_id: int, title: str = "영화", poster: str | None = "/poster.jpg") -> None:
    with SessionLocal() as db:
        if db.get(Movie, movie_id) is None:
            now = clock_module.to_db(clock_module.now())
            db.add(Movie(id=movie_id, title=title, original_title=title, poster_path=poster,
                         vote_count=0, metadata_updated_at=now))  # fmt: skip
            db.commit()


def notify(uid, movie_id, *, artist=0, watchlist=1, created_at=None, read_at=None, nid=None):
    add_movie(movie_id, f"영화 {movie_id}")
    nid = nid or str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Notification(id=nid, user_id=uid, movie_id=movie_id, artist_reason=artist,
                            watchlist_reason=watchlist,
                            created_at=created_at or clock_module.to_db(clock_module.now()),
                            read_at=read_at))  # fmt: skip
        db.commit()
    return nid


def stored(nid: str) -> Notification:
    with SessionLocal() as db:
        return db.get(Notification, nid)


def listing(client, query=""):
    res = client.get(f"{URL}?{query}")
    assert res.status_code == 200, res.text
    return res.json()


def ts(i: int) -> str:
    return f"2026-12-{1 + i // 24:02d}T{i % 24:02d}:00:00.000000Z"


@pytest.fixture
def client(mail):
    return onboarded_client(mail)


def test_n01_login_and_onboarding_required(mail):
    anon = new_client()
    assert anon.get(URL).status_code == 401
    assert anon.patch(f"{URL}/{uuid.uuid4()}", json={"read": True}).status_code == 401
    assert anon.post(f"{URL}/read-all").status_code == 401
    fresh = new_client()
    register(fresh, mail)  # logged in, onboarding not completed
    assert fresh.get(URL).json()["error"]["code"] == "ONBOARDING_REQUIRED"


def test_n02_users_only_see_their_own(mail, client):
    other = onboarded_client(mail)
    mine = notify(user_id(client), 910001)
    notify(user_id(other), 910002)
    assert [n["id"] for n in listing(client)["items"]] == [mine]
    assert listing(client)["unread_count"] == 1


def test_n03_empty_list_is_200(client):
    assert listing(client) == {"items": [], "page": 1, "page_size": 20, "total": 0,
                               "total_pages": 0, "has_next": False, "truncated": False,
                               "unread_count": 0}  # fmt: skip


def test_n04_paging(client):
    uid = user_id(client)
    for i in range(25):
        notify(uid, 911000 + i, created_at=ts(i))
    last = listing(client, "page=3&page_size=10")
    assert (len(last["items"]), last["total"], last["total_pages"], last["has_next"]) == (
        5,
        25,
        3,
        False,
    )
    assert listing(client, "page=2&page_size=10")["has_next"] is True
    assert listing(client, "page=4&page_size=10")["items"] == []
    for bad in ("page=0", "page_size=0", "page_size=51", "page=x"):
        assert client.get(f"{URL}?{bad}").status_code == 422


def test_n05_newest_first_with_stable_ties(client):
    uid = user_id(client)
    same = "2026-12-09T00:00:00.000000Z"
    tied = [notify(uid, 912000 + i, created_at=same) for i in range(4)]
    newest = notify(uid, 912010, created_at="2026-12-10T00:00:00.000000Z")
    oldest = notify(uid, 912011, created_at="2026-12-01T00:00:00.000000Z")
    full = [n["id"] for n in listing(client)["items"]]
    assert full == [newest, *sorted(tied, reverse=True), oldest]
    paged = [n["id"] for p in (1, 2, 3) for n in listing(client, f"page={p}&page_size=2")["items"]]
    assert paged == full


def test_n06_unread_count_is_for_all_pages(client):
    uid = user_id(client)
    for i in range(12):
        notify(uid, 913000 + i, created_at=ts(i), read_at=ts(i) if i < 5 else None)
    page = listing(client, "page=1&page_size=3")
    assert (len(page["items"]), page["unread_count"], page["total"]) == (3, 7, 12)


def test_n07_mark_read_returns_the_notification(client, clock):
    uid = user_id(client)
    add_movie(914001, "인터스텔라", "/inter.jpg")
    nid = notify(uid, 914001, artist=1, watchlist=1)
    clock.advance(minutes=5)
    res = client.patch(f"{URL}/{nid}", json={"read": True})
    assert res.status_code == 200
    assert res.json() == {
        "id": nid, "movie_id": 914001, "title": "인터스텔라",
        "poster_url": "https://image.tmdb.org/t/p/w342/inter.jpg",
        "reasons": ["artist", "watchlist"],
        "message": "관심 영화이자 좋아하는 아티스트가 참여한 작품이 개봉했어요.",
        "created_at": "2026-12-10T03:00:00Z", "read_at": "2026-12-10T03:05:00Z", "is_read": True,
    }  # fmt: skip


def test_dto_reasons_messages_and_null_poster(client):
    uid = user_id(client)
    add_movie(914101, "포스터 없음", None)
    notify(uid, 914101, artist=1, watchlist=0, created_at=ts(2))
    notify(uid, 914102, artist=0, watchlist=1, created_at=ts(1))
    first, second = listing(client)["items"]
    assert (first["reasons"], first["poster_url"], first["read_at"], first["is_read"]) == (
        ["artist"], None, None, False)  # fmt: skip
    assert first["message"] == "좋아하는 아티스트가 참여한 영화가 개봉했어요."
    assert (second["reasons"], second["message"]) == (["watchlist"], "관심 영화가 개봉했어요.")


def test_n08_repeat_read_keeps_the_first_time(client, clock):
    nid = notify(user_id(client), 915001)
    first = client.patch(f"{URL}/{nid}", json={"read": True}).json()["read_at"]
    clock.advance(hours=3)
    again = client.patch(f"{URL}/{nid}", json={"read": True})
    assert again.status_code == 200 and again.json()["read_at"] == first
    assert stored(nid).read_at == "2026-12-10T03:00:00.000000Z"


def test_n09_other_users_and_unknown_ids_are_404(mail, client):
    other = onboarded_client(mail)
    theirs = notify(user_id(other), 916001)
    for nid in (theirs, str(uuid.uuid4()), "not-a-uuid"):
        res = client.patch(f"{URL}/{nid}", json={"read": True})
        assert res.status_code == 404 and res.json()["error"]["code"] == "NOT_FOUND"
    assert stored(theirs).read_at is None
    assert client.patch(f"{URL}/{'x' * 65}", json={"read": True}).status_code in (404, 422)


@pytest.mark.parametrize(
    "body",
    [{"read": False}, {"read": 1}, {"read": "true"}, {"read": None}, {}, {"read": True, "x": 1}],
)
def test_n10_invalid_bodies_are_422(client, body):
    nid = notify(user_id(client), 917001 + len(str(body)))
    res = client.patch(f"{URL}/{nid}", json=body)
    assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"
    assert stored(nid).read_at is None


def test_mutations_need_same_origin(client):
    nid = notify(user_id(client), 917101)
    evil = {"Origin": "https://evil.example"}
    assert client.patch(f"{URL}/{nid}", json={"read": True}, headers=evil).status_code == 403
    assert client.post(f"{URL}/read-all", headers=evil).status_code == 403
    assert stored(nid).read_at is None


def test_n11_n12_read_all(mail, client, clock):
    uid = user_id(client)
    other = onboarded_client(mail)
    earlier = "2026-12-09T00:00:00.000000Z"
    read = notify(uid, 918001, read_at=earlier)
    unread = [notify(uid, 918002 + i) for i in range(3)]
    theirs = notify(user_id(other), 918010)
    clock.advance(minutes=1)
    res = client.post(f"{URL}/read-all")
    assert res.status_code == 200 and res.json() == {"unread_count": 0, "updated_count": 3}
    assert stored(read).read_at == earlier
    assert {stored(n).read_at for n in unread} == {"2026-12-10T03:01:00.000000Z"}
    assert stored(theirs).read_at is None
    clock.advance(minutes=1)
    assert client.post(f"{URL}/read-all").json() == {"unread_count": 0, "updated_count": 0}
    assert {stored(n).read_at for n in unread} == {"2026-12-10T03:01:00.000000Z"}


def test_n13_list_matches_after_reads(client):
    uid = user_id(client)
    ids = [notify(uid, 919001 + i, created_at=ts(i)) for i in range(4)]
    client.patch(f"{URL}/{ids[0]}", json={"read": True})
    page = listing(client)
    assert page["unread_count"] == 3 == sum(not n["is_read"] for n in page["items"])
    client.post(f"{URL}/read-all")
    page = listing(client)
    assert page["unread_count"] == 0 and all(n["is_read"] for n in page["items"])


def test_n14_list_works_while_tmdb_is_down(client, fake_tmdb):
    fake_tmdb.route("/configuration", (503, {}))
    nid = notify(user_id(client), 920001)
    page = listing(client)
    assert [n["id"] for n in page["items"]] == [nid]
    assert page["items"][0]["poster_url"] == "https://image.tmdb.org/t/p/w342/poster.jpg"
    assert client.patch(f"{URL}/{nid}", json={"read": True}).status_code == 200
    assert fake_tmdb.calls == []  # listing and reading never call TMDB


def test_constraints_keep_one_row_per_user_and_movie(client):
    uid = user_id(client)
    notify(uid, 921001)
    with pytest.raises(Exception), SessionLocal() as db:  # noqa: B017 - IntegrityError
        db.add(Notification(id=str(uuid.uuid4()), user_id=uid, movie_id=921001,
                            artist_reason=1, watchlist_reason=0, created_at=ts(0)))  # fmt: skip
        db.commit()
    with SessionLocal() as db:
        rows = db.scalars(select(Notification).where(Notification.user_id == uid)).all()
    assert len(rows) == 1
