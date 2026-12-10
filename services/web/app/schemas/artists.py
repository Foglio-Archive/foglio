from pydantic import BaseModel

from app.schemas.movies import Page, PersonSummary


class FavoriteArtist(BaseModel):
    person: PersonSummary
    added_at: str
    watched_count: int  # distinct watched movies in the person's whole filmography


class ArtistCounts(BaseModel):
    all: int
    director: int
    actor: int


class ArtistPage(Page[FavoriteArtist]):
    counts: ArtistCounts  # every favorite, before the role filter and pagination
