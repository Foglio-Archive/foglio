"""Start-up OTT mapping (providers.ensure via app.prestart): sync only what is missing,
never stop the API on a TMDB failure, never touch user subscriptions."""

import json
import logging

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import prestart
from app.core import config
from app.core.db import SessionLocal
from app.models import Provider, UserProvider
from app.services import providers
from tests.conftest import onboarded_client

PATH = "/watch/providers/movie"
LIVE_KR = {
    "results": [
        {"provider_id": i, "provider_name": n, "logo_path": f"/{i}.png"}
        for i, n in [(8, "Netflix"), (97, "Watcha"), (119, "Amazon Prime Video"),
                     (337, "Disney Plus"), (350, "Apple TV"), (356, "wavve"),
                     (1796, "Netflix Standard with Ads"), (1883, "TVING")]
    ]
}  # fmt: skip
ACTIVE = {
    "netflix": ([8], 1), "disney_plus": ([337], 1), "wavve": ([356], 1), "watcha": ([97], 1),
    "tving": ([1883], 1), "apple_tv": ([350], 1), "prime_video": ([119], 1),
    "coupang_play": ([], 0),
}  # fmt: skip


def mapping(engine) -> dict:
    with Session(engine) as db:
        return {
            p.code: (json.loads(p.tmdb_provider_ids_json), p.available_for_filter)
            for p in db.scalars(select(Provider))
        }


@pytest.fixture
def run_prestart(monkeypatch, migrated_engine, db_url):
    monkeypatch.setattr(config.settings, "database_url", db_url)
    monkeypatch.setattr(prestart, "engine", migrated_engine)
    return prestart.main


def test_fresh_db_syncs_on_start_and_rerun_skips_tmdb(fake_tmdb, run_prestart, migrated_engine):
    fake_tmdb.route(PATH, LIVE_KR)
    assert all(v == ([], 0) for v in mapping(migrated_engine).values())  # seed only

    assert run_prestart() == 0
    assert mapping(migrated_engine) == ACTIVE
    assert fake_tmdb.count(PATH) == 1

    assert run_prestart() == 0  # restart on a healthy DB
    assert fake_tmdb.count(PATH) == 1  # no extra TMDB call
    assert mapping(migrated_engine) == ACTIVE


def test_partial_mapping_is_repaired_without_touching_others(fake_tmdb, migrated_engine):
    fake_tmdb.route(PATH, LIVE_KR)
    with Session(migrated_engine) as db:
        assert providers.ensure(db) is True
    with migrated_engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE providers SET available_for_filter=0, tmdb_provider_ids_json='[]' "
            "WHERE code='wavve'"
        )
        conn.exec_driver_sql("UPDATE providers SET logo_path='/kept.png' WHERE code='netflix'")
    with Session(migrated_engine) as db:
        assert providers.unmapped_codes(db) == ["wavve"]
        assert providers.ensure(db) is True
    after = mapping(migrated_engine)
    assert after == ACTIVE
    with Session(migrated_engine) as db:  # only the missing code was rewritten
        assert (
            db.scalar(select(Provider.logo_path).where(Provider.code == "netflix")) == "/kept.png"
        )


def test_tmdb_failure_keeps_rows_and_api_still_starts(fake_tmdb, run_prestart, migrated_engine,
                                                      capfd):  # fmt: skip
    fake_tmdb.route(PATH, (503, {}))
    before = mapping(migrated_engine)
    assert run_prestart() == 0  # uvicorn still starts
    assert mapping(migrated_engine) == before  # nothing written
    # prestart's alembic fileConfig replaces root handlers (caplog included), so read stderr.
    err = capfd.readouterr().err
    assert "ERROR [app.providers] provider sync failed" in err
    assert "retry: python -m app.services.providers sync" in err
    assert "provider sync done" not in err and "provider mapping ok" not in err


def test_ids_missing_from_live_list_are_reported_not_marked_done(fake_tmdb, migrated_engine,
                                                                 caplog):  # fmt: skip
    live = {"results": [p for p in LIVE_KR["results"] if p["provider_id"] != 1883]}  # no TVING
    fake_tmdb.route(PATH, live)
    with caplog.at_level(logging.INFO), Session(migrated_engine) as db:
        assert providers.ensure(db) is False
    assert mapping(migrated_engine)["tving"] == ([], 0)
    assert mapping(migrated_engine)["netflix"] == ([8], 1)  # the rest still applied
    assert any("incomplete" in r.getMessage() and "tving" in r.getMessage()
               for r in caplog.records if r.levelno >= logging.ERROR)  # fmt: skip


@pytest.fixture
def restore_providers():
    with SessionLocal() as db:
        saved = [(p.code, p.tmdb_provider_ids_json, p.logo_path, p.available_for_filter)
                 for p in db.scalars(select(Provider))]  # fmt: skip
    yield
    with SessionLocal() as db:
        for code, ids, logo, available in saved:
            db.execute(update(Provider).where(Provider.code == code)
                       .values(tmdb_provider_ids_json=ids, logo_path=logo,
                               available_for_filter=available))  # fmt: skip
        db.commit()


def test_user_subscriptions_are_not_changed(fake_tmdb, mail, restore_providers):
    fake_tmdb.route(PATH, LIVE_KR)
    client = onboarded_client(mail, providers=("netflix", "wavve"))
    with SessionLocal() as db:
        db.execute(update(Provider).where(Provider.code == "wavve").values(available_for_filter=0))
        db.commit()
        subs_before = sorted(db.execute(select(UserProvider.user_id, UserProvider.provider_code)))
        assert providers.ensure(db) is True
        subs_after = sorted(db.execute(select(UserProvider.user_id, UserProvider.provider_code)))
    assert subs_after == subs_before
    assert sorted(client.get("/api/me/settings").json()["provider_codes"]) == ["netflix", "wavve"]
