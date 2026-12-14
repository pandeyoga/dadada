"""Perubahan legacy #2 di mongod standalone: BAST jalan, hook diam (tanpa event, tanpa log exception)."""

from __future__ import annotations

import logging

import handover_engine
from conftest import ORG_ID
from core_utils import new_id
from db import db


async def _unit() -> str:
    """Unit -> deal -> lead + customer; kode unik per panggilan (suite berbagi satu DB)."""
    tag = new_id()[:8]
    project_id, unit_id, lead_id, deal_id = new_id(), new_id(), new_id(), new_id()
    await db.projects.insert_one({"id": project_id, "org_id": ORG_ID, "name": "Proyek Hook", "code": tag})
    await db.leads.insert_one(
        {"id": lead_id, "org_id": ORG_ID, "name": "Pembeli Hook", "phone": f"+62816{tag}"}
    )
    await db.deals.insert_one(
        {"id": deal_id, "org_id": ORG_ID, "lead_id": lead_id, "unit_id": unit_id, "project_id": project_id}
    )
    await db.units.insert_one(
        {"id": unit_id, "org_id": ORG_ID, "code": f"H-{tag}", "type": "36", "project_id": project_id,
         "status": "sold", "deal_id": deal_id}
    )
    await db.customers.insert_one(
        {"id": new_id(), "org_id": ORG_ID, "name": "Pembeli Hook", "phone": f"+62816{tag}",
         "lead_id": lead_id, "deal_id": deal_id}
    )
    return unit_id


async def test_bast_issue_without_replica_set_succeeds_no_event(app, caplog):
    from platform_data import outbox

    unit_id = await _unit()
    with caplog.at_level(logging.INFO):
        h = await handover_engine.issue(
            ORG_ID, unit_id, "uji", override=True, override_reason="uji standalone hook F2"
        )
        c = await handover_engine.cancel(ORG_ID, h["id"], "uji", "batal standalone hook F2")
    assert h["state"] == "issued" and c["state"] == "cancelled"
    assert await outbox._events().count_documents({"aggregate.id": h["id"]}) == 0
    assert not [r for r in caplog.records if r.exc_info], "hook tidak boleh mencatat exception"
    assert await db.unit_handovers.count_documents({"id": h["id"]}) == 1
