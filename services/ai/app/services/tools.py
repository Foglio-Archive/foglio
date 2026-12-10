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
    """What this request verified through Web; the only source for cards and facts."""

    max_candidates: int
    candidates: dict[int, dict] = field(default_factory=dict)  # id -> CandidateMovie
    details: dict[int, dict] = field(default_factory=dict)  # id -> MovieFacts
    providers: dict[int, dict] = field(default_factory=dict)  # id -> MovieProviders

    def add_candidates(self, items: list[dict]) -> list[dict]:
        kept = []
        for item in items:
            movie_id = item["movie"]["id"]
            if movie_id not in self.candidates and len(self.candidates) >= self.max_candidates:
                break  # candidate cap: later titles are neither shown to the model nor usable
            self.candidates.setdefault(movie_id, item)
            kept.append(item)
        return kept

    def known(self, movie_id: int) -> bool:
        return movie_id in self.candidates or movie_id in self.details


def _year(movie: dict) -> int | None:
    return movie.get("release_year")


def _short(text: str | None, limit: int) -> str | None:
    return text if not text or len(text) <= limit else text[:limit] + "…"


def _list_view(items: list[dict], body: dict, capped: bool) -> dict:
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
    }
    if capped:
        view["note"] = "후보 상한(20편)에 도달해 이후 후보는 제외했다."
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
        reason = "영화를 찾을 수 없다." if exc.status == 404 else "지금은 확인할 수 없다."
        return {"error": reason, "code": exc.code}, "error"
    if action in ("search", "discover"):
        kept = ledger.add_candidates(body["items"])
        return _list_view(kept, body, len(kept) < len(body["items"])), "success"
    if action == "detail":
        ledger.details[body["movie"]["id"]] = body
        return detail_view(body), "success"
    ledger.providers[body["movie_id"]] = body
    return providers_view(body), "success"
