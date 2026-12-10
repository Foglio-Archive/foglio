"""FGL-05: TMDB client (auth, retries, error mapping, concurrency) and the TTL/LRU cache."""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from urllib3.exceptions import ReadTimeoutError

from app.clients.tmdb import (
    TTL_LIST,
    TmdbBadResponse,
    TmdbClient,
    TmdbNotFound,
    TmdbUnavailable,
    tmdb,
)
from app.core.cache import TTLCache
from tests.conftest import TMDB_TOKEN, new_client


def timeout() -> ReadTimeoutError:
    return ReadTimeoutError(None, "/movie/1", "read timed out")


def test_bearer_token_and_params(fake_tmdb):
    fake_tmdb.route("/movie/1", {"id": 1})
    assert tmdb.get("/movie/1", {"language": "ko-KR", "skip": None}) == {"id": 1}
    path, params, headers = fake_tmdb.calls[0]
    assert headers["Authorization"] == f"Bearer {TMDB_TOKEN}"
    assert headers["Accept"] == "application/json"
    assert params == {"language": "ko-KR"}  # None values are not sent


def test_timeouts_retry_twice_then_503(fake_tmdb):
    fake_tmdb.route("/movie/1", timeout())
    with pytest.raises(TmdbUnavailable) as err:
        tmdb.get("/movie/1")
    assert err.value.status == 503 and err.value.code == "UPSTREAM_UNAVAILABLE"
    assert fake_tmdb.count("/movie/1") == 3  # 1 + 2 retries
    waits = [f["s"] for p, f, _ in fake_tmdb.calls if p == "sleep"]
    assert len(waits) == 2 and 0.25 <= waits[0] <= 0.5 and 0.5 <= waits[1] <= 0.75  # 2^n + jitter


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_transient_status_retried_then_succeeds(fake_tmdb, status):
    fake_tmdb.route("/movie/1", (status, {}), (status, {}), {"id": 1})
    assert tmdb.get("/movie/1") == {"id": 1}
    assert fake_tmdb.count("/movie/1") == 3


def test_retry_after_is_honoured_and_capped(fake_tmdb):
    fake_tmdb.route("/movie/1", (429, {}, {"Retry-After": "2"}), {"id": 1})
    assert tmdb.get("/movie/1") == {"id": 1}
    assert [f["s"] for p, f, _ in fake_tmdb.calls if p == "sleep"] == [2.0]

    fake_tmdb.route("/movie/2", (429, {}, {"Retry-After": "120"}), {"id": 2})
    with pytest.raises(TmdbUnavailable):
        tmdb.get("/movie/2")  # asked to wait too long: fail fast, no retry
    assert fake_tmdb.count("/movie/2") == 1


def test_persistent_5xx_is_503_after_three_attempts(fake_tmdb):
    fake_tmdb.route("/movie/1", (500, {}))
    with pytest.raises(TmdbUnavailable):
        tmdb.get("/movie/1")
    assert fake_tmdb.count("/movie/1") == 3


@pytest.mark.parametrize(
    ("status", "error"),
    [(404, TmdbNotFound), (400, TmdbBadResponse), (422, TmdbBadResponse), (401, TmdbUnavailable)],
)
def test_non_retryable_statuses(fake_tmdb, status, error):
    fake_tmdb.route("/movie/1", (status, {"status_message": "secret upstream text"}))
    with pytest.raises(error):
        tmdb.get("/movie/1")
    assert fake_tmdb.count("/movie/1") == 1


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'"text"', b""])
def test_malformed_body_is_502(fake_tmdb, body):
    fake_tmdb.route("/movie/1", (200, body))
    with pytest.raises(TmdbBadResponse) as err:
        tmdb.get("/movie/1")
    assert err.value.status == 502 and err.value.code == "UPSTREAM_ERROR"


def test_missing_token_fails_without_calling(fake_tmdb, monkeypatch):
    monkeypatch.setattr(tmdb, "_token", "")
    with pytest.raises(TmdbUnavailable):
        tmdb.get("/movie/1")
    assert fake_tmdb.calls == []


def test_cache_hit_miss_and_ttl(fake_tmdb, clock):
    fake_tmdb.route("/movie/1", {"id": 1})
    tmdb.get("/movie/1", {"language": "ko-KR"}, ttl=TTL_LIST)
    tmdb.get("/movie/1", {"language": "ko-KR"}, ttl=TTL_LIST)  # hit
    assert fake_tmdb.count("/movie/1") == 1
    tmdb.get("/movie/1", {"language": "en-US"}, ttl=TTL_LIST)  # language is part of the key
    assert fake_tmdb.count("/movie/1") == 2
    clock.advance(seconds=TTL_LIST + 1)
    tmdb.get("/movie/1", {"language": "ko-KR"}, ttl=TTL_LIST)  # expired: miss
    assert fake_tmdb.count("/movie/1") == 3


def test_errors_are_never_cached(fake_tmdb):
    fake_tmdb.route("/movie/1", (500, {}), (500, {}), (500, {}), {"id": 1})
    with pytest.raises(TmdbUnavailable):
        tmdb.get("/movie/1", ttl=TTL_LIST)
    assert tmdb.get("/movie/1", ttl=TTL_LIST) == {"id": 1}
    fake_tmdb.route("/movie/2", (404, {}), {"id": 2})
    with pytest.raises(TmdbNotFound):
        tmdb.get("/movie/2", ttl=TTL_LIST)
    assert tmdb.get("/movie/2", ttl=TTL_LIST) == {"id": 2}


def test_cache_lru_bound_and_expiry(clock):
    c = TTLCache(max_entries=3)
    c.set("a", 1, 10)
    c.set("b", 2, 10)
    c.set("c", 3, 10)
    assert c.get("a") == 1  # a is now most recent
    c.set("d", 4, 10)  # evicts b (least recently used)
    assert c.get("b") is None and len(c) == 3
    c.set("short", 5, 1)
    clock.advance(seconds=2)
    assert c.get("short") is None
    for i in range(10):
        c.set(i, i, 1)
    clock.advance(seconds=2)
    c.set("fresh", 1, 10)  # full: expired entries are purged first
    assert len(c) == 1


def test_cache_is_thread_safe():
    c = TTLCache(max_entries=100)

    def work(n):
        for i in range(500):
            c.set((n, i % 150), i, 60)
            c.get((n, (i * 7) % 150))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(work, range(8)))
    assert len(c) == 100


def test_concurrent_calls_are_capped():
    active, peak, lock = 0, 0, threading.Lock()

    class SlowHttp:
        def request(self, *_, **__):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            from types import SimpleNamespace

            return SimpleNamespace(status=200, data=b'{"ok": true}', headers={})

    client = TmdbClient("t", timeout=5, max_concurrency=2)
    client._http = SlowHttp()
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: client.get("/movie/1"), range(6)))
    assert peak == 2


def test_token_and_upstream_text_never_logged_or_returned(fake_tmdb, caplog, mail):
    from tests.conftest import onboarded_client

    caplog.set_level(logging.DEBUG)
    client = onboarded_client(mail)
    fake_tmdb.route("/movie/5", (500, {"status_message": "upstream-secret-detail"}))
    res = client.get("/api/movies/5")
    assert res.status_code == 503 and res.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    fake_tmdb.route("/movie/6", (400, {"status_message": "upstream-secret-detail"}))
    res = client.get("/api/movies/6")
    assert res.status_code == 502 and res.json()["error"]["code"] == "UPSTREAM_ERROR"
    for text in (caplog.text, res.text):
        assert TMDB_TOKEN not in text and "upstream-secret-detail" not in text


def test_health_does_not_depend_on_tmdb(monkeypatch):
    monkeypatch.setattr(tmdb, "_token", "")
    client = new_client()
    assert client.get("/api/health/live").status_code == 200
    assert client.get("/api/health/ready").status_code == 200


def _concurrently(n: int, fn) -> list:
    """Run fn in n threads; results (or raised exceptions) in completion order."""
    out: list = []

    def run():
        try:
            out.append(fn())
        except Exception as exc:  # noqa: BLE001 - collected for the assertion
            out.append(exc)

    threads = [threading.Thread(target=run) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    return out


def test_concurrent_identical_requests_share_one_upstream_call(fake_tmdb):
    gate = threading.Event()

    def slow(params):
        gate.wait(2)  # hold the first call until every thread is waiting on it
        return {"ok": 1}

    fake_tmdb.route("/movie/popular", slow)
    threading.Timer(0.3, gate.set).start()
    out = _concurrently(5, lambda: tmdb.get("/movie/popular", {"page": 1}, ttl=300))
    assert out == [{"ok": 1}] * 5
    assert fake_tmdb.count("/movie/popular") == 1


def test_single_flight_failure_is_shared_once_then_retried(fake_tmdb):
    gate = threading.Event()

    def slow_missing(params):
        gate.wait(2)
        return (404, {})

    fake_tmdb.route("/movie/popular", slow_missing)
    threading.Timer(0.3, gate.set).start()
    out = _concurrently(3, lambda: tmdb.get("/movie/popular", {"page": 1}, ttl=300))
    assert len(out) == 3 and all(isinstance(o, TmdbNotFound) for o in out)
    assert fake_tmdb.count("/movie/popular") == 1  # waiters shared the failure, no stampede
    fake_tmdb.route("/movie/popular", {"ok": 2})
    assert tmdb.get("/movie/popular", {"page": 1}, ttl=300) == {"ok": 2}  # failure not cached
    assert tmdb.get("/movie/popular", {"page": 1}, ttl=300) == {"ok": 2}  # recovered + cached
    assert fake_tmdb.count("/movie/popular") == 2


def test_single_flight_waiter_timeout_does_not_call_upstream(fake_tmdb, monkeypatch):
    from app.core import cache as cache_module

    monkeypatch.setattr(cache_module, "LOAD_WAIT_SECONDS", 0.2)
    gate = threading.Event()
    fake_tmdb.route("/movie/popular", lambda params: gate.wait(3) and {"ok": 1})
    leader: list = []
    t = threading.Thread(target=lambda: leader.append(tmdb.get("/movie/popular", ttl=300)))
    t.start()
    for _ in range(100):  # until the leader's call is in flight
        if fake_tmdb.count("/movie/popular"):
            break
        time.sleep(0.01)
    with pytest.raises(TmdbUnavailable):
        tmdb.get("/movie/popular", ttl=300)
    assert fake_tmdb.count("/movie/popular") == 1  # the waiter gave up, it did not load
    gate.set()
    t.join(5)
    assert leader == [{"ok": 1}] and tmdb.get("/movie/popular", ttl=300) == {"ok": 1}
    assert fake_tmdb.count("/movie/popular") == 1


def test_single_flight_lookup_and_leader_choice_are_atomic():
    """A load finishing between a miss and the leader choice must not be repeated."""
    c = TTLCache()
    loads: list[str] = []
    real_get, raced = c.get, []

    def racing_get(key):
        value = real_get(key)
        if value is None and not raced:  # another request completes its load right now
            raced.append(1)
            c.get_or_load(key, 60, lambda: loads.append("other") or "v")
        return value

    c.get = racing_get  # used by a lookup that is separate from the leader choice
    c.get_or_load("k", 60, lambda: loads.append("me") or "v2")
    assert len(loads) == 1  # one upstream load in total, whoever did it


def test_get_or_load_success_failure_and_recovery():
    c, calls = TTLCache(), []

    def boom():
        calls.append("boom")
        raise TmdbUnavailable()

    with pytest.raises(TmdbUnavailable):
        c.get_or_load("k", 60, boom)
    assert c.get("k") is None and len(c) == 0  # failure not stored
    assert c.get_or_load("k", 60, lambda: calls.append("ok") or 7) == 7
    assert c.get_or_load("k", 60, boom) == 7  # cached success, no reload
    assert calls == ["boom", "ok"]
