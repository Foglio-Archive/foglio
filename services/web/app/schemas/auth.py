import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, field_validator

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("올바른 이메일 형식이 아닙니다.")
    return value


Email = Annotated[str, StringConstraints(strict=True), AfterValidator(_normalize_email)]
Nickname = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=2, max_length=20)
]
Password = Annotated[str, StringConstraints(strict=True, min_length=8, max_length=64)]
Token = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OtpSendRequest(Request):
    email: Email


class OtpChallenge(BaseModel):
    challenge_id: str
    expires_in: int
    resend_after: int


class OtpVerifyRequest(Request):
    email: Email
    challenge_id: Token
    code: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]{6}$")]


class EmailProof(BaseModel):
    email_proof: str
    expires_in: int


class RegisterRequest(Request):
    email: Email
    email_proof: Token
    nickname: Nickname
    password: Password
    password_confirm: Annotated[str, StringConstraints(strict=True, max_length=64)]

    @field_validator("password_confirm")
    @classmethod
    def _matches(cls, value: str, info) -> str:
        if "password" in info.data and value != info.data["password"]:
            raise ValueError("비밀번호가 일치하지 않습니다.")
        return value


class LoginRequest(Request):
    email: Email
    password: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=64)]
