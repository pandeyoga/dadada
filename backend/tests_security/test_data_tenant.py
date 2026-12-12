import io
import json
import secrets
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
import seed
from openpyxl import load_workbook

import data_mgmt_backup as bk
import tenant_data as td
import wa_gateway as gw
from db import db, ORG_ID

NUSA = "owner@nusaproperti.co.id"


async def owner(login, auth, email="owner@sipro.co.id"):
    return auth(await login(email))


async def restore(client, h, payload, mode):
    f = {"file": ("b.json", json.dumps(payload, default=str).encode(), "application/json")}
    return await client.post("/api/data-mgmt/restore", files=f,
                             data={"mode": mode, "confirm": "RESTORE"}, headers=h)


def arsip(org, data):
    return {"meta": {"format": "sipro-backup", "version": 1, "org_id": org}, "data": data}


@pytest_asyncio.fixture
async def kanal():
    token = gw.encrypt(secrets.token_hex(8))
    await db.channel_accounts.update_one(
        {"org_id": ORG_ID, "code": "uji_rahasia"},
        {"$set": {"id": "ch-uji", "org_id": ORG_ID, "code": "uji_rahasia", "token_enc": token}}, upsert=True)
    yield token
    await db.channel_accounts.delete_many({"id": "ch-uji"})


@pytest_asyncio.fixture
async def proyek_sipro():
    p = await db.projects.find_one({"org_id": ORG_ID}, {"_id": 0})
    yield p
    await db.projects.replace_one({"id": p["id"]}, p)
    await db.projects.delete_many({"id": p["id"], "org_id": {"$ne": ORG_ID}})


@pytest_asyncio.fixture
async def rapikan_snapshot():
    yield
    async for rec in db.data_backups.find({}):
        bk.backup_dir(rec["org_id"]).joinpath(rec["filename"]).unlink(missing_ok=True)
    await db.data_backups.delete_many({})


@pytest_asyncio.fixture
async def pulihkan_izin():
    sebelum = await db.permission_settings.find_one({"key": "rbac_matrix"})
    yield
    await db.permission_settings.delete_one({"key": "rbac_matrix"})
    if sebelum:
        await db.permission_settings.insert_one(sebelum)
    import rbac
    await rbac.load_custom_roles(force=True)


async def test_t11_backup_has_no_secrets_or_global_collections(client, login, auth, kanal, rapikan_snapshot):
    raw = (await client.get("/api/data-mgmt/backup.json", headers=await owner(login, auth))).content
    p = json.loads(raw)
    assert b"password_hash" not in raw and not set(p["data"]) & td.TENANT_EXCLUDED
    assert all(not set(d) & set(td.SECRET_FIELDS["channel_accounts"])
               for d in p["data"].get("channel_accounts", []))


async def test_t23_restore_replace_cannot_wipe_audit_logs(client, login, auth, rapikan_snapshot):
    n = await db.audit_logs.count_documents({})
    r = await restore(client, await owner(login, auth), arsip(ORG_ID, {"audit_logs": []}), "replace")
    assert r.status_code == 200 and r.json()["collections"]["audit_logs"]["ignored"] is True
    assert await db.audit_logs.count_documents({}) >= n


async def test_t24_restore_replace_cannot_touch_permission_settings(client, login, auth, rapikan_snapshot, pulihkan_izin):
    r = await restore(client, await owner(login, auth),
                  arsip(ORG_ID, {"permission_settings": [{"key": "rbac_matrix", "matrix": {"users": {"sales": ["view"]}}}]}),
                  "replace")
    assert r.status_code == 200, r.text
    assert (await client.get("/api/admin/users", headers=auth(await login("sales@sipro.co.id")))).status_code == 403


async def test_t26_restore_merge_cannot_rewrite_audit_actor(client, login, auth, rapikan_snapshot):
    log = await db.audit_logs.find_one({}, {"_id": 0})
    r = await restore(client, await owner(login, auth), arsip(ORG_ID, {"audit_logs": [{**log, "actor": "palsu@uji.local"}]}), "merge")
    assert r.status_code == 200, r.text
    assert (await db.audit_logs.find_one({"id": log["id"]}))["actor"] == log["actor"]


async def test_t27_restore_merge_cannot_move_other_org_project(client, login, auth, proyek_sipro, rapikan_snapshot):
    p = proyek_sipro
    h = await owner(login, auth, NUSA)
    body = {"projects": [{**p, "name": "DIBAJAK"}, {**p, "org_id": "org-nusa", "name": "DIBAJAK"}]}
    rep = (await restore(client, h, arsip("org-nusa", body), "merge")).json()["collections"]["projects"]
    assert rep["rejected_org"] == 1 and rep["skipped_foreign_id"] == 1
    assert (await db.projects.find_one({"id": p["id"]}))["name"] == p["name"]
    assert await db.projects.count_documents({"id": p["id"]}) == 1


@pytest_asyncio.fixture
async def proyek_nusa():
    d = {"id": f"p-{secrets.token_hex(3)}", "org_id": "org-nusa", "code": f"N{secrets.token_hex(2)}",
         "name": "Proyek nusa uji"}
    await db.projects.insert_one(dict(d))
    yield d
    await db.projects.delete_many({"id": d["id"]})


async def _keadaan():
    return {"sipro": await db.projects.find({"org_id": ORG_ID}, {"_id": 0}).sort("id", 1).to_list(None),
            "nusa": await db.projects.find({"org_id": "org-nusa"}, {"_id": 0}).sort("id", 1).to_list(None),
            "snap": await db.data_backups.count_documents({})}


async def test_restore_foreign_org_archive_rejected(client, login, auth, proyek_sipro, proyek_nusa, rapikan_snapshot):
    sebelum = await _keadaan()
    assert sebelum["sipro"] and sebelum["nusa"]
    h_nusa = await owner(login, auth, NUSA)
    p, n = proyek_sipro, proyek_nusa
    # (a) meta.org_id milik org lain
    r = await restore(client, h_nusa, arsip(ORG_ID, {"projects": []}), "replace")
    assert r.status_code == 400 and "organisasi lain" in r.json()["detail"]
    assert await _keadaan() == sebelum
    # (b) meta cocok, semua dokumen milik org lain; (c) campuran dokumen sendiri dan asing
    for docs in ([{**p, "name": "DIBAJAK"}], [{**n, "name": "SENDIRI"}, {**p, "name": "DIBAJAK"}]):
        r = await restore(client, h_nusa, arsip("org-nusa", {"projects": docs}), "replace")
        assert r.status_code == 400 and r.json()["detail"] == "Arsip memuat data organisasi lain; restore dibatalkan."
        assert await _keadaan() == sebelum
    # (d) id milik org lain tanpa org_id di dokumen
    r = await restore(client, h_nusa, arsip("org-nusa", {"projects": [{"id": p["id"], "name": "DIBAJAK"}]}), "replace")
    assert r.status_code == 400
    assert await _keadaan() == sebelum


async def test_restore_merge_rejects_per_document_and_keeps_rows(client, login, auth, proyek_sipro, proyek_nusa, rapikan_snapshot):
    h = await owner(login, auth, NUSA)
    p, n = proyek_sipro, proyek_nusa
    sipro_sebelum = await db.projects.find({"org_id": ORG_ID}, {"_id": 0}).sort("id", 1).to_list(None)
    r = await restore(client, h, arsip("org-nusa", {"projects": [{**n, "name": "BARU"}, {**p, "name": "DIBAJAK"}]}), "merge")
    assert r.status_code == 200, r.text
    rep = r.json()["collections"]["projects"]
    assert rep["rejected_org"] == 1 and rep["updated"] == 1
    assert (await db.projects.find_one({"id": n["id"]}))["name"] == "BARU"
    assert await db.projects.find({"org_id": ORG_ID}, {"_id": 0}).sort("id", 1).to_list(None) == sipro_sebelum


async def test_restore_replace_keeps_channel_secrets(client, login, auth, kanal, rapikan_snapshot):
    h = await owner(login, auth)
    p = json.loads((await client.get("/api/data-mgmt/backup.json", headers=h)).content)
    assert any(d.get("id") == "ch-uji" for d in p["data"]["channel_accounts"])
    r = await restore(client, h, p, "replace")
    assert r.status_code == 200, r.text
    doc = await db.channel_accounts.find_one({"id": "ch-uji"})
    assert doc and doc["token_enc"] == kanal


async def test_snapshot_retention_prunes_old(monkeypatch, rapikan_snapshot):
    now = datetime.now(timezone.utc)
    recs = []
    for nama, umur in (("lama.json", 31), ("baru.json", 1)):
        (bk.backup_dir(ORG_ID) / nama).write_text("{}")
        rec = {"id": f"uji-{nama}", "org_id": ORG_ID, "filename": nama, "label": "uji", "kind": "manual",
               "created_at": (now - timedelta(days=umur)).isoformat()}
        await db.data_backups.insert_one(dict(rec))
        recs.append(rec)
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "0")
    assert await bk.prune_snapshots(ORG_ID) == 0
    monkeypatch.delenv("BACKUP_RETENTION_DAYS")
    assert await bk.prune_snapshots(ORG_ID) == 1
    assert not (bk.backup_dir(ORG_ID) / "lama.json").exists() and (bk.backup_dir(ORG_ID) / "baru.json").exists()
    assert not await db.data_backups.find_one({"id": "uji-lama.json"})
    assert await db.data_backups.find_one({"id": "uji-baru.json"})


async def test_legacy_snapshot_download_is_sanitized(client, login, auth, rapikan_snapshot):
    fname = "legacy.json"
    legacy = {"meta": {"format": "sipro-backup", "version": 1, "org_id": ORG_ID},
              "data": {"users": [{"id": "u1", "email": "a@b.c", "password_hash": secrets.token_hex(8)}],
                       "permission_settings": [{"key": "rbac_matrix"}],
                       "projects": [{"id": "p1", "org_id": ORG_ID}]}}
    (bk.backup_dir(ORG_ID) / fname).write_bytes(json.dumps(legacy).encode())
    await db.data_backups.insert_one({"id": "uji-legacy", "org_id": ORG_ID, "filename": fname,
                                      "label": "x", "kind": "manual", "created_at": datetime.now(timezone.utc).isoformat()})
    r = await client.get("/api/data-mgmt/snapshots/uji-legacy/download", headers=await owner(login, auth))
    assert r.status_code == 200
    assert b"password_hash" not in r.content
    data = r.json()["data"]
    assert "users" not in data and "permission_settings" not in data and "projects" in data


async def test_full_export_rejects_users_and_strips_secrets(client, login, auth, kanal):
    h = await owner(login, auth)
    assert (await client.get("/api/data-mgmt/full/export.xlsx?collections=users", headers=h)).status_code == 400
    r = await client.get("/api/data-mgmt/full/export.xlsx?collections=channel_accounts", headers=h)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    hdr = [c.value for c in wb["channel_accounts"][1]]
    assert hdr and not [c for c in hdr if str(c).endswith(("_enc", "_hash"))]


async def test_full_import_cannot_insert_foreign_id(client, login, auth, proyek_sipro, rapikan_snapshot):
    from openpyxl import Workbook
    h = await owner(login, auth, NUSA)
    p = proyek_sipro
    nusa_p = {"id": f"p-{secrets.token_hex(3)}", "org_id": "org-nusa", "code": f"U{secrets.token_hex(2)}",
              "name": "Proyek nusa uji"}
    await db.projects.insert_one(dict(nusa_p))
    try:
        r = await client.get("/api/data-mgmt/full/export.xlsx?collections=projects", headers=h)
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb["projects"]
        hdr = {c.value: i + 1 for i, c in enumerate(ws[1])}
        ws.append([None] * len(hdr))
        row = ws.max_row
        ws.cell(row=row, column=hdr["id"], value=p["id"])
        ws.cell(row=row, column=hdr["name"], value="DIBAJAK")
        buf = io.BytesIO()
        wb.save(buf)
        r = await client.post("/api/data-mgmt/full/sessions", headers=h,
                              files={"file": ("t.xlsx", buf.getvalue())})
        assert r.status_code == 200, r.text
        sid = r.json()["id"]
        r = await client.post(f"/api/data-mgmt/full/sessions/{sid}/commit", headers=h,
                              json={"mode": "update", "skip_errors": True, "confirm": "IMPOR"})
        assert r.status_code == 200, r.text
        assert (await db.projects.find_one({"id": p["id"]}))["name"] == p["name"]
        assert await db.projects.count_documents({"id": p["id"]}) == 1
    finally:
        await db.projects.delete_many({"id": nusa_p["id"]})
        await db.data_import_sessions.delete_many({"org_id": "org-nusa"})


async def test_excel_import_users_inactive_random_password_and_no_platform_role():
    from data_mgmt_import import Ctx, h_users, RowError
    ctx = Ctx(ORG_ID, "uji", "upsert", False)
    warn = []
    e = f"imp{secrets.token_hex(3)}@uji.local"
    try:
        await h_users(ctx, {"name": "Imp", "email": e, "role": "sales"}, warn)
        u = await db.users.find_one({"email": e})
        assert u["is_active"] is False and warn
        for bad in ({"name": "X", "email": f"y{e}", "role": "super_admin"},
                    {"name": "SA", "email": seed.SUPERADMIN_EMAIL, "role": "sales"}):
            with pytest.raises(RowError):
                await h_users(Ctx(ORG_ID, "uji", "upsert", False), bad, [])
    finally:
        await db.users.delete_many({"email": e})


async def test_prune_never_raises(monkeypatch, rapikan_snapshot):
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "99999999999")
    assert await bk.prune_snapshots(ORG_ID) == 0  # tidak OverflowError
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "abc")
    await db.data_backups.insert_many([
        {"id": "uji-hilang", "org_id": ORG_ID, "filename": "tidak-ada.json", "created_at": old},
        {"id": "uji-tanpa-nama", "org_id": ORG_ID, "created_at": old},
        {"id": "uji-kosong", "org_id": ORG_ID, "filename": "", "created_at": old}])
    assert await bk.prune_snapshots(ORG_ID) == 3
    assert await db.data_backups.count_documents({"id": {"$in": ["uji-hilang", "uji-tanpa-nama", "uji-kosong"]}}) == 0


async def test_prune_tolerates_oserror(monkeypatch, rapikan_snapshot):
    from pathlib import Path
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    await db.data_backups.insert_one({"id": "uji-oserr", "org_id": ORG_ID, "filename": "x.json", "created_at": old})
    def boom(self, missing_ok=False):
        raise PermissionError("uji")
    monkeypatch.setattr(Path, "unlink", boom)
    assert await bk.prune_snapshots(ORG_ID) == 1
