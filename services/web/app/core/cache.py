"""Process-local TTL + LRU cache for shared (non-personal) upstream data."""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

from app.core import clock

LOAD_WAIT_SECONDS = 30.0  # > one TMDB call with retries (3 x 5 s + backoff)


class TTLCache:
    """Thread-safe; expired entries are dropped on access and when full.

    ponytail: one process (Web runs a single replica). Never store per-user data here.
    """

    def __init__(self, max_entries: int = 2048) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._loading: dict[Hashable, threading.Event] = {}

    def get(self, key: Hashable) -> Any | None:
        now = clock.now().timestamp()
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            if item[0] <= now:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return item[1]

    def set(self, key: Hashable, value: Any, ttl: float) -> None:
        now = clock.now().timestamp()
        with self._lock:
            self._data[key] = (now + ttl, value)
            self._data.move_to_end(key)
            if len(self._data) > self.max_entries:
                for k in [k for k, (exp, _) in self._data.items() if exp <= now]:
                    del self._data[k]
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)  # least recently used

    def get_or_load(self, key: Hashable, ttl: float, load: Callable[[], Any]) -> Any:
        """Only successful loads are stored; exceptions propagate uncached.

        Single flight: concurrent misses for one key wait for the first loader instead of
        repeating the upstream call. If that load fails, each waiter loads for itself.
        """
        value = self.get(key)
        if value is not None:
            return value
        with self._lock:
            loading = self._loading.get(key)
            if loading is None:
                loading = self._loading[key] = threading.Event()
                leader = True
            else:
                leader = False
        if not leader:
            loading.wait(LOAD_WAIT_SECONDS)
            value = self.get(key)
            if value is not None:
                return value
            value = load()
            self.set(key, value, ttl)
            return value
        try:
            value = load()
            self.set(key, value, ttl)
            return value
        finally:
            with self._lock:
                del self._loading[key]
            loading.set()

    def __len__(self) -> int:
        return len(self._data)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


cache = TTLCache()
