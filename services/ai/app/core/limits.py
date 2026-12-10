"""In-process chat limits (one AI process, no Redis): requests per user per minute, chats per
user at once, chats in the whole service at once.

A slot is released by whoever finishes the work, not by the HTTP response: a cancelled chat
keeps its slot until its worker thread (and any Bedrock call it started) actually returns."""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

WINDOW = 60.0


class ChatLimiter:
    def __init__(
        self,
        per_minute: int,
        per_user: int,
        service: int,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.per_minute, self.per_user, self.service, self.now = per_minute, per_user, service, now
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}
        self._active: dict[str, int] = {}
        self._running = 0
        self._service_only = 0  # internal calls (Game quiz): no user, service count only

    def acquire_service(self) -> int | None:
        """A slot in the whole-service count only (an internal call has no user, and no
        made-up user id is used): None on success, else Retry-After seconds."""
        with self._lock:
            if self._running >= self.service:
                return 5
            self._running += 1
            self._service_only += 1
            return None

    def release_service(self) -> None:
        with self._lock:
            if self._service_only > 0:
                self._service_only -= 1
                self._running -= 1

    def acquire(self, user_id: str) -> int | None:
        """Take a slot: None on success, else the Retry-After seconds (nothing is taken)."""
        with self._lock:
            now = self.now()
            self._prune(now)
            hits = self._hits.get(user_id, deque())
            if len(hits) >= self.per_minute:
                return max(1, math.ceil(hits[0] + WINDOW - now))
            if self._active.get(user_id, 0) >= self.per_user or self._running >= self.service:
                return 5
            hits.append(now)
            self._hits[user_id] = hits
            self._active[user_id] = self._active.get(user_id, 0) + 1
            self._running += 1
            return None

    def release(self, user_id: str) -> None:
        """Return one slot taken by acquire(); a user without a slot changes nothing."""
        with self._lock:
            if user_id not in self._active:
                return
            left = self._active[user_id] - 1
            if left > 0:
                self._active[user_id] = left
            else:
                self._active.pop(user_id, None)
            self._running = max(0, self._running - 1)

    def _prune(self, now: float) -> None:
        """Drop expired timestamps and empty users so the table does not grow forever."""
        for user_id in list(self._hits):
            hits = self._hits[user_id]
            while hits and hits[0] <= now - WINDOW:
                hits.popleft()
            if not hits:
                del self._hits[user_id]

    def sizes(self) -> tuple[int, int, int]:  # for tests and logs
        with self._lock:
            return len(self._hits), len(self._active), self._running
