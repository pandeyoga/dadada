"""Outbox transaksional: publish di dalam transaksi bisnis, dispatcher dengan lease, backoff,
dead-letter, dan konsumsi sekali-efek per handler (`pd_event_consumptions`)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import datetime, timedelta
from typing import Any

from motor.motor_asyncio import AsyncIOMotorClientSession
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from platform_data import collections, errors, specs, tx
from platform_data.bizdate import now_utc

log = logging.getLogger("platform_data.outbox")

MAX_ATTEMPTS = 10
LEASE_SECONDS = 30
BASE_BACKOFF = 5
MAX_BACKOFF = 3600
MAX_ERROR_CHARS = 2000

Handler = Callable[[dict, AsyncIOMotorClientSession], Awaitable[None]]

_HANDLERS: dict[str, dict[str, Handler]] = {}
_WAKER: Callable[[], None] | None = None


def handler(topic: str, name: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        by_name = _HANDLERS.setdefault(topic, {})
        if name in by_name:
            raise ValueError(f"handler outbox ganda: {topic}/{name}")
        by_name[name] = fn
        return fn

    return deco


def unregister_handler(topic: str, name: str) -> None:
    by_name = _HANDLERS.get(topic)
    if by_name is None:
        return
    by_name.pop(name, None)
    if not by_name:
        _HANDLERS.pop(topic, None)


def set_waker(fn: Callable[[], None] | None) -> None:
    global _WAKER
    _WAKER = fn


def wake() -> None:
    if _WAKER is None:
        return
    try:
        _WAKER()
    except Exception:  # noqa: BLE001 - membangunkan dispatcher tak boleh menggagalkan pemanggil
        log.exception("waker outbox gagal")


def backoff_seconds(attempts: int) -> int:
    return min(BASE_BACKOFF * 2 ** max(attempts - 1, 0), MAX_BACKOFF)


def _events() -> Any:
    return collections.raw(specs.OUTBOX_EVENTS)


def _consumptions() -> Any:
    return collections.raw(specs.EVENT_CONSUMPTIONS)


def stored_dedup_key(org_id: str, dedup_key: str) -> str:
    """Kunci yang disimpan `publish`. `uq_outbox_dedup` unik global, jadi kunci diawali org_id."""
    return f"{org_id}:{dedup_key}"


def _event_doc(
    org_id: str,
    topic: str,
    aggregate: Mapping[str, str],
    payload: Mapping[str, Any],
    key: str,
    available_at: datetime,
    now: datetime,
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4().hex,
        "org_id": org_id,
        "topic": topic,
        "aggregate": dict(aggregate),
        "payload": dict(payload),
        "dedup_key": key,
        "status": "pending",
        "attempts": 0,
        "available_at": available_at,
        "created_at": now,
        "updated_at": now,
    }


async def publish(
    session: Any,
    *,
    org_id: str,
    topic: str,
    aggregate: Mapping[str, str],
    payload: Mapping[str, Any],
    dedup_key: str,
    available_at: datetime | None = None,
) -> bool:
    """Tulis event dalam transaksi pemanggil. True bila event baru, False bila kunci sudah ada di org itu.

    `dedup_key` cukup unik di dalam org; yang disimpan `stored_dedup_key(org_id, dedup_key)`."""
    if session is None or not session.in_transaction:
        raise errors.TxRequired()
    now = now_utc()
    key = stored_dedup_key(org_id, dedup_key)
    result = await _events().update_one(
        {"dedup_key": key},
        {"$setOnInsert": _event_doc(org_id, topic, aggregate, payload, key, available_at or now, now)},
        upsert=True,
        session=session,
    )
    tx.on_commit(session, wake)
    return result.upserted_id is not None


async def publish_standalone(
    *,
    org_id: str,
    topic: str,
    aggregate: Mapping[str, str],
    payload: Mapping[str, Any],
    dedup_key: str,
) -> bool:
    """Seperti `publish` tetapi tanpa transaksi (satu upsert atomik); untuk pemanggil legacy."""
    now = now_utc()
    key = stored_dedup_key(org_id, dedup_key)
    result = await _events().update_one(
        {"dedup_key": key},
        {"$setOnInsert": _event_doc(org_id, topic, aggregate, payload, key, now, now)},
        upsert=True,
    )
    wake()
    return result.upserted_id is not None


async def _claim_one(org_ids: Collection[str] | None) -> dict | None:
    now = now_utc()
    flt: dict[str, Any] = {
        "status": "pending",
        "available_at": {"$lte": now},
        "$or": [{"lease_until": None}, {"lease_until": {"$lt": now}}],
    }
    if org_ids is not None:
        flt["org_id"] = {"$in": list(org_ids)}
    return await _events().find_one_and_update(
        flt,
        {
            "$set": {"lease_until": now + timedelta(seconds=LEASE_SECONDS), "updated_at": now},
            "$inc": {"attempts": 1},
        },
        sort=[("available_at", 1)],
        return_document=ReturnDocument.AFTER,
    )


async def _settle(ev: dict, fields: dict[str, Any]) -> bool:
    """Tulis hasil akhir hanya bila lease klaim kita masih utuh (fencing)."""
    res = await _events().update_one(
        {"id": ev["id"], "status": "pending", "lease_until": ev["lease_until"]},
        {"$set": {**fields, "updated_at": now_utc()}},
    )
    if res.matched_count == 0:
        log.info("hasil outbox %s diabaikan: lease sudah berpindah", ev["id"])
        return False
    return True


async def _consume(event: dict, name: str, h: Handler) -> None:
    key = {"org_id": event["org_id"], "event_id": event["id"], "handler": name}

    async def fn(s: Any) -> None:
        if await _consumptions().find_one(key, session=s) is not None:
            return
        await h(dict(event), s)
        await _consumptions().insert_one({"id": uuid.uuid4().hex, **key, "consumed_at": now_utc()}, session=s)

    try:
        await tx.run_in_transaction(fn)
    except DuplicateKeyError:
        # Hanya duplikat pada konsumsi yang sukses; duplikat dari handler sendiri adalah kegagalan.
        if await _consumptions().find_one(key) is None:
            raise
        log.debug("konsumsi %s/%s sudah ada (dispatcher lain)", event["id"], name)


async def _process(ev: dict) -> None:
    event = {k: v for k, v in ev.items() if k != "_id"}
    error: str | None = None
    for name, h in list(_HANDLERS.get(event["topic"], {}).items()):
        try:
            await _consume(event, name, h)
        except Exception as e:  # noqa: BLE001 - kegagalan handler dicatat pada event
            log.warning("handler outbox %s/%s gagal: %s", event["topic"], name, e)
            error = f"{name}: {e}"[:MAX_ERROR_CHARS]
    now = now_utc()
    if error is None:
        await _settle(ev, {"status": "done", "done_at": now, "lease_until": None, "last_error": None})
    elif ev["attempts"] >= MAX_ATTEMPTS:
        await _settle(ev, {"status": "dead", "lease_until": None, "last_error": error})
    else:
        await _settle(
            ev,
            {
                "available_at": now + timedelta(seconds=backoff_seconds(ev["attempts"])),
                "lease_until": None,
                "last_error": error,
            },
        )


async def dispatch_once(*, org_ids: Collection[str] | None = None, limit: int = 50) -> int:
    n = 0
    while n < limit:
        ev = await _claim_one(org_ids)
        if ev is None:
            break
        n += 1
        try:
            await _process(ev)
        except Exception:  # noqa: BLE001 - satu event buruk tak menghentikan batch; lease akan kedaluwarsa
            log.exception("pemrosesan event outbox %s gagal", ev.get("id"))
    return n


async def retry_dead(org_id: str, event_id: str) -> bool:
    now = now_utc()
    res = await _events().update_one(
        {"id": event_id, "org_id": org_id, "status": "dead"},
        {
            "$set": {
                "status": "pending",
                "attempts": 0,
                "available_at": now,
                "lease_until": None,
                "updated_at": now,
            }
        },
    )
    if res.matched_count == 1:
        wake()
    return res.matched_count == 1


async def stats(org_id: str | None = None) -> dict:
    base: dict[str, Any] = {} if org_id is None else {"org_id": org_id}
    coll = _events()
    pending = await coll.count_documents({**base, "status": "pending"})
    dead = await coll.count_documents({**base, "status": "dead"})
    oldest = await coll.find_one({**base, "status": "pending"}, sort=[("available_at", 1)])
    age = None if oldest is None else (now_utc() - oldest["available_at"]).total_seconds()
    return {"pending": pending, "dead": dead, "oldest_pending_age_seconds": age}
