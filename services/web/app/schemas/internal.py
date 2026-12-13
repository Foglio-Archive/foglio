"""Service-to-service DTOs for /internal (03 §11.1). Not part of the public API."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.movies import MovieDetail, MovieSummary, ProviderAvailability

MovieId = Annotated[int, Field(ge=1, le=2**31 - 1)]
ToolPage = Annotated[int, Field(ge=1, le=5)]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,32}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a user_id or any other extra field -> 422


class SearchQuery(_Strict):
    action: Literal["search"]
    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    page: ToolPage = 1


class DiscoverQuery(_Strict):
    action: Literal["discover"]
    genre_ids: Annotated[list[Annotated[int, Field(ge=1)]], Field(max_length=19)] = []
    provider_codes: Annotated[list[Code], Field(max_length=8)] = []
    sort: Literal["popular", "rating", "release_desc", "release_asc"] = "popular"
    page: ToolPage = 1


class MovieIdQuery(_Strict):
    action: Literal["detail", "providers"]
    movie_id: MovieId


class UpcomingQuery(_Strict):
    action: Literal["upcoming"]


class PersonQuery(_Strict):
    action: Literal["person"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    role: Literal["any", "actor", "director"] = "any"
    sort: Literal["popular", "release_desc"] = "popular"
    page: ToolPage = 1


MovieQuery = Annotated[
    SearchQuery | DiscoverQuery | MovieIdQuery | UpcomingQuery | PersonQuery,
    Field(discriminator="action"),
]


class ValidatedUser(BaseModel):
    user_id: str
    onboarding_completed: bool


class CandidateMovie(BaseModel):
    movie: MovieSummary
    overview: str | None  # external text: the AI treats it as data, never as instructions
    recommendable: bool  # quality.recommendable() (R5 policy A, 100 votes)


class MovieList(BaseModel):
    action: Literal["search", "discover"]
    items: list[CandidateMovie]
    page: int
    has_next: bool


class PersonRef(BaseModel):
    id: int
    name: str
    known_for_department: str | None


class PersonMovies(BaseModel):
    action: Literal["person"] = "person"
    person: PersonRef | None  # None = TMDB found nobody by that name
    items: list[CandidateMovie]
    page: int
    has_next: bool


class MovieFacts(BaseModel):
    action: Literal["detail"] = "detail"
    movie: MovieDetail
    recommendable: bool


class MovieProviders(BaseModel):
    action: Literal["providers"] = "providers"
    movie_id: int
    providers: list[ProviderAvailability]  # KR offers; subscribed = flatrate and subscribed
    providers_status: Literal["available", "empty", "unavailable"]


class UpcomingMovie(BaseModel):
    movie: MovieSummary
    kr_release_date: str  # KR theatrical date, today (KST) or later


class Upcoming(BaseModel):
    """The home upcoming section's first page (same rules), for the server, not a tool."""

    action: Literal["upcoming"] = "upcoming"
    items: list[UpcomingMovie]
    truncated: bool


class Preferences(BaseModel):
    genre_ids: list[int]
    provider_codes: list[str]


class ReportContext(BaseModel):
    revision: str
    preferences: Preferences
    watched_movie_ids: list[int]
    high_rated_movie_ids: list[int]  # personal rating >= 4.0
    report: dict  # taste_context() values (FGL-08), same read transaction as the revision
    favorite_artists: list[dict] = []  # [{name, roles}] the user registered, newest first


QuizCategory = Literal["director", "title", "release_year", "actor", "genre"]


class QuizCandidate(BaseModel):
    candidate_id: str
    text: str


class QuizFact(BaseModel):
    """Game's Fact contract (services/game/app/schemas.py): one verified correct candidate."""

    fact_id: str
    movie_id: int
    movie_title: str
    release_year: int  # TMDB release_date year: names the film in director/actor/genre questions
    title_clue: str | None  # title questions: "<director> 감독이 연출한 <year>년 개봉 영화"
    credit_clue: str | None  # release_year questions: "<director> 감독 연출" or "<actor> 출연"
    genre_ids: list[int]
    category: QuizCategory
    correct_candidate_id: str
    candidates: list[QuizCandidate]
    explanation: str


class QuizFacts(BaseModel):
    facts: list[QuizFact]
