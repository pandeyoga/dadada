"""Adapter pelanggan/deal legacy: menentukan pihak pembeli sebuah BAST. Hanya baca (impor malas)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")


@dataclass(frozen=True)
class Party:
    name: str | None
    phone_e164: str | None
    customer_id: str | None


def _phone(raw: str | None) -> str | None:
    """Normalkan nomor; yang tidak membentuk E.164 utuh (mis. "abc" -> "+62") menjadi `None`."""
    if not raw:
        return None
    from core_utils import normalize_phone_e164

    norm = normalize_phone_e164(str(raw))
    return norm if norm and _E164.fullmatch(norm) else None


async def _find_customer(
    org_id: str, customer_id: str | None, deal_id: str | None, session: Any
) -> dict | None:
    from db import db

    proj = {"_id": 0, "id": 1, "name": 1, "phone": 1}
    if customer_id:
        doc = await db.customers.find_one({"id": customer_id, "org_id": org_id}, proj, session=session)
        if doc:
            return doc
    if deal_id:
        conds: list[dict[str, Any]] = [{"deal_id": deal_id}]
        deal = await db.deals.find_one(
            {"id": deal_id, "org_id": org_id}, {"_id": 0, "lead_id": 1}, session=session
        )
        if deal and deal.get("lead_id"):
            conds.append({"lead_id": deal["lead_id"]})
        return await db.customers.find_one({"org_id": org_id, "$or": conds}, proj, session=session)
    return None


async def buyer_party(
    org_id: str,
    *,
    customer_id: str | None,
    deal_id: str | None,
    fallback_name: str | None,
    fallback_phone: str | None,
    session: Any = None,
) -> Party:
    """Pelanggan (lewat id, lalu deal) diutamakan; tanpa itu pakai nama/nomor yang tertera di BAST.

    Per field: nama/nomor pelanggan yang kosong atau tidak sah jatuh ke nama/nomor BAST."""
    cust = await _find_customer(org_id, customer_id, deal_id, session)
    if cust:
        phone = _phone(cust.get("phone")) or _phone(fallback_phone)
        return Party(cust.get("name") or fallback_name or None, phone, cust["id"])
    return Party(fallback_name or None, _phone(fallback_phone), None)
