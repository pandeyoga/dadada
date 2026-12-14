"""Kesiapan estate: replica set + validator/indeks terpasang; gerbang tulis/baca (R7)."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from platform_data import collections, crypto, errors, flags, indexes, registry, specs, tx
from platform_data.bizdate import now_utc
from platform_data.indexes import Problem

logger = logging.getLogger("platform_data.readiness")
CACHE_SECONDS = 5.0
OUTBOX_LAG_WARN_SECONDS = 60


@dataclass
class Readiness:
    ready: bool
    tx_available: bool
    problems: list[Problem] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)


_CACHE: tuple[float, Readiness] | None = None


def invalidate() -> None:
    global _CACHE
    _CACHE = None


async def _warnings() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    outbox = collections.raw(specs.OUTBOX_EVENTS)
    oldest = await outbox.find_one({"status": "pending"}, sort=[("available_at", 1)])
    if oldest is not None:
        lag = (now_utc() - oldest["available_at"]).total_seconds()
        if lag > OUTBOX_LAG_WARN_SECONDS:
            out.append({"code": "outbox_lag_seconds", "value": int(lag)})
    dead = await outbox.count_documents({"status": "dead"})
    if dead:
        out.append({"code": "outbox_dead", "value": dead})
    dq_open = await collections.raw(specs.DQ_FINDINGS).count_documents({"status": "open"})
    if dq_open:
        out.append({"code": "dq_open", "value": dq_open})
    missing = int(len(os.environ.get("APP_TOKEN_SECRET", "")) < 32) + int(not crypto.key_configured())
    if missing:
        out.append({"code": "config_missing", "value": missing})
    return out


async def _compute() -> Readiness:
    problems: list[Problem] = []
    try:
        tx_ok = await tx.detect()
    except Exception as e:  # noqa: BLE001
        tx_ok = False
        problems.append(Problem("check_failed", "-", str(e)))
    if not tx_ok:
        problems.append(Problem("replica_set_required", "-", "database bukan replica set"))
    warnings: list[dict[str, Any]] = []
    try:
        problems += await indexes.verify(registry.load_all())
        warnings = await _warnings()
    except Exception as e:  # noqa: BLE001 - check tidak pernah melempar
        logger.warning("pemeriksaan kesiapan gagal: %s", e)
        problems.append(Problem("check_failed", "-", str(e)))
    return Readiness(ready=tx_ok and not problems, tx_available=tx_ok, problems=problems, warnings=warnings)


async def check(*, force: bool = False) -> Readiness:
    global _CACHE
    now = time.monotonic()
    if not force and _CACHE is not None and now - _CACHE[0] < CACHE_SECONDS:
        return _CACHE[1]
    result = await _compute()
    _CACHE = (time.monotonic(), result)
    for p in result.problems:
        logger.warning("estate tidak siap: %s %s %s", p.code, p.collection, p.detail)
    return result


async def write_gate(org_id: str, *, require_enabled: bool = True) -> None:
    r = await check()
    if not r.tx_available:
        raise errors.ReplicaSetRequired()
    if not r.ready:
        raise errors.EstateNotReady()
    if require_enabled and not await flags.is_enabled(org_id):
        raise errors.EstateDisabled()


async def read_gate(org_id: str) -> None:
    if not await flags.is_enabled(org_id):
        raise errors.EstateDisabled()
