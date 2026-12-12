"""Rantai eksploit R3 (S-01, S-02, S-06) yang diuji langkah demi langkah.
Probe tunggal sudah dicakup di berkas lain; di sini hanya urutan multi-langkah."""
import pytest_asyncio

import seed
from db import db, ORG_ID
from helpers import rand6, req, ver

OWNER_NUSA = "owner@nusaproperti.co.id"


@pytest_asyncio.fixture
async def dibuat(make_customer):
    """Pembeli uji dan jejak OTP/pengguna portal/pesan WA-nya dihapus walau uji gagal."""
    ids = []

    async def _buat(**kw):
        c = await make_customer(**kw)
        ids.append(c)
        return c
    yield _buat
    for c in ids:
        for pu in await db.portal_users.find({"customer_id": c["id"]}).to_list(10):
            await db.portal_otps.delete_many({"portal_user_id": pu["id"]})
        await db.portal_users.delete_many({"customer_id": c["id"]})
        if c.get("phone"):
            await db.messages.delete_many({"to": c["phone"]})
        await db.customers.delete_one({"id": c["id"]})


async def test_chain_s01_anonymous_buyer_takeover_blocked(client, prod, wa_live, dibuat, codes, monkeypatch):
    import rate_limit
    from portal_otp import GENERIC_FAIL
    monkeypatch.setenv("PORTAL_OTP_VERIFY_IP_MAX", "5")
    korban = await dibuat()
    r = await req(client, korban["phone"])
    assert r.status_code == 200 and r.json()["dev_code"] is None            # langkah 1: kode tidak bocor
    tebakan = [await ver(client, korban["phone"], rand6()) for _ in range(5)]
    assert all(t.status_code == 400 and t.json()["detail"] == GENERIC_FAIL for t in tebakan)
    assert (await ver(client, korban["phone"], rand6())).status_code == 429  # langkah 2: penebak diblokir per IP
    assert (await ver(client, korban["phone"], codes[6])).status_code == 429  # kode benar pun tidak lolos dari IP itu
    rate_limit.reset_all()                                                   # penyerang ganti IP: kode sudah terkunci
    r = await ver(client, korban["phone"], codes[6])
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    assert "access_token" not in r.text
    assert (await client.get("/api/portal/me")).status_code == 401           # langkah 3: tanpa token tidak ada akses


async def test_chain_s02_owner_to_platform_blocked(client, login, auth, dibuat):
    h = auth(await login(OWNER_NUSA))
    dalam_org_lain = await dibuat()                                          # pelanggan di org bawaan, bukan org-nusa
    owner = await db.users.find_one({"email": OWNER_NUSA})
    r = await client.put(f"/api/admin/users/{owner['id']}", json={"role": "super_admin"}, headers=h)
    assert r.status_code == 403                                              # langkah 1: naikkan diri
    r = await client.post(f"/api/admin/orgs/{ORG_ID}/switch", headers=h)
    assert r.status_code == 403                                              # langkah 2: pindah ke org lain
    assert (await db.users.find_one({"email": OWNER_NUSA}))["role"] == "owner"
    r = await client.get("/api/customers?limit=200", headers=h)              # langkah 3: data tetap org sendiri
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["data"]}
    assert dalam_org_lain["id"] not in ids
    milik_nusa = {x["id"] async for x in db.customers.find({"org_id": "org-nusa"}, {"id": 1})}
    assert ids <= milik_nusa
    # super_admin sah tetap tidak terdampak
    assert (await client.get("/api/auth/me", headers=auth(await login(seed.SUPERADMIN_EMAIL)))).status_code == 200


async def test_chain_s06_sales_reads_otp_from_wa_log_blocked(client, login, auth, dibuat, codes):
    from wa_gateway import REDACTED_OTP_BODY
    korban = await dibuat()
    assert (await req(client, korban["phone"])).status_code == 200           # OTP dikirim, masuk log WA
    hs = auth(await login("sales@sipro.co.id"))
    assert (await client.get("/api/wa/messages", headers=hs)).status_code == 403
    assert (await client.get("/api/wa/stats", headers=hs)).status_code == 403
    hm = auth(await login("manager@sipro.co.id"))
    r = await client.get("/api/wa/messages?limit=200", headers=hm)
    assert r.status_code == 200
    assert codes[6] not in r.text                                            # kode tidak ada di respons log
    baris = [m for m in r.json().get("data", r.json()) if isinstance(m, dict) and m.get("to") == korban["phone"]]
    assert baris and all(m["body"] == REDACTED_OTP_BODY for m in baris if m.get("kind") == "otp")
    r2 = await ver(client, korban["phone"], REDACTED_OTP_BODY)               # isi log tidak bisa dipakai login
    assert r2.status_code == 400
