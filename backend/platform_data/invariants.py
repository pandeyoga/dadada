"""Pemeriksa invarian data: temuan di-upsert ke `pd_dq_findings`, yang hilang menjadi `resolved`."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from typing import Any, Literal

from pymongo.errors import DuplicateKeyError

from platform_data import collections, specs
from platform_data.bizdate import now_utc

log = logging.getLogger("platform_data.invariants")


@dataclass(frozen=True)
class Finding:
    check: str
    severity: Literal["critical", "warning"]
    entity_type: str
    entity_id: str
    detail: str


Check = Callable[[str], Awaitable[list[Finding]]]
_CHECKS: dict[str, Check] = {}


def register_check(code: str) -> Callable[[Check], Check]:
    def deco(fn: Check) -> Check:
        if code in _CHECKS:
            raise ValueError(f"pemeriksa sudah terdaftar: {code}")
        _CHECKS[code] = fn
        return fn

    return deco


def unregister_check(code: str) -> None:
    _CHECKS.pop(code, None)


async def _upsert(org_id: str, f: Finding, now: Any) -> bool:
    """True bila temuan baru disisipkan."""
    key = {"org_id": org_id, "check": f.check, "entity_key": f"{f.entity_type}:{f.entity_id}"}
    update = {
        "$set": {
            "status": "open",
            "severity": f.severity,
            "detail": f.detail[:2000],
            "last_seen_at": now,
            "resolved_at": None,
        },
        "$setOnInsert": {
            "id": uuid.uuid4().hex,
            "first_seen_at": now,
            "entity_type": f.entity_type,
            "entity_id": f.entity_id,
        },
    }
    coll = collections.raw(specs.DQ_FINDINGS)
    try:
        res = await coll.update_one(key, update, upsert=True)
    except DuplicateKeyError:  # balapan upsert: dokumen kini ada
        res = await coll.update_one(key, update, upsert=True)
    return res.upserted_id is not None


async def run(org_id: str, codes: Collection[str] | None = None) -> dict:
    selected = sorted(_CHECKS) if codes is None else [c for c in codes if c in _CHECKS]
    coll = collections.raw(specs.DQ_FINDINGS)
    new = resolved = 0
    for code in selected:
        failed = False
        try:
            findings = await _CHECKS[code](org_id)
        except Exception as exc:  # noqa: BLE001 - satu pemeriksa rusak tidak menghentikan yang lain
            log.exception("pemeriksa %s gagal", code)
            failed = True
            findings = [Finding(code, "warning", "check", code, f"pemeriksa gagal: {exc}")]
        now = now_utc()
        seen = set()
        for f in findings:
            f = Finding(code, f.severity, f.entity_type, f.entity_id, f.detail)
            seen.add(f"{f.entity_type}:{f.entity_id}")
            if await _upsert(org_id, f, now):
                new += 1
        if not failed:
            res = await coll.update_many(
                {"org_id": org_id, "check": code, "status": "open", "entity_key": {"$nin": sorted(seen)}},
                {"$set": {"status": "resolved", "resolved_at": now}},
            )
            resolved += res.modified_count
    open_n = await coll.count_documents({"org_id": org_id, "check": {"$in": selected}, "status": "open"})
    return {"checked": selected, "open": open_n, "new": new, "resolved": resolved}


@register_check("PD-01")
async def _pd01_dead_events(org_id: str) -> list[Finding]:
    out: list[Finding] = []
    cur = collections.raw(specs.OUTBOX_EVENTS).find({"org_id": org_id, "status": "dead"})
    async for ev in cur:
        out.append(
            Finding(
                "PD-01", "warning", "outbox_event", ev["id"], f"event outbox mati: topik {ev.get('topic')}"
            )
        )
    return out
