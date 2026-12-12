"""Verified KR OTT mapping (Foglio code -> TMDB provider ids) applied to the providers table.

VERIFIED is filled only from a real TMDB KR /watch/providers/movie response checked by a
person and recorded in docs/evidence (one product per code; ad tiers and channel add-ons
are separate TMDB providers and are not merged without evidence). Codes not listed keep
their row unchanged, so they stay available_for_filter=0 until verified.

    python -m app.services.providers report   # print the live KR list for review
    python -m app.services.providers sync     # apply VERIFIED (idempotent)

Web start-up (app.prestart) calls ensure(): it syncs only codes that are not mapped yet and
never stops the API when TMDB is down (README "OTT 공급자 매핑" has the recovery steps).
"""

import json
import logging
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.tmdb import REGION, TTL_META, TmdbError, tmdb
from app.core.db import SessionLocal, begin_immediate
from app.models import Provider
from app.services.movies import positive_int, results, text

log = logging.getLogger("app.providers")

# Checked against live TMDB KR data on 2026-12-10 (docs/evidence/FGL-05-B.md §18-19):
# name in /watch/providers/movie?watch_region=KR + sample titles listed as KR flatrate.
# Not mapped: 1796 "Netflix Standard with Ads" (separate product, team decision) and
# coupang_play (absent from TMDB's KR movie list), which stay available_for_filter=0.
VERIFIED: dict[str, list[int]] = {
    "netflix": [8],
    "disney_plus": [337],
    "wavve": [356],
    "watcha": [97],
    "tving": [1883],
    "apple_tv": [350],
    "prime_video": [119],
}


def kr_provider_list() -> dict[int, dict]:
    data = tmdb.get("/watch/providers/movie", {"watch_region": REGION}, TTL_META)
    return {positive_int(p.get("provider_id")): p for p in results(data)}


def sync(db: Session, verified: dict[str, list[int]] = VERIFIED) -> list[str]:
    """Apply verified ids that the live KR list still contains; returns the codes updated.

    TMDB failure raises before any write, so existing mappings are never cleared by an outage.
    User subscriptions (user_providers) are not touched.
    """
    live = kr_provider_list()  # outside the write transaction
    begin_immediate(db)
    updated = []
    for provider in db.scalars(select(Provider).where(Provider.code.in_(verified))):
        ids = sorted(set(verified[provider.code]))
        if not ids or not all(i in live for i in ids):
            log.warning("provider %s: verified ids missing from live KR list", provider.code)
            continue
        logo = live[ids[0]].get("logo_path")
        new = (json.dumps(ids), logo if isinstance(logo, str) else provider.logo_path, 1)
        old = (provider.tmdb_provider_ids_json, provider.logo_path, provider.available_for_filter)
        if new != old:
            provider.tmdb_provider_ids_json, provider.logo_path, provider.available_for_filter = new
            updated.append(provider.code)
    db.commit()
    return updated


def unmapped_codes(db: Session, verified: dict[str, list[int]] = VERIFIED) -> list[str]:
    """Verified codes whose row is not active with exactly the verified ids (read only)."""
    rows = {p.code: p for p in db.scalars(select(Provider).where(Provider.code.in_(verified)))}
    missing = []
    for code, ids in verified.items():
        row = rows.get(code)
        if row is None:
            continue  # seed rows are checked by prestart; sync never creates rows
        try:
            current = json.loads(row.tmdb_provider_ids_json)
        except ValueError:
            current = None
        if row.available_for_filter != 1 or current != sorted(set(ids)):
            missing.append(code)
    db.rollback()  # end the read transaction before sync() takes the write lock
    return sorted(missing)


def ensure(db: Session, verified: dict[str, list[int]] = VERIFIED) -> bool:
    """Start-up check. Calls TMDB only when a verified code is unmapped; never raises.

    Returns True only when every verified code is active afterwards. On failure the
    existing rows are kept (sync() writes nothing before TMDB answers) and the API still
    starts; the error log names the manual retry command.
    """
    retry = "retry: python -m app.services.providers sync"
    try:
        missing = unmapped_codes(db, verified)
        if not missing:
            log.info(
                "provider mapping ok: %d verified codes active (TMDB not called)", len(verified)
            )
            return True
        log.info("provider mapping missing: %s; syncing from TMDB", ", ".join(missing))
        updated = sync(db, {code: verified[code] for code in missing})
        still = unmapped_codes(db, verified)
    except TmdbError as exc:
        db.rollback()
        log.error("provider sync failed: TMDB %s; existing mappings kept, API starts (%s)",
                  exc.code, retry)  # fmt: skip
        return False
    except Exception:
        db.rollback()
        log.exception("provider sync failed; existing mappings kept, API starts (%s)", retry)
        return False
    if still:
        log.error("provider sync incomplete: still unmapped %s (updated: %s; %s)",
                  ", ".join(still), ", ".join(updated) or "none", retry)  # fmt: skip
        return False
    log.info("provider sync done: updated %s", ", ".join(updated) or "none")
    return True


def main(argv: list[str]) -> int:
    try:
        return _run(argv[1] if len(argv) > 1 else "")
    except TmdbError as exc:
        print(f"TMDB error: {exc.code} (no changes made)", file=sys.stderr)
        return 1


def _run(command: str) -> int:
    if command == "report":
        for pid, p in sorted(kr_provider_list().items()):
            print(f"{pid}\t{text(p.get('provider_name'))}")
        return 0
    if command == "sync":
        with SessionLocal() as db:
            print("updated:", ", ".join(sync(db)) or "(none)")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
