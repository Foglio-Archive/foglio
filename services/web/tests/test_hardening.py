"""FGL-04 R1: login reservations, per-email OTP verify limit, proof pre-check, mail failures,
limiter sweep and begin_immediate safety."""

import random
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.db import SessionLocal, begin_immediate, engine
from app.core.security import RateLimiter, limiter
from app.main import app
from app.models import EmailOtp, Genre, User
from app.services import auth as auth_service
from app.services import mail as mail_module
from app.services.mail import MailError, MockMailSender, SesMailSender
from tests.conftest import (
    PASSWORD,
    get_proof,
    new_client,
    register,
    send_code,
    unique_email,
)


def run_parallel(fns):
    with ThreadPoolExecutor(max_workers=len(fns)) as pool:
        return list(pool.map(lambda fn: fn(), fns))


def login(email, password, headers=None):
    return new_client().post(
        "/api/auth/login", json={"email": email, "password": password}, headers=headers or {}
    )


def verify(email, challenge_id, code, headers=None):
    return new_client().post(
        "/api/auth/otp/verify",
        json={"email": email, "challenge_id": challenge_id, "code": code},
        headers=headers or {},
    )


def hits(key: str) -> int:
    return len(limiter._hits.get(key, ()))


@pytest.fixture
def forwarded(monkeypatch):
    """Client IP taken from X-Forwarded-For, so tests can vary it."""
    monkeypatch.setattr(settings, "trust_forwarded_for", True)
    return lambda ip: {"X-Forwarded-For": ip}


# --- R1-01 login reservations ---------------------------------------------------------------


def test_concurrent_wrong_logins_same_email_stop_at_limit(mail):
    email = register(new_client(), mail)["email"]
    codes = [r.status_code for r in run_parallel([lambda: login(email, "wrong-pass")] * 8)]
    assert codes.count(401) == settings.login_limit and codes.count(429) == 3
    assert hits(f"login:email:{email}") == settings.login_limit


def test_concurrent_wrong_logins_same_ip_different_emails(monkeypatch):
    monkeypatch.setattr(settings, "login_ip_limit", 3)
    fns = [lambda: login(unique_email(), "wrong-pass") for _ in range(6)]
    codes = [r.status_code for r in run_parallel(fns)]
    assert codes.count(401) == 3 and codes.count(429) == 3


def test_concurrent_mixed_logins_count_only_failures(mail):
    email = register(new_client(), mail)["email"]
    fns = [lambda: login(email, PASSWORD)] * 4 + [lambda: login(email, "wrong-pass")] * 8
    random.shuffle(fns)
    results = run_parallel(fns)
    codes = [r.status_code for r in results]
    failures = codes.count(401)
    assert failures <= settings.login_limit
    assert set(codes) <= {200, 401, 429} and codes.count(200) + failures + codes.count(429) == 12
    # Successes gave their reservation back: only failures remain counted.
    assert hits(f"login:email:{email}") == failures
    after = login(email, PASSWORD).status_code
    assert after == (429 if failures == settings.login_limit else 200)


def test_valid_logins_do_not_use_failure_budget(mail):
    email = register(new_client(), mail)["email"]
    for _ in range(settings.login_limit * 2):
        assert login(email, PASSWORD).status_code == 200
    assert hits(f"login:email:{email}") == 0


def test_login_error_releases_reservation(mail, monkeypatch):
    email = register(new_client(), mail)["email"]

    def boom(*_):
        raise RuntimeError("hash backend down")

    monkeypatch.setattr(auth_service, "verify_password", boom)
    res = new_client(raise_server_exceptions=False).post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert res.status_code == 500
    assert not [k for k in limiter._hits if k.startswith("login:") and limiter._hits[k]]


def test_argon2_runs_without_limiter_or_db_write_lock(mail, monkeypatch):
    email = register(new_client(), mail)["email"]
    seen = {}
    real = auth_service.verify_password
    db_path = settings.database_url.removeprefix("sqlite:///")

    def spy(password_hash, password):
        seen["limiter_free"] = not limiter._lock.locked()
        conn = sqlite3.connect(db_path, timeout=0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")  # fails at once if a writer holds the lock
            conn.execute("ROLLBACK")
            seen["db_free"] = True
        finally:
            conn.close()
        return real(password_hash, password)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    assert login(email, PASSWORD).status_code == 200
    assert seen == {"limiter_free": True, "db_free": True}


# --- R1-02 OTP verify limit per email -------------------------------------------------------


def test_verify_email_limit_counts_unknown_challenges(mail):
    email = unique_email()
    for _ in range(settings.otp_verify_email_limit):
        assert verify(email, "no-such-challenge", "123456").status_code == 422
    challenge_id, code = send_code(new_client(), mail, email)
    res = verify(email, challenge_id, code)  # right code, but the email is out of attempts
    assert res.status_code == 429 and res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res.headers["Retry-After"]) > 0
    # Another email from the same IP is unaffected.
    assert verify(unique_email(), "no-such-challenge", "123456").status_code == 422


def test_verify_email_limit_survives_ip_change_and_reissue(mail, clock, forwarded):
    email = unique_email()
    for i in range(settings.otp_verify_email_limit):
        verify(email, "no-such-challenge", "123456", forwarded(f"10.0.0.{i}"))
    challenge_id, code = send_code(new_client(), mail, email)  # re-issue does not reset it
    assert verify(email, challenge_id, code, forwarded("10.9.9.9")).status_code == 429
    clock.advance(seconds=settings.otp_verify_window)  # window over: allowed again
    clock.advance(seconds=1)
    challenge_id, code = send_code(new_client(), mail, email)
    assert verify(email, challenge_id, code, forwarded("10.9.9.9")).status_code == 200


def test_concurrent_verifies_same_email(mail):
    email = unique_email()
    fns = [lambda: verify(email, "no-such-challenge", "123456")] * 15
    codes = [r.status_code for r in run_parallel(fns)]
    assert codes.count(422) == settings.otp_verify_email_limit and codes.count(429) == 5


def test_concurrent_verifies_same_ip_many_emails(monkeypatch):
    monkeypatch.setattr(settings, "otp_verify_ip_limit", 5)
    fns = [lambda: verify(unique_email(), "no-such-challenge", "123456") for _ in range(9)]
    codes = [r.status_code for r in run_parallel(fns)]
    assert codes.count(422) == 5 and codes.count(429) == 4


# --- R1-03 register proof pre-check ---------------------------------------------------------


def register_body(email, proof):
    return {
        "email": email,
        "email_proof": proof,
        "nickname": "테스터",
        "password": PASSWORD,
        "password_confirm": PASSWORD,
    }


def test_bad_proof_never_hashes_password(mail, clock, monkeypatch):
    calls = []
    real = auth_service.hash_password
    monkeypatch.setattr(auth_service, "hash_password", lambda p: calls.append(1) or real(p))
    client = new_client()

    email = unique_email()
    res = client.post("/api/auth/register", json=register_body(email, "not-a-proof"))
    assert res.status_code == 422 and res.json()["error"]["code"] == "OTP_INVALID"

    expired = get_proof(client, mail, email)
    clock.advance(minutes=11)
    res = client.post("/api/auth/register", json=register_body(email, expired))
    assert res.status_code == 410

    proof = get_proof(client, mail, email)
    assert client.post("/api/auth/register", json=register_body(email, proof)).status_code == 201
    assert calls == [1]  # only the valid proof was hashed
    res = new_client().post("/api/auth/register", json=register_body(email, proof))
    assert res.status_code == 410  # consumed
    clock.advance(seconds=61)
    fresh = get_proof(new_client(), mail, email)
    res = new_client().post("/api/auth/register", json=register_body(email, fresh))
    assert res.status_code == 409 and res.json()["error"]["code"] == "EMAIL_IN_USE"
    assert calls == [1]


# --- R1-04 mail failures and log hygiene ----------------------------------------------------


def test_mock_mail_file_failure_is_503_and_challenge_is_dead(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    sender = MockMailSender(str(blocker / "outbox"))  # mkdir fails for real
    app.dependency_overrides[mail_module.get_mail_sender] = lambda: sender
    email = unique_email()
    try:
        res = new_client().post("/api/auth/otp/send", json={"email": email})
    finally:
        app.dependency_overrides.pop(mail_module.get_mail_sender, None)
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert sender.sent == []
    with SessionLocal() as db:
        rows = db.scalars(select(EmailOtp).where(EmailOtp.email == email)).all()
    assert len(rows) == 1 and rows[0].invalidated_at is not None
    assert verify(email, rows[0].id, "000000").status_code == 410


def test_mock_mail_file_name_has_no_user_input(tmp_path):
    sender = MockMailSender(str(tmp_path))
    sender.send_otp("../../evil@example.com", "123456")
    (path,) = tmp_path.iterdir()
    assert "evil" not in path.name and "@" not in path.name and path.parent == tmp_path
    assert path.read_text(encoding="utf-8").startswith("To: ../../evil@example.com\n")


def test_ses_client_setup_failure_is_mail_error(monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("no credentials / region")

    monkeypatch.setattr(mail_module.boto3, "client", broken)
    sender = SesMailSender("ap-northeast-2", "no-reply@example.com")  # no SDK call yet
    with pytest.raises(MailError):
        sender.send_otp("a@b.co", "123456")


def test_sqlalchemy_errors_hide_bound_parameters(mail):
    user = register(new_client(), mail)
    with SessionLocal() as db, pytest.raises(IntegrityError) as err:
        db.execute(
            User.__table__.insert().values(
                id="dup",
                email=user["email"],
                password_hash="secret-hash-value",
                nickname="x",
                avatar_id=1,
                onboarding_completed=0,
                next_ticket_no=1,
                created_at="2026-01-01T00:00:00.000000Z",
                updated_at="2026-01-01T00:00:00.000000Z",
            )
        )
    text = str(err.value)
    assert "secret-hash-value" not in text and user["email"] not in text
    assert "hidden" in text


# --- R1-05 limiter memory -------------------------------------------------------------------


def test_limiter_sweeps_expired_hits_and_idle_keys(clock):
    rl = RateLimiter()
    for i in range(1000):
        rl.take(60, (f"short:{i}", 5))
    rl.take(600, ("long", 5))
    clock.advance(seconds=61)
    rl.take(60, ("fresh", 5))  # triggers the sweep
    assert set(rl._hits) == {"long", "fresh"} and set(rl._windows) == {"long", "fresh"}


def test_limiter_take_is_atomic_across_threads():
    rl = RateLimiter()
    barrier = threading.Barrier(16)

    def worker():
        barrier.wait()
        return sum(rl.take(60, ("k", 50), ("ip", 1000))[0] == 0 for _ in range(20))

    assert sum(run_parallel([worker] * 16)) == 50
    assert len(rl._hits["k"]) == 50 and len(rl._hits["ip"]) == 50


def test_limiter_release_returns_only_its_slot(clock):
    rl = RateLimiter()
    _, first = rl.take(60, ("k", 2))
    clock.advance(seconds=1)
    _, second = rl.take(60, ("k", 2))
    assert rl.take(60, ("k", 2))[0] > 0
    rl.release(second, "k")
    assert list(rl._hits["k"]) == [first]
    assert rl.take(60, ("k", 2))[0] == 0


# --- R1-06 begin_immediate safety -----------------------------------------------------------


def genre_name(genre_id: int) -> str:
    with SessionLocal() as db:
        return db.get(Genre, genre_id).name_ko


def test_begin_immediate_never_commits_earlier_writes():
    before = genre_name(28)
    with SessionLocal() as db:
        db.execute(update(Genre).where(Genre.id == 28).values(name_ko="변경됨"))
        begin_immediate(db)  # must roll the stray write back, not commit it
        db.commit()
    assert genre_name(28) == before


def test_begin_immediate_refuses_pending_orm_changes():
    before = genre_name(28)
    with SessionLocal() as db:
        db.get(Genre, 28).name_ko = "변경됨"
        with pytest.raises(RuntimeError):
            begin_immediate(db)
        db.rollback()
    assert genre_name(28) == before


def test_begin_immediate_reloads_objects_read_before(mail):
    email = register(new_client(), mail)["email"]
    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.email == email)).one()
        with engine.begin() as other:  # someone else changes the row meanwhile
            other.execute(update(User).where(User.id == user.id).values(nickname="다른이름"))
        begin_immediate(db)
        assert user.nickname == "다른이름"  # expired and re-read inside the write transaction
        db.rollback()


def test_limits_are_configurable_by_env(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("OTP_VERIFY_EMAIL_LIMIT", "3")
    assert Settings().otp_verify_email_limit == 3
