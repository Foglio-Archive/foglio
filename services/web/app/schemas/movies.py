"""Movie and people DTOs (03. API 상세 설계 §1.1, §3, §4.2, §6)."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.catalog import Genre

MetadataStatus = Literal["available", "empty", "unavailable"]


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int | None
    total_pages: int | None
    has_next: bool
    truncated: bool


class MatchedPerson(BaseModel):
    id: int
    name: str


class SearchPage[T](Page[T]):
    """GET /api/movies: the person a q was read as (FGL-16-B), else null."""

    matched_person: MatchedPerson | None = None


class MovieSummary(BaseModel):
    id: int
    title: str
    original_title: str
    release_date: str | None
    release_year: int | None
    poster_url: str | None
    backdrop_url: str | None
    genre_ids: list[int]
    rating: float | None
    vote_count: int
    popularity: float
    watched: bool
    bookmarked: bool
    personal_rating: float | None


class PersonSummary(BaseModel):
    id: int
    name: str
    original_name: str | None
    profile_url: str | None
    roles: list[str]


class ProviderAvailability(BaseModel):
    provider_id: int
    code: str | None
    name: str
    logo_url: str | None
    types: list[str]
    subscribed: bool


class Trailer(BaseModel):
    site: Literal["YouTube"]
    key: str
    language: str
    official: bool


class MovieDetail(MovieSummary):
    overview: str
    runtime_minutes: int | None
    genres: list[Genre]
    kr_release_date: str | None
    certification: str | None
    directors: list[PersonSummary]
    cast: list[PersonSummary]
    providers: list[ProviderAvailability]
    providers_status: MetadataStatus
    trailer: Trailer | None
    trailer_status: MetadataStatus
    release_status: MetadataStatus


class PersonDetail(PersonSummary):
    birthday: str | None
    birthplace: str | None
    biography: str | None
    favorite: bool
    available_roles: list[str]


class FilmographyItem(BaseModel):
    movie: MovieSummary
    roles: list[str]
    characters: list[str]
    jobs: list[str]
