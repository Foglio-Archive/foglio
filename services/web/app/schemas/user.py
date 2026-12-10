from typing import Annotated

from pydantic import BaseModel, Field, StrictInt, StrictStr

from app.schemas.auth import Nickname, Request

AvatarId = Annotated[StrictInt, Field(ge=1, le=8)]
# Duplicate items are rejected (422), never silently merged; see FGL-04-B evidence.
ProviderCodes = Annotated[list[StrictStr], Field(max_length=50)]
GenreIds = Annotated[list[StrictInt], Field(max_length=50)]


class User(BaseModel):
    id: str
    email: str
    nickname: str
    avatar_id: int
    created_at: str
    onboarding_completed: bool


class Settings(BaseModel):
    provider_codes: list[str]
    genre_ids: list[int]
    onboarding_completed: bool


class AccountSettings(BaseModel):
    user: User
    settings: Settings


class UserPatch(Request):
    # Omitted fields stay unchanged; explicit null is rejected by the non-optional types.
    nickname: Nickname = None  # type: ignore[assignment]
    avatar_id: AvatarId = None  # type: ignore[assignment]


class Preferences(Request):
    provider_codes: ProviderCodes
    genre_ids: GenreIds


class SettingsPut(Preferences):
    nickname: Nickname
    avatar_id: AvatarId


class ProvidersPut(Request):
    provider_codes: ProviderCodes
