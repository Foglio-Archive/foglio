"""Process-local TTL + LRU cache for shared (non-personal) upstream data."""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from concurrent.futures import Future
from typing import Any

from app.core import clock

LOAD_WAIT_SECONDS = 30.0  # > one TMDB call with retries (3 x 5 s + backoff)


class LoadTimeout(TimeoutError):
    """A waiter gave up on another request's load (it does not load for itself)."""


class TTLCache:
    """Thread-safe; expired entries are dropped on access and when full.

    ponytail: one process (Web runs a single replica). Never store per-user data here.
    """

    def __init__(self, max_entries: int = 2048) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._loading: dict[Hashable, Future] = {}

    def get(self, key: Hashable) -> Any | None:
        with self._lock:
            return self._fresh(key)

    def _fresh(self, key: Hashable) -> Any | None:  # caller holds the lock
        item = self._data.get(key)
        if item is None:
            return None
        if item[0] <= clock.now().timestamp():
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return item[1]

    def set(self, key: Hashable, value: Any, ttl: float) -> None:
        with self._lock:
            self._store(key, value, ttl)

    def _store(self, key: Hashable, value: Any, ttl: float) -> None:  # caller holds the lock
        now = clock.now().timestamp()
        self._data[key] = (now + ttl, value)
        self._data.move_to_end(key)
        if len(self._data) > self.max_entries:
            for k in [k for k, (exp, _) in self._data.items() if exp <= now]:
                del self._data[k]
        while len(self._data) > self.max_entries:
            self._data.popitem(last=False)  # least recently used

    def get_or_load(self, key: Hashable, ttl: float, load: Callable[[], Any]) -> Any:
        """Single flight: one load per key at a time; only successes are stored.

        The cache lookup and the choice of loader happen under one lock, so a load that just
        finished is never repeated. Requests that arrive during a load wait for it and share
        its result or its exception (one upstream call, not one per waiter); the failure is
        not stored, so the next request loads again. A waiter gives up after
        LOAD_WAIT_SECONDS with LoadTimeout instead of loading for itself. load() runs
        outside the lock.
        """
        with self._lock:
            value = self._fresh(key)
            if value is not None:
                return value
            flight = self._loading.get(key)
            leader = flight is None
            if leader:
                flight = self._loading[key] = Future()
        if not leader:
            try:
                return flight.result(LOAD_WAIT_SECONDS)
            except TimeoutError:
                if flight.done():
                    raise  # the load itself raised a TimeoutError
                raise LoadTimeout() from None
        try:
            value = load()
        except BaseException as exc:
            with self._lock:
                del self._loading[key]
            flight.set_exception(exc)
            raise
        with self._lock:
            self._store(key, value, ttl)
            del self._loading[key]
        flight.set_result(value)
        return value

    def __len__(self) -> int:
        return len(self._data)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


cache = TTLCache()
