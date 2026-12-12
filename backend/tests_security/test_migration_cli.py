"""Task 8: migrasi perbaikan data P0 (`migrations_security_p0`) dan CLI keamanan (`manage_security`).

Semua nilai rahasia dibangkitkan dengan `secrets`. Setiap dokumen yang dibuat atau diubah uji
dikembalikan di teardown fixture, juga bila uji gagal.
"""
import io
import os
import secrets

import pytest
import pytest_asyncio
from pymongo.errors import PyMongoError

import manage_security as ms
import migrations_security_p0 as mig
import seed
from db import db, ORG_ID


@pytest_asyncio.fixture
async def bersihkan():
    """Daftarkan (koleksi, filter) yang dihapus di teardown."""
    jejak = []
    yield lambda coll, flt: jejak.append((coll, flt))
    for coll, flt in jejak:
        await db[coll].delete_many(flt)


@pytest_asyncio.fixture
async def pulihkan_user():
    """Simpan dokumen user sebelum CLI mengubahnya; kembalikan persis di teardown."""
    simpan = {}

    async def _simpan(email):
        doc = await db.users.find_one({"email": email})
        simpan[email] = doc
        return doc
    yield _simpan
    for doc in simpan.values():
        if doc:
            await db.users.replace_one({"_id": doc["_id"]}, doc)


async def _run_ids():
    return [d["id"] async for d in db.migration_runs.find({"name": mig.MIGRATION_NAME}, {"id": 1})]


async def test_security_migration_idempotent_and_reports(bersihkan):
    kode = str(secrets.randbelow(900000) + 100000)
    bersihkan("migration_runs", {"name": mig.MIGRATION_NAME, "id": {"$nin": await _run_ids()}})
    bersihkan("customers", {"id": {"$in": ["c-up", "c-low", "c-solo", "c-tanpa-org"]}})
    bersihkan("leads", {"id": "l-org-kosong"})
    bersihkan("portal_users", {"id": "pu-x"})
    bersihkan("portal_otps", {"portal_user_id": "pu-lama"})
    bersihkan("messages", {"id": {"$in": ["m-lama", "m-kind", "m-sipro"]}})
    bersihkan("users", {"id": "u-sa2"})
    bersihkan("audit_logs", {"id": "a-grant-lama"})
    await db.portal_otps.insert_one({"portal_user_id": "pu-lama", "code": kode})
    await db.customers.insert_many([{"id": "c-up", "org_id": ORG_ID, "email": "Tabrak@Uji.Local"},
                                    {"id": "c-low", "org_id": ORG_ID, "email": "tabrak@uji.local"},
                                    {"id": "c-solo", "org_id": ORG_ID, "email": "Solo@Uji.Local"},
                                    {"id": "c-tanpa-org", "email": "tanpa@uji.local"}])
    await db.leads.insert_one({"id": "l-org-kosong", "org_id": "", "email": "kosong@uji.local"})
    await db.portal_users.insert_one({"id": "pu-x", "org_id": "org-nusa", "customer_id": "c-solo"})
    await db.messages.insert_many([
        {"id": "m-lama", "org_id": ORG_ID, "kind": "notification",
         "body": f"Kode OTP Portal Estora Anda: {kode} (berlaku 10 menit)."},
        {"id": "m-kind", "org_id": ORG_ID, "kind": "otp", "body": f"kode {kode}"},
        # Format sebelum rebrand (sebelum commit 6baef81): kind "notification", awalan SIPRO.
        {"id": "m-sipro", "org_id": ORG_ID, "kind": "notification",
         "body": f"Kode OTP Portal SIPRO Anda: {kode} (berlaku 10 menit)."}])
    await db.users.insert_one({"id": "u-sa2", "org_id": ORG_ID, "email": "sa2@uji.local", "role": "super_admin"})
    await db.audit_logs.insert_one({"id": "a-grant-lama", "org_id": ORG_ID, "resource": "users",
                                    "action": "update", "meta": {"role": "super_admin"}})

    rep = await mig.run_security_p0(force=True)

    assert rep["portal_otps_deleted"] >= 1
    assert await db.portal_otps.count_documents({"code": {"$exists": True}}) == 0
    assert any(c["collection"] == "customers" and set(c["ids"]) == {"c-up", "c-low"} for c in rep["email_collisions"])
    assert (await db.customers.find_one({"id": "c-up"}))["email"] == "Tabrak@Uji.Local"
    assert (await db.customers.find_one({"id": "c-solo"}))["email"] == "solo@uji.local"
    assert rep["emails_lowercased"]["customers"] >= 1
    assert "pu-x" in rep["portal_org_mismatch"] and "sa2@uji.local" in rep["superadmins_to_review"]
    assert seed.SUPERADMIN_EMAIL not in rep["superadmins_to_review"]
    assert "a-grant-lama" in rep["superadmin_grants_in_audit"]
    for mid in ("m-lama", "m-kind", "m-sipro"):
        m = await db.messages.find_one({"id": mid})
        assert kode not in m["body"] and m.get("redacted") is True, mid
    assert rep["messages_redacted"] >= 3
    assert rep["docs_without_org_id"]["customers"] >= 1 and rep["docs_without_org_id"]["leads"] >= 1
    assert "org_id" not in await db.customers.find_one({"id": "c-tanpa-org"})
    assert rep["demo_accounts_active"] == []  # bukan produksi
    simpan = await db.migration_runs.find_one({"name": mig.MIGRATION_NAME}, sort=[("at", -1)])
    assert simpan["id"] and simpan["at"] and simpan["portal_org_mismatch"] == rep["portal_org_mismatch"]

    ulang = await mig.run_security_p0(force=True)
    assert ulang["messages_redacted"] == 0 and ulang["portal_otps_deleted"] == 0
    assert sum(ulang["emails_lowercased"].values()) == 0
    assert await mig.run_security_p0() == {"skipped": True}


async def test_security_migration_lists_active_demo_accounts_in_production(prod, bersihkan):
    bersihkan("migration_runs", {"name": mig.MIGRATION_NAME, "id": {"$nin": await _run_ids()}})
    rep = await mig.run_security_p0(force=True)
    assert "owner@sipro.co.id" in rep["demo_accounts_active"]
    assert seed.SUPERADMIN_EMAIL not in rep["demo_accounts_active"]


async def test_cli_set_password_requires_twelve_chars_and_audits(client, pulihkan_user, bersihkan):
    email = "sales2@sipro.co.id"
    uid = (await pulihkan_user(email))["id"]
    bersihkan("audit_logs", {"actor": "cli", "entity_id": uid})
    with pytest.raises(ValueError):
        await ms.set_password(email, secrets.token_hex(4))
    pw = secrets.token_urlsafe(16)
    out = await ms.set_password(email, pw)
    assert pw not in repr(out)
    assert (await client.post("/api/auth/login", json={"email": email, "password": pw})).status_code == 200
    log = await db.audit_logs.find_one({"actor": "cli", "action": "cli_set_password", "entity_id": uid})
    assert log and log["actor_role"] == "system" and pw not in repr(log)
    with pytest.raises(LookupError):
        await ms.set_password(f"tidakada{secrets.token_hex(3)}@uji.local", secrets.token_urlsafe(16))


async def test_cli_revoke_super_admin_old_token_loses_platform_powers(client, login, auth, bersihkan, make_customer):
    email = f"plat{secrets.token_hex(3)}@uji.example.com"
    pw, uid = secrets.token_urlsafe(16), f"u-plat-{secrets.token_hex(3)}"
    bersihkan("users", {"id": uid})
    bersihkan("audit_logs", {"actor": "cli", "entity_id": uid})
    await db.users.insert_one({"id": uid, "org_id": ORG_ID, "email": email, "role": "sales_manager",
                               "password_hash": __import__("security").hash_password(pw), "is_active": True})
    milik, asing = await make_customer(), await make_customer(org="org-nusa")
    bersihkan("customers", {"id": {"$in": [milik["id"], asing["id"]]}})

    await ms.grant_super_admin(email)
    u = await db.users.find_one({"id": uid})
    assert u["role"] == "super_admin" and u["platform_granted_via"] == "cli" and u["platform_granted_at"]
    tok = await login(email, pw)
    r = await client.post("/api/admin/orgs/org-nusa/switch", headers=auth(tok))
    assert r.status_code == 200, r.text
    sw = r.json()["access_token"]
    sebelum = (await client.get("/api/customers?limit=200", headers=auth(sw))).json()["data"]
    assert any(x["id"] == asing["id"] for x in sebelum)  # token switch memang bertindak sebagai org-nusa

    await ms.revoke_super_admin(email, "sales_manager")
    assert (await db.users.find_one({"id": uid}))["role"] == "sales_manager"
    assert (await client.post(f"/api/admin/orgs/{ORG_ID}/switch", headers=auth(sw))).status_code == 403
    assert (await client.post("/api/admin/orgs/org-nusa/switch", headers=auth(sw))).status_code == 403
    rows = (await client.get("/api/customers?limit=200", headers=auth(sw))).json()["data"]
    assert rows and all(x["org_id"] == ORG_ID for x in rows)
    assert all(x["id"] != asing["id"] for x in rows)
    aksi = {a["action"] async for a in db.audit_logs.find({"actor": "cli", "entity_id": uid})}
    assert {"cli_grant", "cli_revoke"} <= aksi


async def test_cli_revoke_rules_keep_last_super_admin(capsys):
    sa = seed.SUPERADMIN_EMAIL
    assert await db.users.count_documents({"role": "super_admin", "is_active": {"$ne": False}}) == 1
    for peran in ("super_admin", "peran_tak_dikenal", "ai_agent"):
        with pytest.raises(ValueError):
            await ms.revoke_super_admin(sa, peran)
    with pytest.raises(ValueError):
        await ms.revoke_super_admin(sa, "owner")  # tidak akan tersisa super admin aktif
    with pytest.raises(ValueError):
        await ms.revoke_super_admin("sales@sipro.co.id", "sales")  # bukan super admin
    assert (await db.users.find_one({"email": sa}))["role"] == "super_admin"
    assert await ms.run_cli(["revoke", "--email", sa, "--role", "owner"], io.StringIO("")) != 0
    capsys.readouterr()
    assert await ms.run_cli(["list"], io.StringIO("")) == 0
    assert sa in capsys.readouterr().out
    assert [x["email"] for x in await ms.list_super_admins()] == [sa]


async def test_cli_rekey_secrets_roundtrip(monkeypatch, bersihkan):
    import wa_gateway as gw
    bersihkan("channel_accounts", {"id": "ch-rekey"})
    bersihkan("audit_logs", {"actor": "cli", "action": "cli_rekey_secrets"})
    lama, baru, nilai = os.environ["JWT_SECRET"], secrets.token_urlsafe(48), secrets.token_hex(8)
    await db.channel_accounts.insert_one({"id": "ch-rekey", "org_id": ORG_ID, "code": "rekey",
                                          "token_enc": gw.encrypt(nilai),
                                          "credentials_enc": {"token": gw.encrypt(nilai)}})
    monkeypatch.setenv("JWT_SECRET", baru)
    try:
        out = await ms.rekey_secrets(lama)
        d = await db.channel_accounts.find_one({"id": "ch-rekey"})
        ulang = await ms.rekey_secrets(lama)  # diulang: semua sudah memakai kunci baru
    finally:
        # Kembalikan semua channel ke kunci harness supaya uji lain tetap bisa mendekripsi.
        monkeypatch.setenv("JWT_SECRET", lama)
        balik = await ms.rekey_secrets(baru)
    assert out["failed"] == 0 and out["docs"] >= 1 and out["fields"] >= 2
    assert ulang["failed"] == 0 and ulang["fields"] == 0 and ulang["already"] >= 2
    monkeypatch.setenv("JWT_SECRET", baru)
    assert gw.decrypt(d["token_enc"]) == nilai == gw.decrypt(d["credentials_enc"]["token"])
    monkeypatch.setenv("JWT_SECRET", lama)
    assert balik["failed"] == 0
    d = await db.channel_accounts.find_one({"id": "ch-rekey"})
    assert gw.decrypt(d["token_enc"]) == nilai == gw.decrypt(d["credentials_enc"]["token"])


async def test_cli_rekey_writes_nothing_when_a_field_fails(monkeypatch, bersihkan):
    import wa_gateway as gw
    bersihkan("channel_accounts", {"id": {"$in": ["ch-baik", "ch-rusak"]}})
    lama, nilai = os.environ["JWT_SECRET"], secrets.token_hex(8)
    enc = gw.encrypt(nilai)
    await db.channel_accounts.insert_many([
        {"id": "ch-baik", "org_id": ORG_ID, "code": "baik", "token_enc": enc},
        {"id": "ch-rusak", "org_id": ORG_ID, "code": "rusak", "token_enc": secrets.token_urlsafe(40)}])
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    out = await ms.rekey_secrets(lama)
    assert out["failed"] >= 1
    assert (await db.channel_accounts.find_one({"id": "ch-baik"}))["token_enc"] == enc
    # Kontrak kode keluar: gagal sebelum penulisan = kode khusus (skrip boleh memulihkan rahasia lama).
    assert await ms.run_cli(["rekey-secrets"], io.StringIO(lama)) == ms.EXIT_REKEY_NOTHING_WRITTEN
    assert await ms.run_cli(["rekey-secrets"], io.StringIO("")) == ms.EXIT_REKEY_NOTHING_WRITTEN
    assert (await db.channel_accounts.find_one({"id": "ch-baik"}))["token_enc"] == enc


class _GagalTulis:
    """Proksi koleksi: `update_one` ke-`ke` dan seterusnya melempar galat Mongo."""

    def __init__(self, asli, ke):
        self._asli, self._ke, self.n = asli, ke, 0

    def __getattr__(self, nama):
        return getattr(self._asli, nama)

    async def update_one(self, *a, **k):
        self.n += 1
        if self.n >= self._ke:
            raise PyMongoError("simulasi koneksi putus")
        return await self._asli.update_one(*a, **k)


class _DbProksi:
    def __init__(self, asli, koleksi):
        self._asli, self.channel_accounts = asli, koleksi

    def __getattr__(self, nama):
        return getattr(self._asli, nama)


@pytest_asyncio.fixture
async def rekey_uji(monkeypatch, bersihkan):
    """Dua channel berkunci lama, env sudah memakai kunci baru. Teardown mengembalikan SEMUA
    channel ke kunci harness (rekey diulang aman) lalu menghapus data uji."""
    import wa_gateway as gw
    bersihkan("channel_accounts", {"id": {"$in": ["ch-r1", "ch-r2"]}})
    bersihkan("audit_logs", {"actor": "cli", "action": "cli_rekey_secrets"})
    lama, baru, nilai = os.environ["JWT_SECRET"], secrets.token_urlsafe(48), secrets.token_hex(8)
    await db.channel_accounts.insert_many([{"id": f"ch-r{i}", "org_id": ORG_ID, "code": f"r{i}",
                                            "token_enc": gw.encrypt(nilai)} for i in (1, 2)])
    monkeypatch.setenv("JWT_SECRET", baru)
    yield lama, baru, nilai
    monkeypatch.undo()  # env, ms.db, rbac.audit_log kembali asli
    balik = await ms.rekey_secrets(baru)
    assert balik["failed"] == 0


async def test_cli_rekey_write_error_after_first_write_returns_incomplete(rekey_uji, monkeypatch):
    import wa_gateway as gw
    lama, _, nilai = rekey_uji
    kol = _GagalTulis(db.channel_accounts, ke=2)
    monkeypatch.setattr(ms, "db", _DbProksi(db, kol))
    code = await ms.run_cli(["rekey-secrets"], io.StringIO(lama))
    assert code == ms.EXIT_REKEY_INCOMPLETE and code not in (0, ms.EXIT_REKEY_NOTHING_WRITTEN)
    assert kol.n == 2  # satu dokumen sudah ditulis dengan kunci baru sebelum galat
    # Pemulihan sesuai instruksi skrip: kunci baru dipertahankan, rekey diulang dengan rahasia lama.
    monkeypatch.setattr(ms, "db", db)
    assert await ms.run_cli(["rekey-secrets"], io.StringIO(lama)) == 0
    for d in await db.channel_accounts.find({"id": {"$in": ["ch-r1", "ch-r2"]}}).to_list(None):
        assert gw.decrypt(d["token_enc"]) == nilai


async def test_cli_rekey_audit_failure_after_writes_still_succeeds(rekey_uji, monkeypatch):
    import rbac
    import wa_gateway as gw
    lama, _, nilai = rekey_uji

    async def audit_rusak(*a, **k):
        raise PyMongoError("simulasi audit gagal")
    monkeypatch.setattr(rbac, "audit_log", audit_rusak)
    assert await ms.run_cli(["rekey-secrets"], io.StringIO(lama)) == 0
    for d in await db.channel_accounts.find({"id": {"$in": ["ch-r1", "ch-r2"]}}).to_list(None):
        assert gw.decrypt(d["token_enc"]) == nilai


async def test_cli_reads_password_from_stdin_and_never_prints_it(client, capsys, pulihkan_user, bersihkan):
    email = "finance@sipro.co.id"
    uid = (await pulihkan_user(email))["id"]
    bersihkan("audit_logs", {"actor": "cli", "entity_id": uid})
    pw = secrets.token_urlsafe(16)
    assert await ms.run_cli(["set-password", "--email", email], io.StringIO(pw + "\n")) == 0
    keluar = capsys.readouterr()
    assert pw not in keluar.out and pw not in keluar.err
    assert (await client.post("/api/auth/login", json={"email": email, "password": pw})).status_code == 200
    pendek = secrets.token_hex(4)
    assert await ms.run_cli(["set-password", "--email", email], io.StringIO(pendek)) != 0
    keluar = capsys.readouterr()
    assert pendek not in keluar.out and pendek not in keluar.err
    assert await ms.run_cli(["subperintah-tak-dikenal"], io.StringIO("")) != 0


async def test_security_migration_reports_orgs_and_leftover_demo_org(bersihkan, capsys, caplog):
    import logging
    bersihkan("migration_runs", {"name": mig.MIGRATION_NAME, "id": {"$nin": await _run_ids()}})
    caplog.set_level(logging.WARNING, logger="sipro.migrations_security_p0")
    rep = await mig.run_security_p0(force=True)
    assert rep["orgs_total"] == await db.orgs.count_documents({}) == 2
    assert rep["orgs_active"] == 2 and rep["demo_org_present"] is True
    assert "demo_org_present" in caplog.text                 # ikut di peringatan "perlu ditinjau"
    sebelum = (await db.orgs.find_one({"id": "org-nusa"}))["status"]
    await db.orgs.update_one({"id": "org-nusa"}, {"$set": {"status": "suspended"}})
    try:
        rep = await mig.run_security_p0(force=True)
    finally:
        await db.orgs.update_one({"id": "org-nusa"}, {"$set": {"status": sebelum}})
    assert rep["orgs_total"] == 2 and rep["orgs_active"] == 1 and rep["demo_org_present"] is False
    capsys.readouterr()
    assert await ms.run_cli(["report"], io.StringIO("")) == 0
    out = capsys.readouterr().out
    assert all(f'"{k}"' in out for k in ("orgs_total", "orgs_active", "demo_org_present"))
