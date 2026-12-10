"""FGL-04: OTP send/verify, register, login, session and logout."""

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.core import security
from app.core.config import settings
from app.core.db import SessionLocal
from app.models import EmailOtp, User
from app.models import Session as LoginSession
from app.services.mail import MailError
from tests.conftest import PASSWORD, get_proof, new_client, register, send_code, unique_email


def otp_row(challenge_id: str) -> EmailOtp:
    with SessionLocal() as db:
        return db.get(EmailOtp, challenge_id)


def verify(client, email, challenge_id, code):
    return client.post(
        "/api/auth/otp/verify", json={"email": email, "challenge_id": challenge_id, "code": code}
    )


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def register_body(email, proof, **over):
    body = {
        "email": email,
        "email_proof": proof,
        "nickname": "테스터",
        "password": PASSWORD,
        "password_confirm": PASSWORD,
    }
    return body | over


def parallel(n, fn):
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(lambda _: fn(), range(n)))


# --- OTP send -------------------------------------------------------------------------------


def test_send_returns_challenge_and_stores_only_mac(client, mail):
    email = unique_email()
    res = client.post("/api/auth/otp/send", json={"email": email})
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"challenge_id", "expires_in", "resend_after"}
    assert (body["expires_in"], body["resend_after"]) == (300, 60)
    to, code = mail.sent[-1]
    assert to == email and re.fullmatch(r"[0-9]{6}", code)
    row = otp_row(body["challenge_id"])
    assert code not in row.code_mac and row.code_mac == security.otp_mac(row.id, email, code)
    assert row.attempts == 0 and row.verified_at is None


def test_code_keeps_leading_zeros(monkeypatch):
    monkeypatch.setattr(security.secrets, "randbelow", lambda _: 42)
    assert security.new_otp_code() == "000042"


def test_email_is_normalized(client, mail):
    email = unique_email()
    challenge_id, _ = send_code(client, mail, f"  {email.upper()} ")
    assert otp_row(challenge_id).email == email


def test_resend_within_60s_is_limited_then_allowed(client, mail, clock):
    email = unique_email()
    first, old_code = send_code(client, mail, email)
    res = client.post("/api/auth/otp/send", json={"email": email})
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "OTP_RESEND_LIMIT"
    assert 1 <= int(res.headers["Retry-After"]) <= 60
    clock.advance(seconds=61)
    second, code = send_code(client, mail, email)
    assert second != first
    # A new code retires the previous challenge.
    assert verify(client, email, first, old_code).json()["error"]["code"] == "OTP_EXPIRED"
    assert verify(client, email, second, code).status_code == 200


def test_new_code_invalidates_unused_proof(client, mail, clock):
    email = unique_email()
    proof = get_proof(client, mail, email)
    clock.advance(seconds=61)
    send_code(client, mail, email)
    res = client.post("/api/auth/register", json=register_body(email, proof))
    assert res.status_code == 410 and res.json()["error"]["code"] == "OTP_EXPIRED"


def test_email_send_limit_per_hour(client, mail, clock):
    email = unique_email()
    for _ in range(settings.otp_send_email_limit):
        send_code(client, mail, email)
        clock.advance(seconds=61)
    res = client.post("/api/auth/otp/send", json={"email": email})
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res.headers["Retry-After"]) > 0
    clock.advance(hours=1)
    send_code(client, mail, email)


def test_ip_send_limit(client, mail, monkeypatch):
    monkeypatch.setattr(settings, "otp_send_ip_limit", 2)
    send_code(client, mail, unique_email())
    send_code(client, mail, unique_email())
    res = client.post("/api/auth/otp/send", json={"email": unique_email()})
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in res.headers


def test_concurrent_sends_cannot_bypass_resend_limit(mail):
    email = unique_email()
    results = parallel(
        8, lambda: new_client().post("/api/auth/otp/send", json={"email": email}).status_code
    )
    assert sorted(results) == [200] + [429] * 7
    with SessionLocal() as db:
        rows = db.scalars(select(EmailOtp).where(EmailOtp.email == email)).all()
    assert len(rows) == 1


def test_send_failure_invalidates_challenge_and_returns_503(client, mail):
    class Broken:
        def send_otp(self, to, code):
            raise MailError

    from app.main import app
    from app.services.mail import get_mail_sender

    app.dependency_overrides[get_mail_sender] = lambda: Broken()
    email = unique_email()
    res = client.post("/api/auth/otp/send", json={"email": email})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    with SessionLocal() as db:
        row = db.scalars(select(EmailOtp).where(EmailOtp.email == email)).one()
    assert row.invalidated_at is not None


def test_registered_email_gets_same_send_response(client, mail, clock):
    email = register(new_client(), mail)["email"]
    clock.advance(seconds=61)
    known = client.post("/api/auth/otp/send", json={"email": email})
    fresh = client.post("/api/auth/otp/send", json={"email": unique_email()})
    assert known.status_code == fresh.status_code == 200
    assert set(known.json()) == set(fresh.json())


# --- OTP verify -----------------------------------------------------------------------------


def test_verify_success_returns_proof_and_stores_hash(client, mail):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    res = verify(client, email, challenge_id, code)
    assert res.status_code == 200
    body = res.json()
    assert body["expires_in"] == 600 and len(body["email_proof"]) >= 43  # 256-bit urlsafe
    row = otp_row(challenge_id)
    assert row.proof_hash == hashlib.sha256(body["email_proof"].encode()).hexdigest()


def test_verify_rejects_non_string_or_malformed_code(client, mail):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    for bad in (int(code), "12345", "1234567", "12a456", None):
        res = verify(client, email, challenge_id, bad)
        assert res.status_code == 422 and res.json()["error"]["code"] == "VALIDATION_ERROR"
    assert otp_row(challenge_id).attempts == 0


def test_wrong_code_counts_attempts_until_locked(client, mail):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    for n in range(1, 6):
        res = verify(client, email, challenge_id, wrong(code))
        assert res.status_code == 422 and res.json()["error"]["code"] == "OTP_INVALID"
        assert otp_row(challenge_id).attempts == n
    res = verify(client, email, challenge_id, code)  # even the right code is refused now
    assert res.status_code == 410 and res.json()["error"]["code"] == "OTP_EXPIRED"


def test_concurrent_wrong_codes_cannot_exceed_limit(mail, monkeypatch):
    monkeypatch.setattr(settings, "otp_verify_email_limit", 100)  # isolate the per-challenge cap
    email = unique_email()
    challenge_id, code = send_code(new_client(), mail, email)
    bad = wrong(code)
    results = parallel(12, lambda: verify(new_client(), email, challenge_id, bad).status_code)
    assert results.count(422) == 5 and results.count(410) == 7
    assert otp_row(challenge_id).attempts == 5


def test_expired_code(client, mail, clock):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    clock.advance(seconds=301)
    res = verify(client, email, challenge_id, code)
    assert res.status_code == 410 and res.json()["error"]["code"] == "OTP_EXPIRED"


def test_challenge_cannot_be_verified_twice(client, mail):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    assert verify(client, email, challenge_id, code).status_code == 200
    assert verify(client, email, challenge_id, code).status_code == 410


def test_concurrent_correct_verifies_issue_one_proof(mail):
    email = unique_email()
    challenge_id, code = send_code(new_client(), mail, email)
    results = parallel(6, lambda: verify(new_client(), email, challenge_id, code).status_code)
    assert sorted(results) == [200] + [410] * 5


def test_challenge_bound_to_email(client, mail):
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    res = verify(client, unique_email(), challenge_id, code)
    assert res.status_code == 422 and res.json()["error"]["code"] == "OTP_INVALID"
    res = verify(client, email, "no-such-challenge", code)
    assert res.status_code == 422


def test_verify_ip_limit(client, mail, monkeypatch):
    monkeypatch.setattr(settings, "otp_verify_ip_limit", 2)
    email = unique_email()
    challenge_id, code = send_code(client, mail, email)
    verify(client, email, challenge_id, wrong(code))
    verify(client, email, challenge_id, wrong(code))
    res = verify(client, email, challenge_id, code)
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in res.headers


# --- register -------------------------------------------------------------------------------


def test_register_creates_user_session_and_cookie(client, mail):
    email = unique_email()
    proof = get_proof(client, mail, email)
    res = client.post("/api/auth/register", json=register_body(email, proof, nickname="  키노  "))
    assert res.status_code == 201
    user = res.json()
    assert set(user) == {
        "id",
        "email",
        "nickname",
        "avatar_id",
        "created_at",
        "onboarding_completed",
    }
    assert user["email"] == email and user["nickname"] == "키노"
    assert user["avatar_id"] == 1 and user["onboarding_completed"] is False
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", user["created_at"])

    cookie = res.headers["set-cookie"]
    for part in ("foglio_session=", "HttpOnly", "Max-Age=86400", "Path=/", "SameSite=lax"):
        assert part.lower() in cookie.lower()
    token = client.cookies["foglio_session"]
    assert token not in res.text

    with SessionLocal() as db:
        row = db.get(User, user["id"])
        sessions = db.scalars(select(LoginSession).where(LoginSession.user_id == row.id)).all()
        otp = db.scalars(select(EmailOtp).where(EmailOtp.email == email)).one()
    assert row.password_hash.startswith("$argon2id$") and PASSWORD not in row.password_hash
    assert [s.token_hash for s in sessions] == [hashlib.sha256(token.encode()).hexdigest()]
    assert otp.consumed_at is not None
    assert client.get("/api/me").json()["id"] == user["id"]


def test_register_validation(client, mail):
    email = unique_email()
    proof = get_proof(client, mail, email)
    cases = {
        "password_confirm": {"password_confirm": PASSWORD + "x"},
        "password": {"password": "short", "password_confirm": "short"},
        "nickname": {"nickname": " a "},
    }
    for field, over in cases.items():
        res = client.post("/api/auth/register", json=register_body(email, proof, **over))
        assert res.status_code == 422, over
        assert field in res.json()["error"]["fields"]
        assert PASSWORD not in res.text and "short" not in res.text
    long_pw = "p" * 65
    res = client.post(
        "/api/auth/register",
        json=register_body(email, proof, password=long_pw, password_confirm=long_pw),
    )
    assert res.status_code == 422 and long_pw not in res.text
    res = client.post("/api/auth/register", json=register_body(email, proof, nickname="가" * 21))
    assert res.status_code == 422
    # The proof survives validation failures.
    assert client.post("/api/auth/register", json=register_body(email, proof)).status_code == 201


def test_proof_cannot_be_reused(client, mail):
    email = unique_email()
    proof = get_proof(client, mail, email)
    assert client.post("/api/auth/register", json=register_body(email, proof)).status_code == 201
    res = new_client().post("/api/auth/register", json=register_body(email, proof))
    assert res.status_code == 410


def test_proof_expires_after_10_minutes(client, mail, clock):
    email = unique_email()
    proof = get_proof(client, mail, email)
    clock.advance(seconds=601)
    res = client.post("/api/auth/register", json=register_body(email, proof))
    assert res.status_code == 410 and res.json()["error"]["code"] == "OTP_EXPIRED"


def test_proof_is_bound_to_email(client, mail):
    proof = get_proof(client, mail, unique_email())
    res = client.post("/api/auth/register", json=register_body(unique_email(), proof))
    assert res.status_code == 422 and res.json()["error"]["code"] == "OTP_INVALID"


def test_duplicate_email(client, mail, clock):
    email = register(new_client(), mail)["email"]
    clock.advance(seconds=61)
    proof = get_proof(client, mail, email)
    res = client.post("/api/auth/register", json=register_body(email, proof))
    assert res.status_code == 409 and res.json()["error"]["code"] == "EMAIL_IN_USE"


def test_concurrent_register_uses_proof_once(mail):
    email = unique_email()
    proof = get_proof(new_client(), mail, email)
    results = parallel(
        6,
        lambda: (
            new_client().post("/api/auth/register", json=register_body(email, proof)).status_code
        ),
    )
    assert results.count(201) == 1 and set(results) <= {201, 410}
    with SessionLocal() as db:
        assert len(db.scalars(select(User).where(User.email == email)).all()) == 1


def test_concurrent_register_two_proofs_same_email(mail, clock):
    email = unique_email()
    proofs = []
    for _ in range(2):
        challenge_id, code = send_code(new_client(), mail, email)
        res = verify(new_client(), email, challenge_id, code)
        proofs.append(res.json()["email_proof"])
        clock.advance(seconds=61)
    # The second send retired the first proof; force both live to race the UNIQUE email.
    with SessionLocal() as db:
        for row in db.scalars(select(EmailOtp).where(EmailOtp.email == email)):
            row.invalidated_at = None
        db.commit()
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda p: (
                    new_client()
                    .post("/api/auth/register", json=register_body(email, p))
                    .status_code
                ),
                proofs,
            )
        )
    assert sorted(results) == [201, 409]


# --- login / session / logout ---------------------------------------------------------------


def test_login_creates_new_session_each_time(client, mail):
    email = register(new_client(), mail)["email"]
    tokens = []
    for _ in range(2):
        c = new_client()
        res = c.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert res.status_code == 200 and res.json()["email"] == email
        assert "password" not in res.text and "hash" not in res.text
        tokens.append(c.cookies["foglio_session"])
        assert c.get("/api/me").status_code == 200
    assert tokens[0] != tokens[1]


def test_login_failures_are_indistinguishable(client, mail):
    email = register(new_client(), mail)["email"]
    bad_pw = client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"})
    no_user = client.post(
        "/api/auth/login", json={"email": unique_email(), "password": "wrong-pass"}
    )
    for res in (bad_pw, no_user):
        assert res.status_code == 401
        assert "set-cookie" not in res.headers
    strip = lambda r: {**r.json()["error"], "request_id": None}  # noqa: E731
    assert strip(bad_pw) == strip(no_user)


def test_unknown_email_still_runs_password_hash(client, monkeypatch):
    calls = []
    real = security._hasher

    class Spy:
        def verify(self, h, p):
            calls.append(h)
            return real.verify(h, p)

    monkeypatch.setattr(security, "_hasher", Spy())
    client.post("/api/auth/login", json={"email": unique_email(), "password": "whatever1"})
    assert calls == [security._DUMMY_HASH]


def test_login_email_limit(client, mail):
    email = register(new_client(), mail)["email"]
    for _ in range(settings.login_limit):
        res = client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"})
        assert res.status_code == 401
    res = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res.headers["Retry-After"]) > 0


def test_login_ip_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "login_ip_limit", 2)
    for _ in range(2):
        client.post("/api/auth/login", json={"email": unique_email(), "password": "wrong-pass"})
    res = client.post("/api/auth/login", json={"email": unique_email(), "password": "x" * 8})
    assert res.status_code == 429


def test_session_expires_after_24h(client, mail, clock):
    register(client, mail)
    clock.advance(hours=23, minutes=59)
    assert client.get("/api/me").status_code == 200
    clock.advance(minutes=2)
    res = client.get("/api/me")
    assert res.status_code == 401 and res.json()["error"]["code"] == "AUTH_REQUIRED"


def test_logout_revokes_session_and_clears_cookie(client, mail):
    register(client, mail)
    token = client.cookies["foglio_session"]
    res = client.post("/api/auth/logout")
    assert res.status_code == 204 and res.content == b""
    assert (
        'foglio_session=""' in res.headers["set-cookie"] or "Max-Age=0" in res.headers["set-cookie"]
    )
    with SessionLocal() as db:
        row = db.scalars(
            select(LoginSession).where(
                LoginSession.token_hash == hashlib.sha256(token.encode()).hexdigest()
            )
        ).one()
    assert row.revoked_at is not None
    replay = new_client()
    replay.cookies.set("foglio_session", token)
    assert replay.get("/api/me").status_code == 401


def test_logout_without_or_with_expired_session_is_204(client, mail, clock):
    assert client.post("/api/auth/logout").status_code == 204
    register(client, mail)
    clock.advance(hours=25)
    assert client.post("/api/auth/logout").status_code == 204


def test_unknown_or_tampered_cookie(client, mail):
    register(client, mail)
    token = client.cookies["foglio_session"]
    client.cookies.clear()
    client.cookies.set("foglio_session", token[:-2] + "xx")
    assert client.get("/api/me").status_code == 401
