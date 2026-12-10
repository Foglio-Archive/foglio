from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.schemas.auth import (
    EmailProof,
    LoginRequest,
    OtpChallenge,
    OtpSendRequest,
    OtpVerifyRequest,
    RegisterRequest,
)
from app.schemas.user import User
from app.services import auth, otp
from app.services.auth import DbSession
from app.services.mail import MockMailSender, SesMailSender, get_mail_sender

router = APIRouter(prefix="/auth", tags=["auth"])

MailSender = Annotated[SesMailSender | MockMailSender, Depends(get_mail_sender)]


@router.post("/otp/send")
def send_otp(
    body: OtpSendRequest, request: Request, db: DbSession, sender: MailSender
) -> OtpChallenge:
    return otp.send(db, body.email, request, sender)


@router.post("/otp/verify")
def verify_otp(body: OtpVerifyRequest, request: Request, db: DbSession) -> EmailProof:
    return otp.verify(db, body, request)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, response: Response, db: DbSession) -> User:
    user, token = auth.register(db, body)
    auth.set_session_cookie(response, token)
    return auth.user_dto(user)


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> User:
    user, token = auth.login(db, body, request)
    auth.set_session_cookie(response, token)
    return auth.user_dto(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: DbSession) -> Response:
    auth.logout(db, request)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    auth.clear_session_cookie(response)
    return response
