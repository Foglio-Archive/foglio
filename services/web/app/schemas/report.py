from pydantic import BaseModel

from app.schemas.movies import PersonSummary


class GenreStat(BaseModel):
    id: int
    name: str  # Korean name (genres.name_ko)
    count: int  # watched movies with this genre
    percentage: float  # count / genre_occurrences * 100, 2 decimals


class MonthCount(BaseModel):
    month: str  # YYYY-MM of the KST watched date
    count: int


class TopArtist(PersonSummary):
    watched_count: int


class TasteReport(BaseModel):
    year: int | None
    available_years: list[int]
    revision: str
    watched_count: int
    runtime_minutes: int  # sum of known runtimes, not real viewing time
    runtime_known_count: int
    genre_count: int
    genre_occurrences: int
    genres: list[GenreStat]
    monthly: list[MonthCount]
    top_artists: list[TopArtist]
