"""Verified KR OTT mapping (Foglio code -> TMDB provider ids) applied to the providers table.

VERIFIED is filled only from a real TMDB KR /watch/providers/movie response checked by a
person and recorded in docs/evidence (one product per code; ad tiers and channel add-ons
are separate TMDB providers and are not merged without evidence). Codes not listed keep
their row unchanged, so they stay available_for_filter=0 until verified.

    python -m app.services.providers report   # print the live KR list for review
    python -m app.services.providers sync     # apply VERIFIED (idempotent)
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
