"""Batas laju jendela tetap berbasis Mongo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from platform_data import collections, errors, specs
from platform_data.bizdate import now_utc


async def hit(org_id: str, bucket: str, *, limit: int, window_seconds: int) -> int:
    """Catat satu hit; kembalikan hitungan jendela. Melebihi `limit` -> RateLimited (hit tetap dihitung)."""
    epoch = int(now_utc().timestamp())
    start_ts = epoch - epoch % window_seconds
    window_start = datetime.fromtimestamp(start_ts, UTC)
    coll = collections.raw(specs.RATE_COUNTERS)
    key = {"org_id": org_id, "bucket": bucket, "window_start": window_start}
    update = {
        "$inc": {"count": 1},
        "$setOnInsert": {
            "id": f"{org_id}:{bucket}:{start_ts}",
            "expires_at": window_start + timedelta(seconds=window_seconds + 60),
        },
    }
    try:
        doc = await coll.find_one_and_update(key, update, upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:  # balapan upsert: dokumen kini ada
        doc = await coll.find_one_and_update(key, update, upsert=True, return_document=ReturnDocument.AFTER)
    count = int(doc["count"])
    if count > limit:
        raise errors.RateLimited()
    return count
