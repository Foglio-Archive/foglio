"""Sessions, the current-user dependencies, registration and login."""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import settings
from app.core.db import begin_immediate, get_session
from app.core.errors import ApiError
from app.core.security import (
    client_ip,
    hash_password,
    limiter,
    new_token,
    sha256_hex,
    verify_password,
)
from app.models import EmailOtp, User
from app.models import Session as LoginSession
from app.schemas import user as dto
from app.schemas.auth import LoginRequest, RegisterRequest

COOKIE_NAME = "foglio_session"
SESSION_TTL = timedelta(hours=24)

DbSession = Annotated[Session, Depends(get_session)]


def user_dto(user: User) -> dto.User:
    return dto.User(
        id=user.id,
        email=user.email,
        nickname=user.nickname,
        avatar_id=user.avatar_id,
        created_at=clock.to_api(user.created_at),
        onboarding_completed=bool(user.onboarding_completed),
    )


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure
    )


def _add_session(db: Session, user_id: str) -> str:
    """Stage a new 24 h session in the caller's write transaction; returns the raw token."""
    token, now = new_token(), clock.now()
    db.add(
        LoginSession(
            id=str(uuid.uuid4()),
            user_id=user_id,
            token_hash=sha256_hex(token),
            created_at=clock.to_db(now),
            expires_at=clock.to_db(now + SESSION_TTL),
        )
    )
    return token


def _active_session(db: Session, request: Request) -> tuple[LoginSession, User] | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    row = db.execute(
        select(LoginSession, User)
        .join(User, User.id == LoginSession.user_id)
        .where(
            LoginSession.token_hash == sha256_hex(token),
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > clock.to_db(clock.now()),
        )
    ).first()
    return (row[0], row[1]) if row else None


def current_user(request: Request, db: DbSession) -> User:
    found = _active_session(db, request)
    if not found:
        raise ApiError(401, "AUTH_REQUIRED", "로그인이 필요합니다.")
    return found[1]


def onboarded_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.onboarding_completed:
        raise ApiError(409, "ONBOARDING_REQUIRED", "초기 설정을 먼저 완료해 주세요.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
OnboardedUser = Annotated[User, Depends(onboarded_user)]


def register(db: Session, body: RegisterRequest) -> tuple[User, str]:
    password_hash = hash_password(body.password)  # before the write lock
    begin_immediate(db)
    now = clock.to_db(clock.now())
    otp = db.scalars(
        select(EmailOtp).where(
            EmailOtp.proof_hash == sha256_hex(body.email_proof), EmailOtp.email == body.email
        )
    ).first()
    if otp is None:
        raise ApiError(422, "OTP_INVALID", "이메일 인증을 다시 진행해 주세요.")
    if otp.consumed_at or otp.invalidated_at or (otp.proof_expires_at or "") <= now:
        raise ApiError(410, "OTP_EXPIRED", "이메일 인증이 만료되었습니다. 다시 인증해 주세요.")
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise ApiError(409, "EMAIL_IN_USE", "이미 가입된 이메일입니다.")
    consumed = db.execute(
        update(EmailOtp)
        .where(EmailOtp.id == otp.id, EmailOtp.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    if consumed.rowcount != 1:
        raise ApiError(410, "OTP_EXPIRED", "이메일 인증이 만료되었습니다. 다시 인증해 주세요.")
    user = User(
        id=str(uuid.uuid4()),
        email=body.email,
        password_hash=password_hash,
        nickname=body.nickname,
        avatar_id=1,
        onboarding_completed=0,
        next_ticket_no=1,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.flush()  # the user row must exist before its session (FK)
        token = _add_session(db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "EMAIL_IN_USE", "이미 가입된 이메일입니다.") from None
    return user, token


def login(db: Session, body: LoginRequest, request: Request) -> tuple[User, str]:
    keys = (
        (f"login:email:{body.email}", settings.login_limit),
        (f"login:ip:{client_ip(request)}", settings.login_ip_limit),
    )
    wait = max(limiter.retry_after(k, limit, settings.login_window) for k, limit in keys)
    if wait:
        raise ApiError(429, "RATE_LIMITED", "잠시 후 다시 시도해 주세요.", retry_after=wait)
    user = db.scalars(select(User).where(User.email == body.email)).first()
    # Unknown emails still pay for one Argon2 verification (dummy hash).
    if not verify_password(user.password_hash if user else None, body.password) or not user:
        for key, _ in keys:
            limiter.add(key)
        raise ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.")
    begin_immediate(db)
    token = _add_session(db, user.id)
    db.commit()
    return user, token


def logout(db: Session, request: Request) -> None:
    found = _active_session(db, request)
    if found:
        begin_immediate(db)
        db.execute(
            update(LoginSession)
            .where(LoginSession.id == found[0].id, LoginSession.revoked_at.is_(None))
            .values(revoked_at=clock.to_db(clock.now()))
        )
        db.commit()
