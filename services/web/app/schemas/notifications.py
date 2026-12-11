"""Notification DTOs (03. API 상세 설계 §10, WF-16)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Strict, field_validator

from app.schemas.movies import Page

Reason = Literal["artist", "watchlist"]


class Notification(BaseModel):
    id: str
    movie_id: int
    title: str
    poster_url: str | None
    reasons: list[Reason]
    message: str
    created_at: str
    read_at: str | None
    is_read: bool


class NotificationPage(Page[Notification]):
    unread_count: int  # every unread notification of the user, not just this page


class NotificationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Strict: only the JSON literal true (1, "true" and null are 422; no "mark unread" here).
    read: Annotated[bool, Strict()]

    @field_validator("read")
    @classmethod
    def only_true(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("read는 true만 가능합니다.")
        return value


class ReadAllResult(BaseModel):
    unread_count: int
    updated_count: int
