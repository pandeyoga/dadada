"""G20: alat data legacy (backup/restore, purge, ekspor/impor penuh, hapus tunggal) vs estate (#8)."""

import io
import secrets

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
    vendor = f"vendor-{secrets.token_hex(6)}"  # tidak dirujuk, grup `mitra` lebih dulu dari `proyek`
    await db.vendors.insert_one({"id": vendor, "org_id": org, "name": "Vendor Uji Purge Utuh"})
    try:
        r = await client.post(
            "/api/data-mgmt/purge",
            headers=auth(world.a.owner_token),
            json={"groups": ["mitra", "proyek"], "confirm": "HAPUS", "snapshot": False},
        )
        assert r.status_code == 409 and world.a.project_id in r.json()["detail"]
        assert await db.vendors.count_documents({"id": vendor}) == 1  # ditolak utuh
        assert counts == {c: await db[c].count_documents({"org_id": org}) for c in counts}
    finally:
        await db.vendors.delete_many({"id": vendor})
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


# --- Positif: org yang punya rujukan estate tetap bisa menghapus data yang tidak dirujuk -------------------
async def test_delete_unreferenced_customer_ok_in_org_with_refs(client, world, refs, legacy_docs):
    """Org A punya rujukan estate (proyek lewat `estates`, pelanggan/unit/BAST lewat `refs`)."""
    cid = await legacy_docs("customers", name="Pelanggan Bebas Rujukan")
    r = await client.delete(f"/api/customers/{cid}", headers=auth(world.a.owner_token))
    assert r.status_code == 200, r.text
    assert await db.customers.count_documents({"id": cid}) == 0
    assert await db.customers.count_documents({"id": refs.ids.customer}) == 1


async def test_force_delete_unreferenced_project_ok_in_org_with_refs(client, world, refs, legacy_docs):
    t = _tag()
    project = await legacy_docs("projects", name="Proyek Bebas Rujukan", code=f"FP{t}")
    unit = await legacy_docs("units", project_id=project, code=f"F-{t}", status="available")
    r = await _force_delete(client, world, f"/api/projects/{project}")
    assert r.status_code == 200, r.text
    assert await db.projects.count_documents({"id": project}) == 0
    assert await db.units.count_documents({"id": unit}) == 0
    assert await db.projects.count_documents({"id": world.a.project_id}) == 1
    assert await db.units.count_documents({"id": refs.ids.unit}) == 1


async def test_purge_mitra_ok_in_org_with_refs(client, world):
    """Grup `mitra` tak memuat koleksi rujukan. Org B (milik sesi uji, bukan org seed) dipakai supaya purge
    tidak menghapus data seed org A."""
    org, h = world.b.org_id, auth(world.b.owner_token)
    vendor = f"vendor-{secrets.token_hex(6)}"
    await db.vendors.insert_one({"id": vendor, "org_id": org, "name": "Vendor Uji Purge"})
    try:
        prev = (await client.get("/api/data-mgmt/purge/preview", headers=h)).json()
        assert world.b.project_id in prev["estate_refs"]["project"]  # org ini memang punya rujukan estate
        body = {"groups": ["mitra"], "confirm": "HAPUS", "snapshot": False}
        r = await client.post("/api/data-mgmt/purge", headers=h, json=body)
        assert r.status_code == 200, r.text
        assert r.json()["collections"].get("vendors", 0) >= 1
        assert await db.vendors.count_documents({"id": vendor}) == 0
        assert await db.projects.count_documents({"id": world.b.project_id}) == 1
    finally:
        await db.vendors.delete_many({"id": vendor})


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


@pytest.mark.parametrize("bad_id", [["id-daftar"], {"v": "id-dokumen"}], ids=["list", "dict"])
async def test_restore_replace_non_string_id_without_refs_inserts_like_legacy(app, bad_id):
    """Arsip rusak (id bukan string) di org tanpa rujukan estate: seperti sebelum estate, dokumen tetap
    disisipkan; simulasi penyintas tidak boleh melempar TypeError (500)."""
    org, tag = f"org-g20-{secrets.token_hex(4)}", secrets.token_hex(4)
    custs = [
        {"id": f"c-{tag}", "name": "Pelanggan Biasa", "nik": f"N{tag}1"},
        {"id": bad_id, "name": "Pelanggan Id Rusak", "nik": f"N{tag}2"},
    ]
    payload = {"meta": {"format": data_mgmt_backup.FORMAT, "org_id": org}, "data": {"customers": custs}}
    actor = {"id": "u-uji", "org_id": org, "role": "owner", "email": "uji@example.test"}
    try:
        rep = await data_mgmt_backup.restore(payload, org, "uji", "replace", actor)
        assert rep["collections"]["customers"]["inserted"] == 2
        assert await db.customers.count_documents({"org_id": org}) == 2
        assert await db.customers.count_documents({"org_id": org, "id": bad_id}) == 1
    finally:
        await db.customers.delete_many({"org_id": org})
        await db.data_backups.delete_many({"org_id": org})


@pytest.mark.parametrize(
    "shadow",
    [(lambda nik: nik, False), (lambda nik: [nik], True), (lambda nik: [5, nik], True)],
    ids=["same_string", "array", "mixed_array"],  # array: Mongo $type cocok ke elemen -> kunci multikey
)
async def test_restore_replace_refuses_when_unique_duplicate_shadows_referenced(world, refs, shadow):  # P7
    """Duplikat `nik` (id lain) di depan pelanggan yang dirujuk: insert_many(ordered=False) menyimpan yang
    pertama dan menolak yang dirujuk (uq_customers_nik), jadi id-nya tidak boleh dihitung selamat."""
    shadow, fail_closed = shadow
    cid = refs.ids.customer
    payload = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    custs = payload["data"]["customers"]
    i = next(n for n, c in enumerate(custs) if c["id"] == cid)
    dup_id = f"dup-{secrets.token_hex(6)}"
    custs.insert(i, {**custs[i], "id": dup_id, "nik": shadow(custs[i]["nik"]), "name": "Duplikat NIK"})
    try:
        with pytest.raises(estate_refs.EstateReferenced) as exc:
            await data_mgmt_backup.restore(
                payload, world.a.org_id, "uji", "replace", await owner_user(world.a)
            )
        if fail_closed:  # indeks tak termodelkan: tak ada pelanggan yang dianggap selamat
            every = sorted(await public_api.referenced_ids("customer", world.a.org_id))
            assert exc.value.refs == {"customer": every} and cid in every
        else:  # kesamaan string dimodelkan: hanya yang kalah indeks unik
            assert exc.value.refs == {"customer": [cid]}
        assert await db.customers.count_documents({"id": cid}) == 1
    finally:
        await db.customers.delete_many({"id": dup_id})


@pytest.mark.parametrize(
    "partial, doc",
    [
        ({"nik": {"$type": ["string", "null"]}}, {"id": "x", "nik": "N1"}),  # bentuk list $type
        ({"aktif": {"$exists": True}}, {"id": "x", "nik": ["N1"]}),  # kunci array di luar filter parsial
    ],
    ids=["list_form_type", "array_key_outside_partial"],
)
async def test_survivor_simulation_fails_closed_on_unmodelled_index(partial, doc):
    name = f"tst_uidx_{secrets.token_hex(4)}"
    await db[name].create_index([("org_id", 1), ("nik", 1)], unique=True, partialFilterExpression=partial)
    try:
        assert await data_mgmt_backup._replace_survivors(name, [doc], "org-uji") is None
    finally:
        await db[name].drop()


def test_partial_match_unmodelled_forms():
    pm = data_mgmt_backup._partial_match
    is_str = {"nik": {"$type": "string"}}
    assert pm({"nik": "N1"}, is_str) is True
    assert pm({"nik": None}, is_str) is False and pm({}, is_str) is False
    for v in (["N1"], [5, "N1"], [], {"a": "N1"}):
        assert pm({"nik": v}, is_str) is None, v
    assert pm({"nik": ["N1"]}, {"nik": {"$exists": True}}) is None
    assert pm({"nik": "N1"}, {"nik": {"$type": ["string", "null"]}}) is None  # tidak melempar
    assert pm({"nik": "N1"}, {"nik": {"$type": 2}}) is None


def test_partial_match_scalar_equality():
    pm = data_mgmt_backup._partial_match
    assert pm({"state": "issued"}, {"state": "issued"}) is True
    assert pm({"state": "draft"}, {"state": "issued"}) is False
    assert pm({}, {"state": "issued"}) is False and pm({"state": None}, {"state": "issued"}) is False
    assert pm({"state": "issued"}, {"state": {"$eq": "issued"}}) is True
    assert pm({"state": "x"}, {"state": {"$eq": "issued"}}) is False
    assert pm({"n": 1.0}, {"n": 1}) is True and pm({"n": True}, {"n": 1}) is False
    assert pm({"b": True}, {"b": True}) is True and pm({"b": 1}, {"b": True}) is False
    assert pm({}, {"x": None}) is True and pm({"x": None}, {"x": {"$eq": None}}) is True
    assert pm({"x": "a"}, {"x": None}) is False
    for v in (["issued"], {"a": 1}):  # array/dokumen: Mongo mencocokkan elemen -> tak dimodelkan
        assert pm({"state": v}, {"state": "issued"}) is None, v
    assert pm({"state": "issued"}, {"state": {"$eq": ["issued"]}}) is None
    assert pm({"state": "issued"}, {"state": {"$eq": 1.5}}) is None
    assert pm({"state": "issued"}, {"state": {"$gt": "a"}}) is None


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


# --- Cascade paksa: BAST yang hanya terhubung lewat deal_id ke akar yang dihapus --------------------------
FORCE = {"force": "true", "reason": "uji hapus paksa cascade"}


def _tag() -> str:
    return secrets.token_hex(3).upper()


async def _force_delete(client, world, path: str):
    return await client.delete(path, params=FORCE, headers=auth(world.a.owner_token))


async def _assert_blocked(r, bast: str) -> None:
    assert r.status_code == 409, r.text
    assert bast in r.json()["detail"]
    assert await db.unit_handovers.count_documents({"id": bast}) == 1


async def test_force_delete_customer_checks_bast_of_deals_via_lead(client, world, ref_probe, legacy_docs):
    """Hapus paksa pelanggan ikut menghapus deal yang cocok lewat lead_id-nya, beserta BAST deal itu."""
    t = _tag()
    project = await legacy_docs("projects", name="Proyek Cascade", code=f"CC{t}")
    unit = await legacy_docs("units", project_id=project, code=f"C-{t}", status="available")
    lead = await legacy_docs("leads", name="Lead Cascade")
    customer = await legacy_docs("customers", name="Pelanggan Cascade", lead_id=lead)
    deal = await legacy_docs("deals", project_id=project, unit_id=unit, lead_id=lead)  # tanpa customer_id
    bast = await legacy_docs("unit_handovers", deal_id=deal, number=f"BAST-C{t}")  # hanya lewat deal_id
    await ref_probe.refer(handover_id=bast)
    await _assert_blocked(await _force_delete(client, world, f"/api/customers/{customer}"), bast)
    assert await db.customers.count_documents({"id": customer}) == 1


async def test_force_delete_project_checks_bast_of_project_deals(client, world, ref_probe, legacy_docs):
    """Hapus paksa proyek ikut menghapus deal ber-project_id itu (unitnya di proyek lain) beserta BAST-nya."""
    t = _tag()
    project = await legacy_docs("projects", name="Proyek Cascade", code=f"CP{t}")
    other = await legacy_docs("projects", name="Proyek Lain", code=f"CO{t}")
    unit = await legacy_docs("units", project_id=other, code=f"O-{t}", status="available")
    deal = await legacy_docs("deals", project_id=project, unit_id=unit)
    bast = await legacy_docs("unit_handovers", deal_id=deal, number=f"BAST-P{t}")
    await ref_probe.refer(handover_id=bast)
    await _assert_blocked(await _force_delete(client, world, f"/api/projects/{project}"), bast)
    assert await db.projects.count_documents({"id": project}) == 1


async def test_force_delete_project_checks_bast_of_deals_on_its_units(client, world, ref_probe, legacy_docs):
    """Hapus paksa proyek ikut menghapus deal di atas unitnya (deal tanpa project_id) beserta BAST-nya."""
    t = _tag()
    project = await legacy_docs("projects", name="Proyek Cascade", code=f"CU{t}")
    unit = await legacy_docs("units", project_id=project, code=f"U-{t}", status="available")
    deal = await legacy_docs("deals", unit_id=unit)
    bast = await legacy_docs("unit_handovers", deal_id=deal, number=f"BAST-U{t}")
    await ref_probe.refer(handover_id=bast)
    await _assert_blocked(await _force_delete(client, world, f"/api/projects/{project}"), bast)
    assert await db.units.count_documents({"id": unit}) == 1


async def test_force_delete_unit_checks_bast_of_deals_on_unit(client, world, ref_probe, legacy_docs):
    """Hapus paksa unit ikut menghapus deal di atas unit itu beserta BAST-nya (lewat deal_id)."""
    t = _tag()
    project = await legacy_docs("projects", name="Proyek Cascade", code=f"CN{t}")
    unit = await legacy_docs("units", project_id=project, code=f"N-{t}", status="available")
    deal = await legacy_docs("deals", project_id=project, unit_id=unit)
    bast = await legacy_docs("unit_handovers", deal_id=deal, number=f"BAST-N{t}")
    await ref_probe.refer(handover_id=bast)
    await _assert_blocked(await _force_delete(client, world, f"/api/projects/{project}/units/{unit}"), bast)
    assert await db.units.count_documents({"id": unit}) == 1
