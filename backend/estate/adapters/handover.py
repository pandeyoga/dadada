"""Adapter BAST legacy (`unit_handovers`): hanya baca (impor malas)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HandoverRef:
    id: str
    org_id: str
    unit_id: str
    project_id: str | None
    deal_id: str | None
    customer_id: str | None
    buyer_name: str | None
    buyer_phone: str | None
    state: str
    handed_over_at: str | None
    issued_at: str | None
    cancelled_at: str | None


def from_doc(doc: Mapping[str, Any]) -> HandoverRef:
    """Petakan dokumen `unit_handovers`; field yang tidak ada menjadi `None`."""
    g = doc.get
    return HandoverRef(
        id=doc["id"],
        org_id=doc["org_id"],
        unit_id=doc["unit_id"],
        project_id=g("project_id") or None,
        deal_id=g("deal_id") or None,
        customer_id=g("customer_id") or None,
        buyer_name=g("buyer_name") or None,
        buyer_phone=g("buyer_phone") or None,
        state=doc.get("state") or "",
        handed_over_at=g("handed_over_at") or None,
        issued_at=g("issued_at") or None,
        cancelled_at=g("cancelled_at") or None,
    )


async def get_handover(org_id: str, hid: str, *, session: Any = None) -> HandoverRef | None:
    from db import db

    doc = await db.unit_handovers.find_one({"id": hid, "org_id": org_id}, {"_id": 0}, session=session)
    return from_doc(doc) if doc else None


async def for_units(
    org_id: str, unit_ids: list[str], state: str, *, session: Any = None
) -> list[HandoverRef]:
    if not unit_ids:
        return []
    from db import db

    cur = db.unit_handovers.find(
        {"org_id": org_id, "unit_id": {"$in": list(unit_ids)}, "state": state}, {"_id": 0}, session=session
    ).sort("issued_at", 1)
    return [from_doc(d) async for d in cur]
