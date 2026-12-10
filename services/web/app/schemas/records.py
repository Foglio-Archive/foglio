"""Watched / watchlist / rating / ticket DTOs (03. API 상세 설계 §5)."""

import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Strict, field_validator

from app.schemas.movies import (
    MetadataStatus,
    MovieSummary,
    Page,
    PersonSummary,
    ProviderAvailability,
)


class MovieRecord(BaseModel):
    movie_id: int
    watched: bool
    bookmarked: bool
    ticket_id: str | None
    ticket_number: str | None  # user-scoped number, zero-padded to at least 6 digits
    watched_date: str | None  # KST calendar date
    personal_rating: float | None


class RatingPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Strict: a JSON number only ("4.5", true and null are 422, never coerced).
    rating: Annotated[float, Strict()]

    @field_validator("rating")
    @classmethod
    def half_steps(cls, value: float) -> float:
        if not math.isfinite(value) or not (value * 2).is_integer() or not 1 <= value * 2 <= 10:
            raise ValueError("0.5 단위의 0.5~5.0만 가능합니다.")
        return value


class WatchedItem(BaseModel):
    movie: MovieSummary
    record: MovieRecord
    runtime_minutes: int | None
    directors: list[PersonSummary]
    primary_genre_id: int | None
    primary_genre_name_en: str | None


class WatchedPage(Page[WatchedItem]):
    collection_total: int  # all watched movies of the user, before any filter


class WatchlistItem(BaseModel):
    movie: MovieSummary
    bookmarked_at: str
    providers: list[ProviderAvailability]
    providers_status: MetadataStatus
