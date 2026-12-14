"""Transisi status CAS: satu-satunya penulis field status koleksi estate (G4)."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from typing import Any

from platform_data import collections, errors, schema, specs
from platform_data.bizdate import now_utc
from platform_data.repo import TenantRepo
from platform_data.schema import HistoryEntry

HISTORY_MAX = 20


async def transition(
    repo: TenantRepo,
    id: str,  # noqa: A002
    *,
    field: str,
    from_states: Collection[str],
    to_state: str,
    expected_version: int,
    reason: str | None = None,
    set_fields: Mapping[str, Any] | None = None,
    session: Any,
) -> dict:
    spec = repo.spec
    if spec.status_field is None or field != spec.status_field:
        raise ValueError(f"`{field}` bukan status_field koleksi {spec.name}")
    sources = list(dict.fromkeys(from_states))
    if not sources:
        raise ValueError("from_states kosong")
    for f in sources:
        if to_state not in spec.transitions.get(f, frozenset()):
            raise errors.IllegalTransition(f"Perubahan status {f} -> {to_state} tidak diizinkan.")
    values = schema.validate_fields(spec, set_fields) if set_fields else {}
    if session is None or not session.in_transaction:
        raise errors.TxRequired("transisi wajib di dalam transaksi")

    cur = await repo.get(id, session=session)
    if cur is None:
        raise errors.NotFound(context={"collection": spec.name})
    if cur.get(field) not in sources or cur.get("version") != expected_version:
        raise errors.StateConflict(context={"collection": spec.name})

    now = now_utc()
    entry = HistoryEntry(
        from_state=cur[field], to_state=to_state, at=now, actor=repo.ctx.actor, reason=reason
    )
    flt = {
        "$and": [
            repo.scope_filter(),
            {"id": id, field: {"$in": sources}, "version": expected_version},
        ]
    }
    res = await collections.raw(spec).update_one(
        flt,
        {
            "$set": {field: to_state, **values, "updated_at": now},
            "$inc": {"version": 1},
            "$push": {"history": {"$each": [entry.model_dump()], "$slice": -HISTORY_MAX}},
        },
        session=session,
    )
    if res.matched_count == 0:
        raise errors.StateConflict(context={"collection": spec.name})

    await collections.raw(specs.STATE_TRANSITIONS).insert_one(
        {
            "id": str(uuid.uuid4()),
            "org_id": repo.ctx.org_id,
            "collection": spec.name,
            "entity_id": id,
            "field": field,
            "from_state": cur[field],
            "to_state": to_state,
            "version": expected_version + 1,
            "actor": repo.ctx.actor.model_dump(),
            "reason": reason,
            "at": now,
        },
        session=session,
    )
    new = await repo.get(id, session=session)
    if new is None:  # pragma: no cover - dokumen hilang di tengah transaksi
        raise errors.StateConflict(context={"collection": spec.name})
    return new
