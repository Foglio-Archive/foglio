from fastapi import APIRouter

from app.schemas import user as dto
from app.services import settings as account
from app.services.auth import CurrentUser, DbSession, OnboardedUser, user_dto

router = APIRouter(prefix="/me", tags=["me"])


@router.get("")
def get_me(user: CurrentUser) -> dto.User:
    return user_dto(user)


@router.patch("")
def patch_me(body: dto.UserPatch, user: OnboardedUser, db: DbSession) -> dto.User:
    return account.patch_user(db, user, body)


@router.get("/settings")
def get_settings(user: CurrentUser, db: DbSession) -> dto.Settings:
    return account.read_settings(db, user)


@router.put("/settings")
def put_settings(body: dto.SettingsPut, user: OnboardedUser, db: DbSession) -> dto.AccountSettings:
    return account.put_settings(db, user, body)


@router.put("/settings/providers")
def put_providers(body: dto.ProvidersPut, user: OnboardedUser, db: DbSession) -> dto.Settings:
    return account.put_providers(db, user, body)


@router.post("/onboarding/complete")
def complete_onboarding(
    body: dto.Preferences, user: CurrentUser, db: DbSession
) -> dto.AccountSettings:
    return account.complete_onboarding(db, user, body)
