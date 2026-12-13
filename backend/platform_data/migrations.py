"""Catatan migrasi (`pd_migration_runs`) dan probe transaksi T0."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Literal

from platform_data import collections, specs
from platform_data.bizdate import now_utc

log = logging.getLogger("platform_data.migrations")
PROBE_NAME = "t0_tx_probe"


async def record_run(
    org_id: str, name: str, outcome: Literal["ok", "failed"], detail: str | None = None
) -> None:
    doc = {
        "id": uuid.uuid4().hex,
        "org_id": org_id,
        "name": name,
        "outcome": outcome,
        "ran_at": now_utc(),
    }
    if detail is not None:
        doc["detail"] = detail[:2000]
    await collections.raw(specs.MIGRATION_RUNS).insert_one(doc)


async def tx_probe() -> bool:
    """Sisipkan dokumen di dalam transaksi lalu batalkan. True bila transaksi jalan dan tak ada sisa."""
    try:
        coll = collections.raw(specs.MIGRATION_RUNS)
        org = os.environ.get("DEFAULT_ORG_ID") or "org-sipro"
        async with await collections.client().start_session() as s:
            s.start_transaction()
            await coll.insert_one(
                {
                    "id": uuid.uuid4().hex,
                    "org_id": org,
                    "name": PROBE_NAME,
                    "outcome": "ok",
                    "ran_at": now_utc(),
                },
                session=s,
            )
            inside = await coll.count_documents({"name": PROBE_NAME}, session=s)
            await s.abort_transaction()
        return inside >= 1 and await coll.count_documents({"name": PROBE_NAME}) == 0
    except Exception:  # noqa: BLE001 - probe tidak boleh melempar
        log.exception("probe transaksi gagal")
        return False
