"""Process-local TTL + LRU cache for shared (non-personal) upstream data."""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

from app.core import clock


class TTLCache:
    """Thread-safe; expired entries are dropped on access and when full.

    ponytail: one process (Web runs a single replica). Never store per-user data here.
    """

    def __init__(self, max_entries: int = 2048) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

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
        """Only successful loads are stored; exceptions propagate uncached."""
        value = self.get(key)
        if value is None:
            value = load()
            self.set(key, value, ttl)
        return value

    def __len__(self) -> int:
        return len(self._data)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


cache = TTLCache()
