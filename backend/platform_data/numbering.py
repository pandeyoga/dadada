"""Nomor dokumen tanpa celah: penghitung per (org, scope, jenis, tahun), naik di dalam transaksi pemanggil."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Any

from pymongo import ReturnDocument

from platform_data import collections, errors, specs
from platform_data.bizdate import now_utc

DOC_PREFIX = {
    "bill_ipl": "TGH-IPL",
    "receipt_ipl": "KWT-IPL",
    "credit_note_ipl": "NK-IPL",
    "expense": "KAS",
    "refund": "RF",
}
SCOPE_RE = re.compile(r"^[A-Z0-9-]{2,16}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


async def next_number(session: Any, *, org_id: str, scope: str, doc_type: str, business_date: str) -> str:
    if doc_type not in DOC_PREFIX:
        raise ValueError(f"jenis dokumen tidak dikenal: {doc_type!r}")
    if not isinstance(scope, str) or not SCOPE_RE.fullmatch(scope):
        raise ValueError(f"scope tidak valid: {scope!r}")
    if not isinstance(business_date, str) or not _DATE_RE.fullmatch(business_date):
        raise ValueError(f"tanggal bisnis harus YYYY-MM-DD: {business_date!r}")
    year = date.fromisoformat(business_date).year
    if session is None or not session.in_transaction:
        raise errors.TxRequired()
    now = now_utc()
    doc = await collections.raw(specs.DOC_COUNTERS).find_one_and_update(
        {"org_id": org_id, "scope": scope, "doc_type": doc_type, "year": year},
        {"$inc": {"value": 1}, "$set": {"updated_at": now}, "$setOnInsert": {"id": uuid.uuid4().hex}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    return f"{DOC_PREFIX[doc_type]}/{scope}/{year}/{int(doc['value']):06d}"
