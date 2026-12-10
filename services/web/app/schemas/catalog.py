from pydantic import BaseModel


class Genre(BaseModel):
    id: int
    name: str


class Provider(BaseModel):
    code: str
    name: str
    tmdb_provider_ids: list[int]
    logo_url: str | None
    available_for_filter: bool
