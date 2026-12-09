"""Password hashing, opaque tokens, OTP codes and in-memory request limits."""

import hashlib
import hmac
import math
import secrets
import threading
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from starlette.requests import Request

from app.core import clock
from app.core.config import settings

# argon2-cffi defaults are Argon2id with the RFC 9106 low-memory profile (m=64 MiB, t=3, p=4).
_hasher = PasswordHasher()
# Verified against unknown emails so login timing does not reveal registration.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))
# Local runs without OTP_HMAC_SECRET get a per-process key; non-local config requires one.
_OTP_KEY = settings.otp_hmac_secret.get_secret_value().encode() or secrets.token_bytes(32)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and bool(password_hash)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    """256-bit random token (session cookie, email proof)."""
    return secrets.token_urlsafe(32)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_mac(challenge_id: str, email: str, code: str) -> str:
    msg = f"{challenge_id}\n{email}\n{code}".encode()
    return hmac.new(_OTP_KEY, msg, hashlib.sha256).hexdigest()


def client_ip(request: Request) -> str:
    if settings.trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Sliding-window counters per key.

    ponytail: process memory, correct for the single Web replica (SQLite, Recreate/1 replica);
    move to a shared store if Web ever runs more than one process.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, window: int, now: float) -> deque[float]:
        hits = self._hits[key]
        while hits and hits[0] <= now - window:
            hits.popleft()
        return hits

    def retry_after(self, key: str, limit: int, window: int) -> int:
        """Seconds until the key is allowed again; 0 when allowed now."""
        now = clock.now().timestamp()
        with self._lock:
            hits = self._prune(key, window, now)
            return 0 if len(hits) < limit else max(1, math.ceil(hits[0] + window - now))

    def add(self, key: str) -> None:
        with self._lock:
            self._hits[key].append(clock.now().timestamp())

    def take(self, key: str, limit: int, window: int) -> int:
        """Count one hit if allowed (atomic); otherwise return the wait in seconds."""
        now = clock.now().timestamp()
        with self._lock:
            hits = self._prune(key, window, now)
            if len(hits) >= limit:
                return max(1, math.ceil(hits[0] + window - now))
            hits.append(now)
            return 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
