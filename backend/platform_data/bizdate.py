"""Tanggal bisnis: `*_at` aware UTC, `*_date` YYYY-MM-DD di zona kawasan, `period` YYYY-MM."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TZ = "Asia/Jakarta"
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_PERIOD_RE = re.compile(r"\d{4}-\d{2}")


def now_utc() -> datetime:
    return datetime.now(UTC)


def local_date(at: datetime, tz: str = DEFAULT_TZ) -> str:
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("datetime naif ditolak; wajib aware")
    return at.astimezone(ZoneInfo(tz)).date().isoformat()


def estate_today(estate: Mapping[str, Any], now: datetime | None = None) -> str:
    return local_date(now if now is not None else now_utc(), estate.get("timezone") or DEFAULT_TZ)


def period_of(date_str: str) -> str:
    if not isinstance(date_str, str) or not _DATE_RE.fullmatch(date_str):
        raise ValueError(f"tanggal harus YYYY-MM-DD: {date_str!r}")
    date.fromisoformat(date_str)  # tolak 2027-02-30 dst.
    return date_str[:7]


def period_of_instant(at: datetime, tz: str = DEFAULT_TZ) -> str:
    return period_of(local_date(at, tz))


def next_period(period: str) -> str:
    """Periode bulan berikutnya: `2026-12` -> `2027-01`."""
    if not isinstance(period, str) or not _PERIOD_RE.fullmatch(period):
        raise ValueError(f"period harus YYYY-MM: {period!r}")
    year, month = int(period[:4]), int(period[5:])
    if not 1 <= month <= 12:
        raise ValueError(f"bulan tidak valid: {period!r}")
    return f"{year + month // 12:04d}-{month % 12 + 1:02d}"


def due_date_for(period: str, settings: Mapping[str, Any]) -> str:
    if not isinstance(period, str) or not _PERIOD_RE.fullmatch(period):
        raise ValueError(f"period harus YYYY-MM: {period!r}")
    day = settings.get("due_day", 10)
    if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 28:
        raise ValueError("due_day harus 1..28")
    out = f"{period}-{day:02d}"
    period_of(out)  # validasi bulan
    return out
