"""The five read-only Kino tools (Notion 06 §5): fixed allowlist, strict inputs, Web internal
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
# Enough of a list overview to judge mood and subject (R2: live KR overviews have a median of
# ~300 chars; 160 cut half of them mid-story).
OVERVIEW_CHARS = 300
MAX_LOOKUPS = 40  # titles kept for movie questions (not cards) per request
DETAIL_AFTER_LIST = (
    "목록을 조회한 뒤에는 get_movie_details를 쓰지 않는다. 추천은 목록의 overview로 판단하고, "
    "특정 영화 질문은 서버가 상세 정보를 확인한다. 지금 지정된 JSON 객체 하나만 출력하라."
)
# One list call leaves LIST_RESERVE of the candidate slots free, so a second genre still adds
# titles (R2: one popular discover page could take the whole cap). Not 10/10: a half share made
# Nova page until the tool budget ran out (R2 live, 44-56k input tokens).
LIST_RESERVE = 5
# ponytail: a word list over the overview, not a tone model. A hit means the story has crime,
# war, violence or horror in it, which a "calm/warm" request should not get; it says nothing
# about films without a hit. Upgrade path: TMDB keywords (/movie/{id}/keywords) via Web.
CONFLICT_CUES = ("살인", "살해", "시체", "전쟁", "전투", "폭력", "복수", "테러", "마피아", "범죄",
                 "탈옥", "교도소", "감옥", "수용소", "학살", "좀비", "괴물", "악령", "귀신", "납치",
                 "인질", "연쇄", "총격", "폭발", "암살", "마약", "도둑", "강도", "추격", "저주",
                 "악마", "침공", "사투", "억압")  # fmt: skip


def conflict_cues(overview: str | None) -> list[str]:
    return [cue for cue in CONFLICT_CUES if cue in (overview or "")][:3]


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


class PersonInput(_Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    role: Literal["any", "actor", "director"] = "any"
    sort: Literal["popular", "release_desc"] = "popular"
    page: Annotated[int, Field(ge=1, le=5)] = 1


class MovieInput(_Input):
    movie_id: Annotated[int, Field(ge=1, le=2**31 - 1)]


def _spec(name: str, description: str, model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    schema.pop("title", None)
    # Nova v1 tool schemas take only type/properties/required at the top level (AWS Nova tool
    # troubleshooting); extra input is still refused by the server's own model (extra=forbid).
    schema.pop("additionalProperties", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
    return {"toolSpec": {"name": name, "description": description, "inputSchema": {"json": schema}}}


TOOLS = {  # name -> (input model, Web action)
    "search_movies": (SearchInput, "search"),
    "discover_movies": (DiscoverInput, "discover"),
    "get_movie_details": (MovieInput, "detail"),
    "get_watch_providers": (MovieInput, "providers"),
    "search_person_movies": (PersonInput, "person"),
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
        _spec(
            "search_person_movies",
            "배우·감독 이름으로 그 인물의 실제 출연·연출 영화 후보를 찾는다. "
            "role: any(출연+연출), actor, director. sort: popular, release_desc.",
            PersonInput,
        ),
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
    lists: int = 0  # search/discover calls answered
    person_ids: set[int] = field(default_factory=set)  # titles a person search returned
    listed: bool = False  # the model saw a list in an earlier turn (set by the tool loop)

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

    def add_candidates(self, items: list[dict]) -> tuple[list[dict], bool, bool]:
        """(items shown to the model, cap reached, this call's share used up). A new unwatched
        recommendable title past the share is neither stored nor shown, like one past the cap."""
        room = self.max_candidates - LIST_RESERVE
        added = []
        for item in items:
            movie = item["movie"]
            fresh = (item["recommendable"] and not movie["watched"]
                     and movie["id"] not in self.candidates)  # fmt: skip
            if fresh and room <= 0:
                full = len(self.candidates) >= self.max_candidates
                added.append((item, "full" if full else "share"))
                continue
            how = self.add(item)
            room -= fresh and how == "new"
            added.append((item, how))
        shown = [item for item, how in added if how in ("new", "known")]
        hows = {how for _, how in added}
        return shown, "full" in hows, "share" in hows

    def add_detail(self, facts: dict) -> None:
        """A detail lookup joins the candidates only through the same capped path."""
        movie = facts["movie"]
        self.details[movie["id"]] = facts
        if facts["recommendable"]:
            summary = {k: movie[k] for k in SUMMARY_KEYS}
            self.add({"movie": summary, "overview": movie["overview"], "recommendable": True})

    def card_item(self, movie_id: int, include_watched: bool) -> dict | None:
        """The stored CandidateMovie (movie summary + full overview) a card may use."""
        return self.candidates.get(movie_id) or (
            self.watched.get(movie_id) if include_watched else None
        )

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


def _row(item: dict) -> dict:
    movie = item["movie"]
    return {
        "movie_id": movie["id"],
        "title": movie["title"],
        "original_title": movie["original_title"],
        "year": _year(movie),
        "genre_ids": movie["genre_ids"],
        "vote_count": movie["vote_count"],
        "rating": movie["rating"],
        "watched": movie["watched"],
        "recommendable": item["recommendable"],
        "overview": _short(item["overview"], OVERVIEW_CHARS),
    } | ({"conflict_cues": cues} if (cues := conflict_cues(item["overview"])) else {})


def _candidate_row(item: dict) -> dict:
    """A discover row (R3 token trim): only what a pick is judged on. Every row shown is
    recommendable (R5 already means 100+ votes); a watched one has no overview to judge."""
    movie = item["movie"]
    row = {"movie_id": movie["id"], "title": movie["title"], "year": _year(movie),
           "genre_ids": movie["genre_ids"], "rating": movie["rating"]}  # fmt: skip
    if movie["watched"]:
        return row | {"watched": True}
    return (
        row
        | {"overview": _short(item["overview"], OVERVIEW_CHARS)}
        | ({"conflict_cues": cues} if (cues := conflict_cues(item["overview"])) else {})
    )


SEARCH_RETRY_HINT = "결과가 없습니다. 맞춤법·띄어쓰기를 고치거나 영문 원제로 한 번 더 찾아보세요."


def _list_view(items: list[dict], body: dict, capped: bool, shared: bool, ledger: Ledger) -> dict:
    usable = sum(i["recommendable"] and not i["movie"]["watched"] for i in items)
    # Discover and person lists are for recommendations: a title that can never be a card is
    # not shown (it stays in the ledger). Search keeps every row for movie questions.
    if body["action"] in ("discover", "person"):
        rows = [_candidate_row(i) for i in items if i["recommendable"]]
    else:
        rows = [_row(i) for i in items]
    view = {
        "movies": rows,
        "page": body["page"],
        "has_next": body["has_next"] and not (capped or shared),
        "usable": usable,  # recommendable and unwatched on this page
        "candidates": len(ledger.candidates),
    }
    if body["action"] == "search" and not items:
        view["hint"] = SEARCH_RETRY_HINT
    if body["action"] == "person":
        view["person"] = body["person"]["name"] if body["person"] else None
        if not body["person"]:
            view["note"] = (
                "그 이름의 인물을 찾지 못했다. 철자나 다른 표기로 한 번만 다시 찾을 수 있다."
            )
    if capped:
        view["note"] = "추천 후보 상한(20편)에 도달해 이후 추천 가능 작품은 제외했다."
    elif shared:
        share = ledger.max_candidates - LIST_RESERVE
        view["note"] = f"한 번의 조회로는 추천 후보를 {share}편까지 담았다."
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
    if action == "detail" and ledger.listed:
        # R2 live: after a list, Nova fetched details one title per turn (up to 4 extra model
        # calls, ~50k tokens). A list overview is what picks are judged on, and movie_info
        # fetches its own details, so this lookup is refused without a Web call.
        return {"error": DETAIL_AFTER_LIST}, "error"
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
    if action in ("search", "discover", "person"):
        ledger.found += 1
        ledger.lists += 1
        if action == "person":
            ledger.person_ids.update(i["movie"]["id"] for i in body["items"])
        shown, capped, shared = ledger.add_candidates(body["items"])
        return _list_view(shown, body, capped, shared, ledger), "success"
    if action == "detail":
        ledger.found += 1
        ledger.add_detail(body)
        return detail_view(body), "success"
    ledger.providers[body["movie_id"]] = body
    return providers_view(body), "success"
