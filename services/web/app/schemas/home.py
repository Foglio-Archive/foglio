"""Home section DTOs (03 §4.1 SectionPage)."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.movies import MovieSummary, PersonSummary

SectionName = Literal[
    "popular",
    "my_ott",
    "trending",
    "taste",
    "now_playing",
    "upcoming",
    "artists",
    "genres",
    "classics",
    "curation",
]
SectionState = Literal["normal", "empty", "no_preferences", "no_subscriptions"]


class SectionItem(MovieSummary):
    """MovieSummary plus section extras; null when the section does not use them."""

    rank: int | None = None  # trending: 1..10
    reason: str | None = None  # taste, curation
    kr_release_date: str | None = None  # upcoming (KST calendar date)
    related_artists: list[PersonSummary] | None = None  # artists


class SectionPage(BaseModel):
    section: SectionName
    state: SectionState
    items: list[SectionItem]
    page: int
    page_size: int
    total: int | None
    total_pages: int | None
    has_next: bool
    truncated: bool
