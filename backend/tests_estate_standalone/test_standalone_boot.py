"""Instance lama tanpa replica set: legacy tetap hidup, rute estate menjawab 503 bersih (Review Focus 1)."""

from __future__ import annotations

from conftest import ORG_ID
from core_utils import new_id
from db import db


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def make_unit_with_deal_and_customer() -> str:
    """Dokumen minimal untuk handover_engine._unit/_deal_of/_buyer (unit -> deal -> lead/customer)."""
    project_id, unit_id, lead_id, deal_id = new_id(), new_id(), new_id(), new_id()
    await db.projects.insert_one({"id": project_id, "org_id": ORG_ID, "name": "Proyek SA", "code": "SA1"})
    await db.leads.insert_one(
        {"id": lead_id, "org_id": ORG_ID, "name": "Pembeli SA", "phone": "+628150000001"}
    )
    await db.deals.insert_one(
        {"id": deal_id, "org_id": ORG_ID, "lead_id": lead_id, "unit_id": unit_id, "project_id": project_id}
    )
    await db.units.insert_one(
        {
            "id": unit_id,
            "org_id": ORG_ID,
            "code": "SA-01",
            "type": "36",
            "project_id": project_id,
            "status": "sold",
            "deal_id": deal_id,
        }
    )
    await db.customers.insert_one(
        {
            "id": new_id(),
            "org_id": ORG_ID,
            "name": "Pembeli SA",
            "phone": "+628150000001",
            "lead_id": lead_id,
            "deal_id": deal_id,
        }
    )
    return unit_id


async def test_standalone_boot_and_bast(client, app):
    import handover_engine

    assert (await client.get("/api/health")).status_code == 200
    unit_id = await make_unit_with_deal_and_customer()
    h = await handover_engine.issue(
        ORG_ID, unit_id, "uji", override=True, override_reason="uji standalone tanpa replica set"
    )
    assert h["state"] == "issued"
    c = await handover_engine.cancel(ORG_ID, h["id"], "uji", "uji batal standalone")
    assert c["state"] == "cancelled"


async def test_ready_503_replica_set_required(client):
    r = await client.get("/api/estate/ready")
    assert r.status_code == 503 and {"code": "replica_set_required"} in r.json()["problems"]


async def test_estate_routes_503(client, owner_token):
    r = await client.get("/api/manager/v1/estates/apa-saja", headers=auth(owner_token))
    assert r.status_code == 503 and r.json()["code"] == "estate_disabled"
    r = await client.post(
        "/api/manager/v1/instance/estate-enable",
        headers={**auth(owner_token), "Idempotency-Key": "standalone-k1"},
    )
    assert r.status_code == 503 and r.json()["code"] == "replica_set_required"
    r = await client.post("/api/manager/v1/instance/estate-disable", headers=auth(owner_token))
    assert r.status_code == 200


async def test_schema_installed_and_jobs_noop(app):
    from estate import jobs
    from platform_data import indexes

    assert await indexes.verify() == []  # validator+indeks terpasang walau tanpa RS (R5)
    await jobs.outbox_dispatch_job()
    await jobs.outbox_alerts_job()


async def test_legacy_data_tools_work(client, owner_token):
    assert (await client.get("/api/data-mgmt/purge/preview", headers=auth(owner_token))).status_code == 200
    assert (await client.get("/api/data-mgmt/backup.json", headers=auth(owner_token))).status_code == 200
    # Hapus legacy tanpa data estate: cek rujukan estate tidak menghalangi (Task 14 carry).
    cid = new_id()
    await db.customers.insert_one({"id": cid, "org_id": ORG_ID, "name": "Hapus SA", "phone": "+628150000002"})
    r = await client.delete(f"/api/customers/{cid}", headers=auth(owner_token))
    assert r.status_code == 200, r.text
    assert await db.customers.find_one({"id": cid, "org_id": ORG_ID}) is None
