"""FGL-04: CSRF, error format, no-store, DB busy, config guards, SES failure, log hygiene."""

import logging
import threading

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.db import IMMEDIATE_OPTION, engine
from app.main import app
from app.services import mail as mail_module
from app.services.mail import MailError, SesMailSender
from tests.conftest import PASSWORD, get_proof, new_client, register, unique_email

STATE_CHANGING = [
    ("post", "/api/auth/otp/send"),
    ("post", "/api/auth/otp/verify"),
    ("post", "/api/auth/register"),
    ("post", "/api/auth/login"),
    ("post", "/api/auth/logout"),
    ("patch", "/api/me"),
    ("put", "/api/me/settings"),
    ("put", "/api/me/settings/providers"),
    ("post", "/api/me/onboarding/complete"),
]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Origin": "http://localhost:3001"},
        {"Origin": "https://localhost:3000"},
        {"Origin": "http://localhost:3000.evil.example"},
        {"Referer": "http://evil.example/login"},
        {"Origin": "http://evil.example", "Referer": "http://localhost:3000/login"},
        # Host/Forwarded never define the allowed origin.
        {"Host": "evil.example", "Origin": "http://evil.example"},
        {"X-Forwarded-Host": "evil.example", "Origin": "http://evil.example"},
        {"Forwarded": "host=evil.example;proto=http", "Origin": "http://evil.example"},
    ],
)
def test_csrf_rejected(headers):
    bare = TestClient(app)
    for method, path in STATE_CHANGING:
        res = getattr(bare, method)(path, json={}, headers=headers)
        assert res.status_code == 403, (method, path, headers)
        assert res.json()["error"]["code"] == "CSRF_REJECTED"


def test_csrf_accepts_matching_origin_or_referer_fallback(mail):
    bare = TestClient(app)
    for headers in (
        {"Origin": "http://localhost:3000"},
        {"Origin": "HTTP://LOCALHOST:3000"},
        {"Referer": "http://localhost:3000/register?step=1"},
    ):
        res = bare.post("/api/auth/otp/send", json={"email": unique_email()}, headers=headers)
        assert res.status_code == 200, headers


def test_csrf_does_not_apply_to_reads():
    assert TestClient(app).get("/api/health/live").status_code == 200


def test_state_changing_body_must_be_json(client):
    res = client.post(
        "/api/auth/login",
        content=f"email=a@b.co&password={PASSWORD}",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    res = client.post("/api/auth/login", content="{}", headers={"Content-Type": "text/plain"})
    assert res.status_code == 415


def test_error_format_and_headers(client):
    res = client.get("/api/me")
    err = res.json()["error"]
    assert set(err) == {"code", "message", "fields", "request_id"}
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["X-Request-ID"] == err["request_id"]
    res = client.get("/api/does-not-exist")
    assert res.status_code == 404 and res.json()["error"]["code"] == "NOT_FOUND"
    res = client.post("/api/me")
    assert res.status_code == 405 and res.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
    res = client.post(
        "/api/auth/login", content="{not json", headers={"Content-Type": "application/json"}
    )
    assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_personalized_responses_are_no_store(client, mail):
    register(client, mail)
    for path in ("/api/me", "/api/me/settings", "/api/catalog/genres"):
        assert client.get(path).headers["Cache-Control"] == "no-store"


def test_validation_errors_do_not_echo_secrets(client):
    secret = "Sup3r-Secret-Password-That-Is-Way-Too-Long-For-The-Limit-Of-64-Characters!!"
    res = client.post(
        "/api/auth/register",
        json={
            "email": "not-an-email",
            "email_proof": "proof-value-xyz",
            "nickname": "x",
            "password": secret,
            "password_confirm": secret,
        },
    )
    assert res.status_code == 422
    assert secret not in res.text and "proof-value-xyz" not in res.text
    res = client.post(
        "/api/auth/otp/verify", json={"email": "a@b.co", "challenge_id": "c", "code": "98765x"}
    )
    assert res.status_code == 422 and "98765x" not in res.text


def test_unhandled_error_is_generic_500(monkeypatch):
    from app.services import auth

    def boom(*_):
        raise RuntimeError("secret internals /path/to/file.py")

    monkeypatch.setattr(auth, "login", boom)
    res = new_client(raise_server_exceptions=False).post(
        "/api/auth/login", json={"email": "a@b.co", "password": "x" * 8}
    )
    assert res.status_code == 500
    assert res.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in res.text and "Traceback" not in res.text


def test_db_busy_returns_503(client, mail, monkeypatch):
    """A real write lock held by another connection, with retries disabled (one 5 s wait)."""
    email = register(new_client(), mail)["email"]
    monkeypatch.setattr(settings, "db_busy_retries", 0)
    locked, release = threading.Event(), threading.Event()

    def hold_lock():
        with engine.connect().execution_options(**{IMMEDIATE_OPTION: True}) as conn:
            conn.begin()  # emits BEGIN IMMEDIATE: holds the write lock
            locked.set()
            release.wait(30)
            conn.rollback()

    holder = threading.Thread(target=hold_lock)
    holder.start()
    assert locked.wait(5)
    try:
        res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    finally:
        release.set()
        holder.join()
    assert res.status_code == 503 and res.json()["error"]["code"] == "DB_BUSY"
    assert "Retry-After" in res.headers
    ok = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert ok.status_code == 200


# --- configuration guards -------------------------------------------------------------------


def test_production_rejects_mock_mail_and_missing_secret():
    base = {"app_env": "production", "public_base_url": "https://foglio.example"}
    secret = "s" * 32
    with pytest.raises(ValidationError):
        Settings(**base, mail_provider="mock", ses_from_email="a@b.co", otp_hmac_secret=secret)
    with pytest.raises(ValidationError):
        Settings(**base, mail_provider="", ses_from_email="a@b.co", otp_hmac_secret=secret)
    with pytest.raises(ValidationError):
        Settings(**base, mail_provider="ses", ses_from_email="a@b.co", otp_hmac_secret="")
    with pytest.raises(ValidationError):
        Settings(**base, mail_provider="ses", ses_from_email="", otp_hmac_secret=secret)
    ok = Settings(**base, mail_provider="ses", ses_from_email="a@b.co", otp_hmac_secret=secret)
    assert ok.cookie_secure is True and ok.effective_mail_provider == "ses"


def test_cookie_secure_only_relaxed_for_local_http():
    assert (
        Settings(app_env="development", public_base_url="http://localhost:3000").cookie_secure
        is False
    )
    assert (
        Settings(app_env="development", public_base_url="https://dev.example").cookie_secure is True
    )
    staging = Settings(
        app_env="staging",
        public_base_url="http://staging.example",
        mail_provider="ses",
        ses_from_email="a@b.co",
        otp_hmac_secret="s" * 32,
    )
    assert staging.cookie_secure is True


def test_mock_sender_refused_outside_local(monkeypatch):
    prod = Settings(
        app_env="production",
        mail_provider="ses",
        ses_from_email="a@b.co",
        otp_hmac_secret="s" * 32,
    )
    object.__setattr__(prod, "mail_provider", "mock")  # bypass validation on purpose
    monkeypatch.setattr(mail_module, "settings", prod)
    mail_module.get_mail_sender.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            mail_module.get_mail_sender()
    finally:
        mail_module.get_mail_sender.cache_clear()


def test_ses_failure_raises_mail_error_and_send_returns_503(client, monkeypatch):
    class FailingClient:
        def send_email(self, **_):
            raise ClientError({"Error": {"Code": "MessageRejected", "Message": "raw"}}, "SendEmail")

    sender = SesMailSender("ap-northeast-2", "no-reply@example.com")
    sender._client = FailingClient()
    with pytest.raises(MailError):
        sender.send_otp("a@b.co", "123456")
    app.dependency_overrides[mail_module.get_mail_sender] = lambda: sender
    try:
        res = client.post("/api/auth/otp/send", json={"email": unique_email()})
    finally:
        app.dependency_overrides.pop(mail_module.get_mail_sender, None)
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert "MessageRejected" not in res.text and "raw" not in res.text


def test_logs_never_contain_secrets(client, mail, caplog):
    caplog.set_level(logging.DEBUG)
    email = unique_email()
    proof = get_proof(client, mail, email)
    code = mail.sent[-1][1]
    client.post(
        "/api/auth/register",
        json={
            "email": email,
            "email_proof": proof,
            "nickname": "로그",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
        },
    )
    token = client.cookies["foglio_session"]
    client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    client.post("/api/auth/logout")
    text = caplog.text
    for secret in (PASSWORD, code, proof, token):
        assert secret not in text
