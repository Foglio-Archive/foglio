"""Single time source so tests can move the clock (OTP 5 min, proof 10 min, session 24 h)."""

from datetime import UTC, datetime, timedelta, timezone

DB_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
KST = timezone(timedelta(hours=9), "KST")  # Korea has no DST


def now() -> datetime:
    return datetime.now(UTC)


def to_db(dt: datetime) -> str:
    """Fixed-width UTC text: lexicographic order == time order in SQL comparisons."""
    return dt.astimezone(UTC).strftime(DB_FORMAT)


def from_db(value: str) -> datetime:
    return datetime.strptime(value, DB_FORMAT).replace(tzinfo=UTC)


def to_api(db_value: str) -> str:
    """API timestamps are second precision: 2026-12-10T00:00:00Z."""
    return db_value[:19] + "Z"


def kst_date(dt: datetime) -> str:
    """KST calendar date (YYYY-MM-DD) of an instant, the unit for release dates (03 §1)."""
    return dt.astimezone(KST).date().isoformat()


def kst_today() -> str:
    return kst_date(now())
