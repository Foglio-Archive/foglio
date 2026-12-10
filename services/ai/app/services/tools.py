"""The four read-only Kino tools (Notion 06 §5): fixed allowlist, strict inputs, Web internal
API only. Results go to the model trimmed and as data; the verified copies stay in the Ledger
so the final answer can only use what this request really looked up."""

from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.clients.web import WebClient, WebError

GENRES = {28: "액션", 12: "모험", 16: "애니메이션", 35: "코미디", 80: "범죄", 99: "다큐멘터리",
          18: "드라마", 10751: "가족", 14: "판타지", 36: "역사", 27: "공포", 10402: "음악",
          9648: "미스터리", 10749: "로맨스", 878: "SF", 10770: "TV 영화", 53: "스릴러",
          10752: "전쟁", 37: "서부"}  # fmt: skip
# Filter-capable catalog codes (Web providers.available_for_filter=1, 7 active KR mappings);
# coupang_play has no verified TMDB mapping, so Web would refuse it in discover.
PROVIDER_CODES = ("netflix", "disney_plus", "wavve", "watcha", "tving", "apple_tv", "prime_video")
OVERVIEW_CHARS = 160
MAX_LOOKUPS = 40  # titles kept for movie questions (not cards) per request


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchInput(_Input):
    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    page: Annotated[int, Field(ge=1, le=5)] = 1


class DiscoverInput(_Input):
    genre_ids: Annotated[list[Literal[*GENRES]], Field(max_length=19)] = []  # type: ignore[valid-type]
    provider_codes: Annotated[list[Literal[*PROVIDER_CODES]], Field(max_length=8)] = []  # type: ignore[valid-type]
    sort: Literal["popular", "rating", "release_desc", "release_asc"] = "popular"
    page: Annotated[int, Field(ge=1, le=5)] = 1


class MovieInput(_Input):
    movie_id: Annotated[int, Field(ge=1, le=2**31 - 1)]


def _spec(name: str, description: str, model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    schema.pop("title", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
    return {"toolSpec": {"name": name, "description": description, "inputSchema": {"json": schema}}}


TOOLS = {  # name -> (input model, Web action)
    "search_movies": (SearchInput, "search"),
    "discover_movies": (DiscoverInput, "discover"),
    "get_movie_details": (MovieInput, "detail"),
    "get_watch_providers": (MovieInput, "providers"),
}
TOOL_CONFIG = {
    "tools": [
        _spec("search_movies", "제목으로 실제 TMDB 영화 후보를 검색한다.", SearchInput),
        _spec(
            "discover_movies",
            "장르 ID, OTT 코드(국내 구독형), 정렬로 실제 영화 후보를 찾는다. "
            "genre_ids: TMDB 장르 ID, provider_codes: netflix, disney_plus, wavve, watcha, "
            "tving, apple_tv, prime_video.",
            DiscoverInput,
        ),
        _spec(
            "get_movie_details", "영화의 감독, 출연, 장르, 개봉일, 러닝타임을 확인한다.", MovieInput
        ),  # fmt: skip
        _spec(
            "get_watch_providers",
            "대한민국 OTT 제공 정보(구독형/대여/구매)를 확인한다.",
            MovieInput,
        ),  # fmt: skip
    ]
}


@dataclass
class Ledger:
    """What this request verified through Web; the only source for cards and facts.

    Recommendable titles (Web quality.recommendable(), R5) go to `candidates` (unwatched) or
    `watched`, each capped at `max_candidates` unique titles. Anything else a lookup returned
    (low quality, untranslated, no poster) is kept in `lookups` for movie questions only,
    bounded by MAX_LOOKUPS. Only the two candidate stores can ever become cards."""

    max_candidates: int
    candidates: dict[int, dict] = field(default_factory=dict)  # id -> CandidateMovie
    watched: dict[int, dict] = field(default_factory=dict)  # recommendable but watched
    lookups: dict[int, dict] = field(default_factory=dict)  # movie questions only
    details: dict[int, dict] = field(default_factory=dict)  # id -> MovieFacts
    providers: dict[int, dict] = field(default_factory=dict)  # id -> MovieProviders
    # Movie lookups by outcome: an outage must never read as "nothing found".
    found: int = 0  # answered (results, empty page or a real 404)
    failed: int = 0  # Web/TMDB could not answer
    failed_ids: set[int] = field(default_factory=set)  # detail lookups that failed

    def _store(self, movie: dict) -> dict:
        return self.watched if movie["watched"] else self.candidates

    def add(self, item: dict) -> str:
        """Returns "new" or "known" (stored), "full" (the 20-candidate cap is reached) or
        "bounded" (a watched or lookup store is full: dropped, but paging stays useful)."""
        movie_id = item["movie"]["id"]
        store = self._store(item["movie"]) if item["recommendable"] else self.lookups
        limit = self.max_candidates if item["recommendable"] else MAX_LOOKUPS
        if movie_id in store:
            return "known"
        if len(store) >= limit:
            return "full" if store is self.candidates else "bounded"
        store[movie_id] = item
        return "new"

    def add_candidates(self, items: list[dict]) -> tuple[list[dict], bool]:
        """(items shown to the model, cap reached)."""
        added = [(item, self.add(item)) for item in items]
        shown = [item for item, how in added if how in ("new", "known")]
        return shown, any(how == "full" for _, how in added)

    def add_detail(self, facts: dict) -> None:
        """A detail lookup joins the candidates only through the same capped path."""
        movie = facts["movie"]
        self.details[movie["id"]] = facts
        if facts["recommendable"]:
            summary = {k: movie[k] for k in SUMMARY_KEYS}
            self.add({"movie": summary, "overview": movie["overview"], "recommendable": True})

    def card_movie(self, movie_id: int, include_watched: bool) -> dict | None:
        item = self.candidates.get(movie_id) or (
            self.watched.get(movie_id) if include_watched else None
        )
        return item["movie"] if item else None

    def known(self, movie_id: int) -> bool:
        return any(movie_id in s for s in (self.candidates, self.watched, self.lookups,
                                           self.details))  # fmt: skip


SUMMARY_KEYS = ("id", "title", "original_title", "release_date", "release_year", "poster_url",
                "backdrop_url", "genre_ids", "rating", "vote_count", "popularity", "watched",
                "bookmarked", "personal_rating")  # fmt: skip


def _year(movie: dict) -> int | None:
    return movie.get("release_year")


def _short(text: str | None, limit: int) -> str | None:
    return text if not text or len(text) <= limit else text[:limit] + "…"


def _list_view(items: list[dict], body: dict, capped: bool, ledger: Ledger) -> dict:
    usable = sum(i["recommendable"] and not i["movie"]["watched"] for i in items)
    view = {
        "movies": [
            {
                "movie_id": i["movie"]["id"],
                "title": i["movie"]["title"],
                "original_title": i["movie"]["original_title"],
                "year": _year(i["movie"]),
                "genre_ids": i["movie"]["genre_ids"],
                "vote_count": i["movie"]["vote_count"],
                "rating": i["movie"]["rating"],
                "watched": i["movie"]["watched"],
                "recommendable": i["recommendable"],
                "overview": _short(i["overview"], OVERVIEW_CHARS),
            }
            for i in items
        ],
        "page": body["page"],
        "has_next": body["has_next"] and not capped,
        "usable": usable,  # recommendable and unwatched on this page
        "candidates": len(ledger.candidates),
    }
    if capped:
        view["note"] = "추천 후보 상한(20편)에 도달해 이후 추천 가능 작품은 제외했다."
    elif usable < 3 and body["has_next"]:
        view["note"] = "추천 가능한 작품이 적다. 추천이 목적이면 다음 page를 조회할 수 있다."
    return view


def detail_view(facts: dict) -> dict:
    movie = facts["movie"]
    return {
        "movie_id": movie["id"],
        "title": movie["title"],
        "original_title": movie["original_title"],
        "year": _year(movie),
        "runtime_minutes": movie["runtime_minutes"],
        "genres": [g["name"] for g in movie["genres"]],
        "directors": [p["name"] for p in movie["directors"]],
        "cast": [p["name"] for p in movie["cast"][:5]],
        "kr_release_date": movie["kr_release_date"],
        "rating": movie["rating"],
        "vote_count": movie["vote_count"],
        "watched": movie["watched"],
        "recommendable": facts["recommendable"],
        "overview": _short(movie["overview"], 300),
    }


def providers_view(body: dict) -> dict:
    found = body["providers"]
    return {
        "movie_id": body["movie_id"],
        "status": body["providers_status"],
        "subscription": [p["name"] for p in found if "flatrate" in p["types"]],
        "subscribed_by_user": [p["name"] for p in found if p["subscribed"]],
        "rent_or_buy_only": [
            p["name"]
            for p in found
            if "flatrate" not in p["types"] and {"rent", "buy"} & set(p["types"])
        ],
    }


def run_tool(
    web: WebClient, session: str, request_id: str, deadline: float, ledger: Ledger, name: str, raw
) -> tuple[dict, str]:
    """(result for the model, "success" | "error"). Never raises for bad tool input or a
    failed lookup; a Web 401/409 (user gone) is re-raised to end the chat."""
    if name not in TOOLS:
        return {"error": f"허용되지 않은 도구: {str(name)[:40]}"}, "error"
    model, action = TOOLS[name]
    try:
        args = model.model_validate(raw if isinstance(raw, dict) else {})
    except ValidationError as exc:
        fields = sorted({".".join(map(str, e["loc"])) or "input" for e in exc.errors()})
        return {"error": "도구 입력이 올바르지 않다.", "fields": fields[:5]}, "error"
    try:
        body = web.query(session, request_id, deadline, {"action": action, **args.model_dump()})
    except WebError as exc:
        if exc.status in (401, 409):
            raise
        if action != "providers":  # the server re-checks OTT itself before any card
            if exc.status == 404:
                ledger.found += 1
            else:
                ledger.failed += 1
                if action == "detail":
                    ledger.failed_ids.add(args.movie_id)
        reason = "영화를 찾을 수 없다." if exc.status == 404 else "지금은 확인할 수 없다."
        return {"error": reason, "code": exc.code}, "error"
    if action in ("search", "discover"):
        ledger.found += 1
        shown, capped = ledger.add_candidates(body["items"])
        return _list_view(shown, body, capped, ledger), "success"
    if action == "detail":
        ledger.found += 1
        ledger.add_detail(body)
        return detail_view(body), "success"
    ledger.providers[body["movie_id"]] = body
    return providers_view(body), "success"
