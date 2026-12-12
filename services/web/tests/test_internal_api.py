"""FGL-09-B: /internal/auth/validate, /internal/movies/query, /internal/report/context."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.main import app
from app.models import UserMovieRecord
from app.schemas.movies import MovieSummary
from tests.conftest import new_client, onboarded_client, register, tmdb_movie, tmdb_page
from tests.test_home import kr_dates, mapping, offers  # noqa: F401  (fixture)
from tests.test_movies import user_id
from tests.test_report import seed, watched_on

AI = {"X-Foglio-AI-Token": "ai-secret"}
GAME = {"X-Foglio-Game-Token": "game-secret"}
QUERY = "/internal/movies/query"
CONTEXT = "/internal/report/context"


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setattr(settings, "ai_web_internal_token", SecretStr("ai-secret"))
    monkeypatch.setattr(settings, "game_web_internal_token", SecretStr("game-secret"))


@pytest.fixture
def user(mail, fake_tmdb, mapping):  # noqa: F811
    return onboarded_client(mail, providers=("netflix",), genres=(878, 18))


def session_of(client: TestClient) -> dict:
    return {"Cookie": f"foglio_session={client.cookies.get('foglio_session')}"}


def call(client: TestClient, method: str, path: str, service=AI, body=None):
    """A service call (no Origin header, as AI/Game send it) carrying the user's cookie."""
    internal = TestClient(app)
    headers = {**service, **(session_of(client) if client else {})}
    return internal.request(method, path, headers=headers, json=body)


def code(res) -> str:
    return res.json()["error"]["code"]


def details(fake, movie_id: int, **over) -> None:
    body = tmdb_movie(movie_id, **over) | {
        "genres": [{"id": 878, "name": "SF"}],
        "runtime": 169,
        "credits": {
            "cast": [{"id": 10, "name": "매튜 맥커너히", "order": 0}],
            "crew": [{"id": 525, "name": "크리스토퍼 놀란", "job": "Director"}],
        },
    }
    fake.route(f"/movie/{movie_id}", body)
    fake.route(f"/movie/{movie_id}/release_dates", kr_dates((3, "2014-11-06")))
    fake.route(f"/movie/{movie_id}/videos", {"results": []})
    fake.route(f"/movie/{movie_id}/watch/providers", offers(flatrate=[8, 337], rent=[356]))


# --- W-01..W-06: service and user authentication ---------------------------------------------


def test_validate_returns_only_the_session_user(user):  # W-01
    for service in (AI, GAME):
        res = call(user, "POST", "/internal/auth/validate", service)
        assert res.status_code == 200
        assert res.json() == {"user_id": user_id(user), "onboarding_completed": True}
    assert res.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Foglio-AI-Token": "wrong"}, {"X-Foglio-Game-Token": "ai-secret"},
     {"X-Foglio-AI-Token": ""}, {"Authorization": "Bearer ai-secret"}],
    ids=["none", "wrong", "swapped", "empty", "other-header"],
)  # fmt: skip
def test_service_token_is_checked_before_the_user(user, headers):  # W-02
    for method, path, body in (("POST", "/internal/auth/validate", None),
                               ("POST", QUERY, {"action": "detail", "movie_id": 1}),
                               ("GET", CONTEXT, None)):  # fmt: skip
        res = call(user, method, path, headers, body)
        assert (res.status_code, code(res)) == (403, "INTERNAL_FORBIDDEN")
    res = call(None, "POST", "/internal/auth/validate", {})  # no token, no cookie: still 403
    assert res.status_code == 403


def test_unset_service_secret_refuses_everyone(user, monkeypatch):  # W-02
    monkeypatch.setattr(settings, "ai_web_internal_token", SecretStr(""))
    assert (
        call(user, "POST", "/internal/auth/validate", {"X-Foglio-AI-Token": ""}).status_code == 403
    )


def test_missing_expired_or_revoked_session_is_401(user, clock):  # W-03
    res = call(None, "POST", "/internal/auth/validate")
    assert (res.status_code, code(res)) == (401, "AUTH_REQUIRED")
    forged = TestClient(app).post(
        "/internal/auth/validate", headers={**AI, "Cookie": "foglio_session=forged"}
    )
    assert forged.status_code == 401
    clock.advance(hours=25)
    assert call(user, "POST", "/internal/auth/validate").status_code == 401
    assert call(user, "GET", CONTEXT).status_code == 401


def test_logout_revokes_the_internal_session(user):  # W-03
    cookie = session_of(user)
    assert user.post("/api/auth/logout").status_code == 204
    res = TestClient(app).post("/internal/auth/validate", headers={**AI, **cookie})
    assert res.status_code == 401


def test_onboarding_is_reported_and_enforced(mail, fake_tmdb):  # W-04
    fresh = new_client()
    register(fresh, mail)
    res = call(fresh, "POST", "/internal/auth/validate")
    assert res.json() == {"user_id": user_id(fresh), "onboarding_completed": False}
    for method, path, body in (("POST", QUERY, {"action": "detail", "movie_id": 1}),
                               ("GET", CONTEXT, None)):  # fmt: skip
        res = call(fresh, method, path, AI, body)
        assert (res.status_code, code(res)) == (409, "ONBOARDING_REQUIRED")


def test_body_user_id_is_rejected_and_users_are_isolated(user, mail, fake_tmdb):  # W-05
    other = onboarded_client(mail, providers=("wavve",), genres=(28,))
    seed(9301)
    watched_on(user_id(user), 9301, "2026-12-01", rating_half=9)
    res = call(other, "POST", QUERY, body={"action": "detail", "movie_id": 9301,
                                           "user_id": user_id(user)})  # fmt: skip
    assert res.status_code == 422
    res = TestClient(app).get(
        f"{CONTEXT}?user_id={user_id(user)}", headers={**AI, **session_of(other)}
    )
    mine, theirs = call(user, "GET", CONTEXT).json(), res.json()
    assert (mine["watched_movie_ids"], mine["high_rated_movie_ids"]) == ([9301], [9301])
    assert (theirs["watched_movie_ids"], theirs["preferences"]["provider_codes"]) == ([], ["wavve"])
    assert theirs["revision"] != mine["revision"]


def test_game_may_only_validate(user):  # W-06
    assert call(user, "POST", QUERY, GAME, {"action": "detail", "movie_id": 1}).status_code == 403
    assert call(user, "GET", CONTEXT, GAME).status_code == 403
    assert call(user, "POST", "/internal/auth/validate", GAME).status_code == 200


# --- W-07, W-08, W-11, W-12: movie queries ---------------------------------------------------


def test_search_returns_candidates_with_the_quality_verdict(user, fake_tmdb):  # W-07, W-11
    fake_tmdb.route("/search/movie", tmdb_page([
        tmdb_movie(1), tmdb_movie(2, vote_count=99), tmdb_movie(3, vote_count=100),
        tmdb_movie(4, overview="English only."), tmdb_movie(5, poster_path=None),
        tmdb_movie(8, title="1917"), tmdb_movie(9, title="Se7en"),
        tmdb_movie(6, adult=True), tmdb_movie(1)], total_results=60))  # fmt: skip
    res = call(user, "POST", QUERY, body={"action": "search", "q": "  인터스텔라 ", "page": 2})
    assert res.status_code == 200
    body = res.json()
    assert [(i["movie"]["id"], i["recommendable"]) for i in body["items"]] == [
        (1, True), (2, False), (3, True), (4, False), (5, False), (8, True), (9, True)]  # fmt: skip
    assert (body["action"], body["page"], body["has_next"]) == ("search", 2, True)
    assert body["items"][0]["overview"] == "영화 1의 줄거리"
    assert set(body["items"][0]["movie"]) == set(MovieSummary.model_fields)  # no new fields
    params = fake_tmdb.params("/search/movie")[-1]
    assert (params["query"], params["page"], params["include_adult"]) == (
        "인터스텔라",
        "2",
        "false",
    )


def test_discover_reaches_unsubscribed_otts_with_flatrate(user, fake_tmdb):  # W-07
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(7)], total_results=200))
    body = {"action": "discover", "genre_ids": [878, 18], "provider_codes": ["disney_plus"],
            "sort": "rating", "page": 5}  # fmt: skip
    res = call(user, "POST", QUERY, body=body)
    assert res.status_code == 200 and res.json()["has_next"] is False  # page 5 is the last
    params = fake_tmdb.params("/discover/movie")[-1]
    assert params["with_genres"] == "18|878" and params["with_watch_providers"] == "337"
    assert params["with_watch_monetization_types"] == "flatrate" and params["watch_region"] == "KR"
    assert params["vote_count.gte"] == "20" and params["sort_by"] == "vote_average.desc"
    for bad in ({"provider_codes": ["coupang_play"]}, {"provider_codes": ["nope"]},
                {"genre_ids": [99999]}):  # fmt: skip
        res = call(user, "POST", QUERY, body={"action": "discover", **bad})
        assert (res.status_code, code(res)) == (400, "INVALID_QUERY")


def test_detail_and_providers(user, fake_tmdb):  # W-07, W-11
    details(fake_tmdb, 157336, vote_count=50)
    res = call(user, "POST", QUERY, body={"action": "detail", "movie_id": 157336})
    assert res.status_code == 200
    facts = res.json()
    assert facts["recommendable"] is False  # 50 votes: still answered, just not recommended
    movie = facts["movie"]
    assert [d["name"] for d in movie["directors"]] == ["크리스토퍼 놀란"]
    assert (movie["runtime_minutes"], movie["kr_release_date"]) == (169, "2014-11-06")
    res = call(user, "POST", QUERY, body={"action": "providers", "movie_id": 157336})
    got = res.json()
    assert got["providers_status"] == "available"
    assert {(p["code"], tuple(p["types"]), p["subscribed"]) for p in got["providers"]} == {
        ("netflix", ("flatrate",), True), ("disney_plus", ("flatrate",), False),
        ("wavve", ("rent",), False)}  # fmt: skip


def test_providers_use_foglio_catalog_names(user, fake_tmdb):  # R2 O-08, O-09
    kr = {"flatrate": [{"provider_id": 337, "provider_name": "Disney Plus"},
                       {"provider_id": 350, "provider_name": "Apple TV"},
                       {"provider_id": 999, "provider_name": "Coupang Play"}],
          "rent": [{"provider_id": 356, "provider_name": "wavve"}]}  # fmt: skip
    fake_tmdb.route("/movie/5/watch/providers", {"results": {"KR": kr}})
    got = call(user, "POST", QUERY, body={"action": "providers", "movie_id": 5}).json()
    assert [(p["code"], p["name"]) for p in got["providers"]] == [
        ("disney_plus", "디즈니+"), ("apple_tv", "애플 TV+"), ("wavve", "웨이브"),
        (None, "Coupang Play")]  # fmt: skip
    # coupang_play has no verified TMDB mapping: never a code, so never an OTT claim.
    res = call(user, "POST", QUERY, body={"action": "discover", "provider_codes": ["coupang_play"]})
    assert (res.status_code, code(res)) == (400, "INVALID_QUERY")
    # The public detail API keeps its own (TMDB) names: only Kino's internal answer changes.
    details(fake_tmdb, 5)
    fake_tmdb.route("/movie/5/watch/providers", {"results": {"KR": kr}})
    public = user.get("/api/movies/5").json()["providers"]
    assert "Disney Plus" in [p["name"] for p in public]


def test_upcoming_is_the_home_section_rule(user, fake_tmdb, clock):  # W-07 (server-side)
    fake_tmdb.route("/movie/upcoming", tmdb_page([tmdb_movie(i) for i in (21, 22, 23)]))
    fake_tmdb.route("/movie/21/release_dates", kr_dates((3, "2026-12-24")))
    fake_tmdb.route("/movie/22/release_dates", kr_dates((3, "2026-12-01")))  # already out
    fake_tmdb.route("/movie/23/release_dates", kr_dates((3, "2026-12-20"), country="US"))
    res = call(user, "POST", QUERY, body={"action": "upcoming"})
    assert res.status_code == 200
    body = res.json()
    assert [(i["movie"]["id"], i["kr_release_date"]) for i in body["items"]] == [
        (21, "2026-12-24")]  # fmt: skip
    assert body["truncated"] is False and set(body["items"][0]["movie"]) == set(
        MovieSummary.model_fields
    )
    assert call(user, "POST", QUERY, body={"action": "upcoming", "page": 2}).status_code == 422


def test_provider_failure_is_unavailable_not_empty(user, fake_tmdb):  # W-07
    fake_tmdb.route("/movie/11/watch/providers", (503, {}))
    fake_tmdb.route("/movie/12/watch/providers", {"results": {}})
    statuses = [call(user, "POST", QUERY, body={"action": "providers", "movie_id": m}).json()
                for m in (11, 12)]  # fmt: skip
    assert [(s["providers_status"], s["providers"]) for s in statuses] == [
        ("unavailable", []), ("empty", [])]  # fmt: skip


def test_upstream_errors_keep_the_public_contract(user, fake_tmdb):  # W-07
    fake_tmdb.route("/search/movie", (503, {}))
    assert code(call(user, "POST", QUERY, body={"action": "search", "q": "x"})) == (
        "UPSTREAM_UNAVAILABLE"
    )
    fake_tmdb.route("/movie/13", (404, {}))
    res = call(user, "POST", QUERY, body={"action": "detail", "movie_id": 13})
    assert (res.status_code, code(res)) == (404, "NOT_FOUND")


@pytest.mark.parametrize(
    "body",
    [{"action": "delete", "movie_id": 1}, {"action": "search", "q": "   "},
     {"action": "search", "q": "x" * 101}, {"action": "search", "q": "x", "page": 6},
     {"action": "detail", "movie_id": 0}, {"action": "detail", "movie_id": "1; DROP"},
     {"action": "discover", "genre_ids": list(range(1, 21))},
     {"action": "discover", "provider_codes": ["../etc"]},
     {"action": "providers", "movie_id": 1, "url": "http://evil"}, {"q": "x"}],
    ids=["action", "blank", "long", "page", "id0", "id-text", "genres", "code", "extra", "none"],
)  # fmt: skip
def test_malformed_queries_are_422(user, body):  # W-08
    res = call(user, "POST", QUERY, body=body)
    assert (res.status_code, code(res)) == (422, "VALIDATION_ERROR")


def test_only_the_listed_methods_exist(user):  # W-08, W-10
    assert call(user, "GET", QUERY).status_code == 405
    assert call(user, "DELETE", CONTEXT).status_code == 405
    assert call(user, "POST", "/internal/quiz/facts").status_code == 405  # GET only (FGL-10)


def test_public_api_is_unchanged(user, fake_tmdb):  # W-12, W-13
    fake_tmdb.route("/discover/movie", tmdb_page([tmdb_movie(1, vote_count=3)]))
    res = user.get("/api/movies?scope=all")
    assert res.status_code == 200  # browse keeps low-vote titles (no quality filter)
    res = TestClient(app).post("/api/me/onboarding/complete", json={}, headers=AI)
    assert res.status_code == 403 and code(res) == "CSRF_REJECTED"  # tokens open nothing on /api
    paths = TestClient(app).get("/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith("/internal")]


# --- W-09, W-10: user context ----------------------------------------------------------------


def test_context_has_preferences_history_and_the_report_revision(user):  # W-09
    uid = user_id(user)
    seed(9311, genres=(878,))
    seed(9312, genres=(18,))
    watched_on(uid, 9311, "2026-11-01", rating_half=8)
    watched_on(uid, 9312, "2026-11-02", rating_half=7)
    body = call(user, "GET", CONTEXT).json()
    assert body["preferences"] == {"genre_ids": [18, 878], "provider_codes": ["netflix"]}
    assert (body["watched_movie_ids"], body["high_rated_movie_ids"]) == ([9311, 9312], [9311])
    public = user.get("/api/me/report").json()
    assert body["revision"] == public["revision"]
    assert body["report"]["watched_count"] == public["watched_count"] == 2
    assert call(user, "GET", f"{CONTEXT}?year=1800").status_code == 422
    for leaked in ("email", "nickname", "password", "session", "token"):
        assert leaked not in str(body).lower()


def test_internal_calls_never_write(user, fake_tmdb):  # W-10
    details(fake_tmdb, 157336)
    fake_tmdb.route("/search/movie", tmdb_page([tmdb_movie(157336)]))

    def snapshot():
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(UserMovieRecord))

    before = snapshot()
    for body in ({"action": "search", "q": "x"}, {"action": "detail", "movie_id": 157336},
                 {"action": "providers", "movie_id": 157336}):  # fmt: skip
        assert call(user, "POST", QUERY, body=body).status_code == 200
    assert call(user, "GET", CONTEXT).status_code == 200
    assert snapshot() == before


def person_routes(fake) -> None:
    fake.route("/search/person", tmdb_page([
        {"id": 500, "name": "톰 크루즈", "known_for_department": "Acting"},
        {"id": 501, "name": "Tom Cruise Jr"}]))  # fmt: skip
    fake.route("/person/500/movie_credits", {
        "cast": [tmdb_movie(1, popularity=5.0, release_date="1996-05-22", character="Ethan"),
                 tmdb_movie(2, popularity=9.0, release_date="2022-05-24", character="Maverick"),
                 tmdb_movie(3, adult=True, character="x")],
        "crew": [tmdb_movie(4, popularity=7.0, release_date="2010-01-01", job="Director"),
                 tmdb_movie(5, popularity=8.0, job="Producer")]})  # fmt: skip


def test_person_finds_movies_by_name_and_role(user, fake_tmdb):  # FGL-16-B
    person_routes(fake_tmdb)
    res = call(user, "POST", QUERY, body={"action": "person", "name": " 톰 크루즈 "})
    assert res.status_code == 200
    body = res.json()
    assert body["person"] == {"id": 500, "name": "톰 크루즈", "known_for_department": "Acting"}
    assert [i["movie"]["id"] for i in body["items"]] == [2, 4, 1]  # producer and adult left out
    assert (body["action"], body["page"], body["has_next"]) == ("person", 1, False)
    assert set(body["items"][0]["movie"]) == set(MovieSummary.model_fields)
    assert fake_tmdb.params("/search/person")[-1]["query"] == "톰 크루즈"

    def ids(**over):
        res = call(user, "POST", QUERY, body={"action": "person", "name": "톰 크루즈", **over})
        return [i["movie"]["id"] for i in res.json()["items"]]

    assert ids(role="actor") == [2, 1]
    assert ids(role="director") == [4]
    assert ids(role="actor", sort="release_desc") == [2, 1]
    assert ids(page=2) == []


def test_person_without_a_match_is_empty(user, fake_tmdb):  # FGL-16-B
    fake_tmdb.route("/search/person", tmdb_page([]))
    body = call(user, "POST", QUERY, body={"action": "person", "name": "없는사람"}).json()
    assert (body["person"], body["items"], body["has_next"]) == (None, [], False)


@pytest.mark.parametrize(
    "body",
    [{"action": "person", "name": " "}, {"action": "person", "name": "x" * 101},
     {"action": "person", "name": "x", "role": "writer"},
     {"action": "person", "name": "x", "sort": "rating"},
     {"action": "person", "name": "x", "person_id": 1}],
)  # fmt: skip
def test_malformed_person_queries_are_422(user, body):  # FGL-16-B
    res = call(user, "POST", QUERY, body=body)
    assert (res.status_code, code(res)) == (422, "VALIDATION_ERROR")
