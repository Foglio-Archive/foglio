"""OTP mail senders: Amazon SES, or a mock limited to development/test (see config guard)."""

import logging
import uuid
from functools import lru_cache
from pathlib import Path

import boto3

from app.core import clock
from app.core.config import settings

log = logging.getLogger("app.mail")

SUBJECT = "[Foglio] 이메일 인증번호"


class MailError(Exception):
    """Delivery failed; the caller must not report success."""


def _body(code: str) -> str:
    return f"Foglio 인증번호는 {code} 입니다.\n5분 안에 입력해 주세요."


class SesMailSender:
    def __init__(self, region: str, from_email: str) -> None:
        self._region = region
        self._from = from_email
        self._client = None  # created on first send, so a bad setup fails as MailError

    def send_otp(self, to: str, code: str) -> None:
        try:
            if self._client is None:
                self._client = boto3.client("sesv2", region_name=self._region)
            self._client.send_email(
                FromEmailAddress=self._from,
                Destination={"ToAddresses": [to]},
                Content={
                    "Simple": {
                        "Subject": {"Data": SUBJECT, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": _body(code), "Charset": "UTF-8"}},
                    }
                },
            )
        except Exception as exc:  # any SDK/network failure: never leak details to the caller
            code_name = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            log.warning("ses send failed: %s %s", type(exc).__name__, code_name)
            raise MailError from None


class MockMailSender:
    """Keeps messages in memory; with MOCK_MAIL_DIR also writes one file per message.

    File names are random (no user input in paths); the recipient is the first line.
    Never logs the code. Only reachable in development/test.
    """

    def __init__(self, outbox_dir: str = "") -> None:
        self.sent: list[tuple[str, str]] = []
        self._dir = Path(outbox_dir) if outbox_dir else None

    def send_otp(self, to: str, code: str) -> None:
        if self._dir:
            name = f"{clock.now().strftime('%Y%m%dT%H%M%S%f')}-{uuid.uuid4().hex[:8]}.txt"
            try:
                self._dir.mkdir(parents=True, exist_ok=True)
                (self._dir / name).write_text(f"To: {to}\n\n{_body(code)}", encoding="utf-8")
            except OSError as exc:
                log.warning("mock mail write failed: %s", type(exc).__name__)
                raise MailError from None
        self.sent.append((to, code))


@lru_cache
def get_mail_sender() -> SesMailSender | MockMailSender:
    """FastAPI dependency; tests override it with their own sender."""
    provider = settings.effective_mail_provider
    if provider == "ses":
        return SesMailSender(settings.ses_region, settings.ses_from_email)
    if provider == "mock" and settings.is_local:
        return MockMailSender(settings.mock_mail_dir)
    raise RuntimeError("no mail provider configured for this environment")
