"""Email OTP challenges: send (5 min code, 60 s resend) and verify (5 failures, 10 min proof)."""

import hmac
import math
import uuid
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import settings
from app.core.db import begin_immediate
from app.core.errors import ApiError
from app.core.security import client_ip, limiter, new_otp_code, new_token, otp_mac, sha256_hex
from app.models import EmailOtp
from app.schemas.auth import EmailProof, OtpChallenge, OtpVerifyRequest
from app.services.mail import MailError, MockMailSender, SesMailSender

CODE_TTL = timedelta(minutes=5)
RESEND_AFTER = timedelta(seconds=60)
PROOF_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5

_EXPIRED = (410, "OTP_EXPIRED", "인증번호가 만료되었습니다. 다시 요청해 주세요.")


def _seconds_until(then: datetime, now: datetime) -> int:
    return max(1, math.ceil((then - now).total_seconds()))


def _rate_limited(wait: int) -> ApiError:
    return ApiError(429, "RATE_LIMITED", "요청이 많습니다. 잠시 후 다시 시도해 주세요.", None, wait)


def send(
    db: Session, email: str, request: Request, sender: SesMailSender | MockMailSender
) -> OtpChallenge:
    wait, _ = limiter.take(
        settings.otp_send_window, (f"otp-send:ip:{client_ip(request)}", settings.otp_send_ip_limit)
    )
    if wait:
        raise _rate_limited(wait)

    begin_immediate(db)  # serializes concurrent sends: the resend check cannot be raced
    now = clock.now()
    now_db = clock.to_db(now)
    latest = db.scalars(
        select(EmailOtp).where(EmailOtp.email == email).order_by(EmailOtp.created_at.desc())
    ).first()
    if latest and latest.resend_after > now_db:
        raise ApiError(
            429,
            "OTP_RESEND_LIMIT",
            "인증번호는 60초 후에 다시 요청할 수 있습니다.",
            retry_after=_seconds_until(clock.from_db(latest.resend_after), now),
        )
    window_start = clock.to_db(now - timedelta(seconds=settings.otp_send_window))
    recent = db.scalars(
        select(EmailOtp.created_at)
        .where(EmailOtp.email == email, EmailOtp.created_at > window_start)
        .order_by(EmailOtp.created_at)
    ).all()
    if len(recent) >= settings.otp_send_email_limit:
        until = clock.from_db(recent[0]) + timedelta(seconds=settings.otp_send_window)
        raise _rate_limited(_seconds_until(until, now))

    # A new code retires every earlier challenge and any proof not yet used for sign-up.
    db.execute(
        update(EmailOtp)
        .where(
            EmailOtp.email == email,
            EmailOtp.invalidated_at.is_(None),
            EmailOtp.consumed_at.is_(None),
        )
        .values(invalidated_at=now_db)
    )
    challenge_id, code = str(uuid.uuid4()), new_otp_code()
    db.add(
        EmailOtp(
            id=challenge_id,
            email=email,
            code_mac=otp_mac(challenge_id, email, code),
            created_at=now_db,
            expires_at=clock.to_db(now + CODE_TTL),
            resend_after=clock.to_db(now + RESEND_AFTER),
            attempts=0,
        )
    )
    db.commit()  # release the write lock before talking to the mail provider

    try:
        sender.send_otp(email, code)
    except MailError:
        begin_immediate(db)
        db.execute(
            update(EmailOtp)
            .where(EmailOtp.id == challenge_id, EmailOtp.invalidated_at.is_(None))
            .values(invalidated_at=clock.to_db(clock.now()))
        )
        db.commit()
        raise ApiError(
            503, "UPSTREAM_UNAVAILABLE", "인증 메일을 보내지 못했습니다. 다시 시도해 주세요."
        ) from None
    return OtpChallenge(
        challenge_id=challenge_id,
        expires_in=int(CODE_TTL.total_seconds()),
        resend_after=int(RESEND_AFTER.total_seconds()),
    )


def verify(db: Session, body: OtpVerifyRequest, request: Request) -> EmailProof:
    # Every attempt counts, unknown challenges included: per email (spread over challenges)
    # and per IP (spread over emails).
    wait, _ = limiter.take(
        settings.otp_verify_window,
        (f"otp-verify:email:{body.email}", settings.otp_verify_email_limit),
        (f"otp-verify:ip:{client_ip(request)}", settings.otp_verify_ip_limit),
    )
    if wait:
        raise _rate_limited(wait)

    begin_immediate(db)  # one verification per challenge at a time: attempts cannot be raced
    now = clock.now()
    now_db = clock.to_db(now)
    otp = db.get(EmailOtp, body.challenge_id)
    if otp is None or otp.email != body.email:
        raise ApiError(422, "OTP_INVALID", "인증번호가 올바르지 않습니다.")
    if (
        otp.verified_at
        or otp.invalidated_at
        or otp.attempts >= MAX_ATTEMPTS
        or otp.expires_at <= now_db
    ):
        raise ApiError(*_EXPIRED)

    expected = otp_mac(otp.id, otp.email, body.code)
    if not hmac.compare_digest(expected, otp.code_mac):
        db.execute(
            update(EmailOtp)
            .where(EmailOtp.id == otp.id, EmailOtp.attempts < MAX_ATTEMPTS)
            .values(attempts=EmailOtp.attempts + 1)
        )
        db.commit()  # the failure counts even though the response is an error
        raise ApiError(422, "OTP_INVALID", "인증번호가 올바르지 않습니다.")

    proof = new_token()
    db.execute(
        update(EmailOtp)
        .where(EmailOtp.id == otp.id, EmailOtp.verified_at.is_(None))
        .values(
            verified_at=now_db,
            proof_hash=sha256_hex(proof),
            proof_expires_at=clock.to_db(now + PROOF_TTL),
        )
    )
    db.commit()
    return EmailProof(email_proof=proof, expires_in=int(PROOF_TTL.total_seconds()))
