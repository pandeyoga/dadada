"""Idempotency-Key: replay, lease in-progress, pemakaian ulang kunci dengan body beda, dan
penyelesaian di dalam transaksi bisnis (efek dan catatan `completed` atomik)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from platform_data import collections, errors, failpoints, specs, tx
from platform_data.bizdate import now_utc

log = logging.getLogger("platform_data.idempotency")
KEY_RE = re.compile(r"[A-Za-z0-9_\-]{8,128}")
LEASE_SECONDS = 60


def body_hash(body: bytes) -> str:
    """sha256 hex dari JSON kanonik; bukan JSON -> sha256 byte mentah."""
    try:
        canon = json.dumps(
            json.loads(body), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    except (ValueError, UnicodeDecodeError, RecursionError):
        canon = body
    return hashlib.sha256(canon).hexdigest()


@dataclass(frozen=True)
class Begun:
    record_id: str | None
    replay: tuple[int, dict] | None
    scope: dict[str, str]


def _coll() -> Any:
    return collections.raw(specs.IDEMPOTENCY_KEYS)


async def begin(*, org_id: str, actor_key: str, route: str, key: str | None, body_hash: str) -> Begun:
    if not key or not KEY_RE.fullmatch(key):
        raise errors.IdempotencyKeyRequired()
    now = now_utc()
    lease = now + timedelta(seconds=LEASE_SECONDS)
    record_id = uuid.uuid4().hex
    scope = {"org_id": org_id, "actor_key": actor_key, "route": route, "key": key}
    try:
        await _coll().insert_one(
            {
                "id": record_id,
                **scope,
                "body_hash": body_hash,
                "status": "in_progress",
                "lease_until": lease,
                "response_status": None,
                "response_body": None,
                "created_at": now,
                "completed_at": None,
            }
        )
        return Begun(record_id, None, scope)
    except DuplicateKeyError:
        pass
    existing = await _coll().find_one(scope)
    if existing is None:  # dihapus (TTL/abandon) di antara dua langkah: minta klien mencoba lagi
        raise errors.RequestInProgress()
    if existing["body_hash"] != body_hash:
        raise errors.IdempotencyKeyReused()
    if existing["status"] == "completed":
        return Begun(None, (existing["response_status"], existing["response_body"]), scope)
    if existing["lease_until"] > now:
        raise errors.RequestInProgress()
    taken = await _coll().find_one_and_update(
        {"id": existing["id"], "status": "in_progress", "lease_until": {"$lt": now}},
        {"$set": {"id": uuid.uuid4().hex, "lease_until": lease}},  # id berputar = fencing token
        return_document=ReturnDocument.AFTER,
    )
    if taken is None:
        raise errors.RequestInProgress()
    return Begun(taken["id"], None, scope)


async def complete(session: Any, begun: Begun, status_code: int, body: dict) -> None:
    """Tandai selesai di sesi transaksi bisnis (CAS in_progress -> completed)."""
    if not isinstance(body, dict):
        raise TypeError(f"idempotency.complete: body harus dict, bukan {type(body).__name__}")
    if begun.record_id is None:
        raise RuntimeError("idempotency.complete: tanpa record_id (replay)")
    res = await _coll().update_one(
        {**begun.scope, "id": begun.record_id, "status": "in_progress"},
        {
            "$set": {
                "status": "completed",
                "response_status": status_code,
                "response_body": body,
                "completed_at": now_utc(),
            }
        },
        session=session,
    )
    if res.matched_count == 0:
        raise errors.RequestInProgress()


async def abandon(begun: Begun) -> None:
    """Hapus catatan in_progress (tidak pernah menyentuh completed, tidak pernah melempar)."""
    try:
        if begun.record_id is None:
            return
        await _coll().delete_one({**begun.scope, "id": begun.record_id, "status": "in_progress"})
    except Exception:  # noqa: BLE001 - lease akan kedaluwarsa sendiri
        log.warning("abandon idempotency gagal", exc_info=True)


async def execute(
    *,
    org_id: str,
    actor_key: str,
    route: str,
    key: str | None,
    body_hash: str,
    fn: Callable[[Any], Awaitable[tuple[int, dict]]],
) -> tuple[int, dict, bool]:
    begun = await begin(org_id=org_id, actor_key=actor_key, route=route, key=key, body_hash=body_hash)
    if begun.replay is not None:
        return begun.replay[0], begun.replay[1], True
    if begun.record_id is None:
        raise RuntimeError("idempotency.execute: begin tanpa record_id dan tanpa replay")

    async def cb(session: Any) -> tuple[int, dict]:
        status_code, body = await fn(session)
        await complete(session, begun, status_code, body)
        failpoints.hit("idempotency.after_complete")
        return status_code, body

    try:
        status_code, body = await tx.run_in_transaction(cb)
    except BaseException:
        await abandon(begun)
        raise
    return status_code, body, False
