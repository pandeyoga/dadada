"""Flag `estate.enabled` per org (R3). `enable` dalam transaksi; `disable` tanpa transaksi (rollback T0)."""

from __future__ import annotations

from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from platform_data import collections, errors, readiness, specs
from platform_data.bizdate import now_utc
from platform_data.schema import ActorRef

_NO_ID = {"_id": 0}


def _coll() -> Any:
    return collections.raw(specs.INSTANCE_FLAGS)


async def get(org_id: str) -> dict:
    doc = await _coll().find_one({"id": org_id}, _NO_ID)
    return dict(doc["estate"]) if doc else {"enabled": False}


async def is_enabled(org_id: str) -> bool:
    return bool((await get(org_id)).get("enabled"))


async def enabled_orgs() -> list[str]:
    return [d["org_id"] async for d in _coll().find({"estate.enabled": True}, {"_id": 0, "org_id": 1})]


async def _upsert(org_id: str, fields: dict[str, Any], session: Any) -> dict:
    now = now_utc()
    update = {
        "$set": {**{f"estate.{k}": v for k, v in fields.items()}, "updated_at": now},
        "$setOnInsert": {"id": org_id, "org_id": org_id},
    }
    return await _coll().find_one_and_update(
        {"org_id": org_id},
        update,
        upsert=True,
        projection=_NO_ID,
        return_document=ReturnDocument.AFTER,
        session=session,
    )


async def enable(org_id: str, actor: ActorRef, *, session: Any) -> dict:
    """Nyalakan estate org. Sudah menyala -> dokumen apa adanya: `enabled_at`/`enabled_by` pertama tetap,
    karena R12 (`onboarding_source`) memisahkan BAST live dari *backfill* dengan `enabled_at`. Setelah
    `disable`, `enable` mencatat waktu baru (BAST yang terlewat selama mati menjadi *backfill*)."""
    if session is None or not session.in_transaction:
        raise errors.TxRequired("enable wajib di dalam transaksi")
    r = await readiness.check(force=True)
    if not r.tx_available:
        raise errors.ReplicaSetRequired()
    if not r.ready:
        raise errors.EstateNotReady()
    cur = await _coll().find_one({"org_id": org_id}, _NO_ID, session=session)
    state = (cur or {}).get("estate") or {}
    if state.get("enabled") and state.get("enabled_at"):
        return cur
    return await _upsert(
        org_id, {"enabled": True, "enabled_by": actor.model_dump(), "enabled_at": now_utc()}, session
    )


async def disable(org_id: str, actor: ActorRef) -> dict:
    fields = {"enabled": False, "disabled_by": actor.model_dump(), "disabled_at": now_utc()}
    try:
        return await _upsert(org_id, fields, None)
    except DuplicateKeyError:  # upsert pertama berpacu dengan penulis lain
        return await _upsert(org_id, fields, None)
