"""Profile, OTT/genre preferences and onboarding: each write is one transaction."""

from collections import Counter

from sqlalchemy import delete, insert, literal_column, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import begin_immediate
from app.core.errors import ApiError
from app.models import Genre, Provider, User, UserGenre, UserProvider
from app.schemas import user as dto
from app.services.auth import user_dto

# Providers have a TEXT key; rowid keeps the seed (screen) order.
PROVIDER_ORDER = literal_column("providers.rowid")


def _check_items(field: str, values: list, known: set) -> None:
    duplicates = [v for v, n in Counter(values).items() if n > 1]
    if duplicates:
        raise ApiError(422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", {field: "중복 항목"})
    if not set(values) <= known:
        raise ApiError(
            422, "VALIDATION_ERROR", "입력값을 확인해 주세요.", {field: "알 수 없는 항목"}
        )


def validate_preferences(
    db: Session, provider_codes: list[str] | None, genre_ids: list[int] | None
) -> None:
    if provider_codes is not None:
        _check_items("provider_codes", provider_codes, set(db.scalars(select(Provider.code))))
    if genre_ids is not None:
        _check_items("genre_ids", genre_ids, set(db.scalars(select(Genre.id))))


def read_settings(db: Session, user: User) -> dto.Settings:
    # Catalog order (seed order for providers, id for genres), not insertion order.
    codes = db.scalars(
        select(UserProvider.provider_code)
        .join(Provider, Provider.code == UserProvider.provider_code)
        .where(UserProvider.user_id == user.id)
        .order_by(PROVIDER_ORDER)
    )
    genres = db.scalars(
        select(UserGenre.genre_id).where(UserGenre.user_id == user.id).order_by(UserGenre.genre_id)
    )
    return dto.Settings(
        provider_codes=list(codes),
        genre_ids=list(genres),
        onboarding_completed=bool(user.onboarding_completed),
    )


def account_settings(db: Session, user: User) -> dto.AccountSettings:
    return dto.AccountSettings(user=user_dto(user), settings=read_settings(db, user))


def _replace(db: Session, user_id: str, provider_codes=None, genre_ids=None) -> None:
    if provider_codes is not None:
        db.execute(delete(UserProvider).where(UserProvider.user_id == user_id))
        if provider_codes:
            db.execute(
                insert(UserProvider),
                [{"user_id": user_id, "provider_code": c} for c in provider_codes],
            )
    if genre_ids is not None:
        db.execute(delete(UserGenre).where(UserGenre.user_id == user_id))
        if genre_ids:
            db.execute(insert(UserGenre), [{"user_id": user_id, "genre_id": g} for g in genre_ids])


def _locked_user(db: Session, user: User) -> User:
    """Re-read the user inside a BEGIN IMMEDIATE transaction."""
    begin_immediate(db)
    fresh = db.get(User, user.id, populate_existing=True)
    if fresh is None:
        raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    return fresh


def patch_user(db: Session, user: User, body: dto.UserPatch) -> dto.User:
    changes = body.model_dump(include=body.model_fields_set)
    if changes:
        user = _locked_user(db, user)
        for key, value in changes.items():
            setattr(user, key, value)
        user.updated_at = clock.to_db(clock.now())
        db.commit()
    return user_dto(user)


def put_settings(db: Session, user: User, body: dto.SettingsPut) -> dto.AccountSettings:
    validate_preferences(db, body.provider_codes, body.genre_ids)
    user = _locked_user(db, user)
    user.nickname, user.avatar_id = body.nickname, body.avatar_id
    user.updated_at = clock.to_db(clock.now())
    _replace(db, user.id, body.provider_codes, body.genre_ids)
    db.commit()
    return account_settings(db, user)


def put_providers(db: Session, user: User, body: dto.ProvidersPut) -> dto.Settings:
    validate_preferences(db, body.provider_codes, None)
    user = _locked_user(db, user)
    _replace(db, user.id, provider_codes=body.provider_codes)
    db.commit()
    return read_settings(db, user)


def complete_onboarding(db: Session, user: User, body: dto.Preferences) -> dto.AccountSettings:
    validate_preferences(db, body.provider_codes, body.genre_ids)
    user = _locked_user(db, user)
    if user.onboarding_completed:
        current = read_settings(db, user)
        same = set(current.provider_codes) == set(body.provider_codes) and set(
            current.genre_ids
        ) == set(body.genre_ids)
        db.rollback()
        if not same:
            raise ApiError(409, "ONBOARDING_ALREADY_COMPLETED", "이미 초기 설정을 완료했습니다.")
        return account_settings(db, user)
    _replace(db, user.id, body.provider_codes, body.genre_ids)
    user.onboarding_completed = 1
    user.updated_at = clock.to_db(clock.now())
    db.commit()
    return account_settings(db, user)
