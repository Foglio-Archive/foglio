"""Password hashing, opaque tokens, OTP codes and in-memory request limits."""

import hashlib
import hmac
import math
import secrets
import threading
from collections import deque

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
    """Sliding-window counters per key; expired hits and idle keys are swept periodically.

    ponytail: process memory, correct for the single Web replica (SQLite, Recreate/1 replica);
    move to a shared store if Web ever runs more than one process.
    """

    SWEEP_EVERY = 60.0  # seconds between full sweeps of idle keys

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            hits = self._hits[key]
            while hits and hits[0] <= now - self._windows[key]:
                hits.popleft()
            if not hits:
                del self._hits[key], self._windows[key]
        self._last_sweep = now

    def take(self, window: int, *rules: tuple[str, int]) -> tuple[int, float]:
        """Count one hit on every key, atomically, only if all are under their limit.

        Returns (0, stamp) when counted (pass stamp to release) or (seconds to wait, 0).
        """
        now = clock.now().timestamp()
        with self._lock:
            if now - self._last_sweep >= self.SWEEP_EVERY:
                self._sweep(now)
            wait = 0
            for key, limit in rules:
                hits = self._hits.get(key, ())
                live = [t for t in hits if t > now - window]
                if len(live) >= limit:
                    wait = max(wait, math.ceil(live[-limit] + window - now), 1)
            if wait:
                return wait, 0.0
            for key, _ in rules:
                self._hits.setdefault(key, deque()).append(now)
                self._windows[key] = window
            return 0, now

    def release(self, stamp: float, *keys: str) -> None:
        """Undo a take() (e.g. a login that turned out to be valid)."""
        with self._lock:
            for key in keys:
                hits = self._hits.get(key)
                if hits and stamp in hits:
                    hits.remove(stamp)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._windows.clear()
            self._last_sweep = 0.0


limiter = RateLimiter()
