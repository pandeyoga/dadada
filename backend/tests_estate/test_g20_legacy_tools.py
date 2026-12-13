"""G20: alat data legacy (backup/restore, purge, ekspor/impor penuh, hapus tunggal) vs estate (#8)."""

import io

import data_mgmt_backup
import data_mgmt_full_schema
import data_mgmt_purge
import data_mgmt_schema
import estate_refs
import pytest
import tenant_data
from db import db
from estate import public_api
from estate.identity.models import ESTATES
from helpers import auth, owner_user
from openpyxl import load_workbook
from platform_data import collections

ESTATE_PREFIXES = ("estate_", "pd_")


async def test_static_tool_lists_disjoint_from_estate(world):
    owned = public_api.owned_collections()
    purge_colls = {c for g in data_mgmt_purge.GROUPS.values() for c in g["collections"]}
    import_colls = {e["collection"] for e in data_mgmt_schema.ENTITIES}
    assert not (purge_colls | import_colls) & owned
    assert not {n for n in purge_colls | import_colls if n.startswith(ESTATE_PREFIXES)}


async def test_dump_and_full_list_exclude_estate(world):
    dump = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    listed = await data_mgmt_full_schema.list_collections(world.a.org_id)
    names = set(dump["data"]) | {c["collection"] for c in listed}
    assert "estates" not in names and not {n for n in names if n.startswith(ESTATE_PREFIXES)}


async def test_restore_ignores_estate_collections(world):  # Review Focus 4
    before = await collections.raw(ESTATES).find_one({"id": world.a.estate_id}, {"_id": 0})
    payload = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    payload["data"]["estates"] = [{**before, "name": "DITIMPA"}]
    payload["data"]["pd_outbox_events"] = [{"id": "x", "org_id": world.a.org_id}]
    for mode in ("merge", "replace"):
        rep = await data_mgmt_backup.restore(payload, world.a.org_id, "uji", mode, await owner_user(world.a))
        assert rep["collections"]["estates"] == {"ignored": True}
        assert rep["collections"]["pd_outbox_events"] == {"ignored": True}
    assert await collections.raw(ESTATES).find_one({"id": world.a.estate_id}, {"_id": 0}) == before


async def test_purge_rejected_whole_when_project_referenced(client, world):  # Review Focus 4
    org = world.a.org_id
    counts = {c: await db[c].count_documents({"org_id": org}) for c in ("projects", "units", "customers")}
    r = await client.post(
        "/api/data-mgmt/purge",
        headers=auth(world.a.owner_token),
        json={"groups": ["transaksi", "proyek"], "confirm": "HAPUS", "snapshot": False},
    )
    assert r.status_code == 409 and world.a.project_id in r.json()["detail"]
    assert counts == {c: await db[c].count_documents({"org_id": org}) for c in counts}
    prev = (await client.get("/api/data-mgmt/purge/preview", headers=auth(world.a.owner_token))).json()
    assert prev["blocked"] is True and world.a.project_id in prev["estate_refs"]["project"]


async def test_start_empty_purge_survives_ref_check_failure(monkeypatch):  # Review Focus 4
    async def boom(*a):
        raise RuntimeError("rusak")

    monkeypatch.setattr(public_api, "referenced_ids", boom)
    await data_mgmt_purge.purge("org-kosong", list(data_mgmt_purge.GROUPS), "system:start_empty")
    with pytest.raises(estate_refs.EstateReferenced):
        await data_mgmt_purge.purge("org-kosong", ["proyek"], "user:uji")


async def test_delete_project_referenced_409_even_with_force(client, world):
    r = await client.delete(
        f"/api/projects/{world.a.project_id}",
        params={"force": "true", "reason": "uji hapus paksa proyek"},
        headers=auth(world.a.owner_token),
    )
    assert r.status_code == 409 and await db.projects.count_documents({"id": world.a.project_id}) == 1


async def test_single_deletes_blocked_for_unit_customer_handover(client, world, refs):
    ids = refs.ids
    for path in (
        f"/api/projects/{ids.project}/units/{ids.unit}",
        f"/api/customers/{ids.customer}",
        f"/api/deals/{ids.deal}",
    ):
        r = await client.delete(
            path,
            params={"force": "true", "reason": "uji hapus paksa rujukan"},
            headers=auth(world.a.owner_token),
        )
        assert r.status_code == 409, path
    assert await db.unit_handovers.count_documents({"id": ids.handover}) == 1


async def test_restore_replace_refuses_to_drop_referenced(world):
    payload = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    payload["data"]["projects"] = [p for p in payload["data"]["projects"] if p["id"] != world.a.project_id]
    with pytest.raises(estate_refs.EstateReferenced):
        await data_mgmt_backup.restore(payload, world.a.org_id, "uji", "replace", await owner_user(world.a))
    assert await db.projects.count_documents({"id": world.a.project_id}) == 1


async def test_full_import_replace_refuses_to_drop_referenced(client, world):  # pola test_data_tenant.py:211
    h = auth(world.a.owner_token)
    r = await client.get("/api/data-mgmt/full/export.xlsx?collections=projects", headers=h)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["projects"]
    col = {c.value: i + 1 for i, c in enumerate(ws[1])}["id"]
    row = next(i for i in range(2, ws.max_row + 1) if ws.cell(row=i, column=col).value == world.a.project_id)
    ws.delete_rows(row)
    buf = io.BytesIO()
    wb.save(buf)
    r = await client.post(
        "/api/data-mgmt/full/sessions", headers=h, files={"file": ("t.xlsx", buf.getvalue())}
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/api/data-mgmt/full/sessions/{r.json()['id']}/commit",
        headers=h,
        json={"mode": "replace", "sheets": ["projects"], "skip_errors": True, "confirm": "IMPOR"},
    )
    assert r.status_code == 409 and world.a.project_id in r.json()["detail"]
    assert await db.projects.count_documents({"id": world.a.project_id}) == 1


def test_fallback_covers_unprefixed_owned():
    unprefixed = {n for n in public_api.owned_collections() if not n.startswith(ESTATE_PREFIXES)}
    assert unprefixed <= tenant_data._ESTATE_FALLBACK


async def test_ref_check_failure_blocks_delete(client, world, monkeypatch):
    async def none(*a):
        return None

    monkeypatch.setattr(public_api, "referenced_ids", none)
    r = await client.delete(f"/api/customers/{world.a.any_customer_id}", headers=auth(world.a.owner_token))
    assert r.status_code == 409 and "pemeriksaan rujukan gagal" in r.json()["detail"]
