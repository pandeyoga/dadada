import asyncio
import re
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest_asyncio

from db import db, ORG_ID
from helpers import rand6, req, ver


async def test_t12a_request_otp_hides_code_in_production(client, prod, wa_live, make_customer, codes):
    c = await make_customer()
    r = await req(client, c["phone"])
    assert r.status_code == 200 and r.json()["dev_code"] is None
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    doc = await db.portal_otps.find_one({"portal_user_id": pu["id"]})
    assert "code" not in doc and doc["code_hash"] != codes[6] and doc["attempts"] == 0
    exp = datetime.fromisoformat(doc["expires_at"].replace("Z", "+00:00"))
    assert timedelta(minutes=4) < exp - datetime.now(timezone.utc) <= timedelta(minutes=5)


async def test_dev_code_only_when_shortcuts_allowed(client, make_customer, codes):
    c = await make_customer()
    assert (await req(client, c["phone"])).json()["dev_code"] == codes[6]


async def test_t12b_wrong_codes_lock_after_five_attempts(client, prod, wa_live, make_customer, codes, monkeypatch):
    import rate_limit
    import portal_otp
    from portal_otp import GENERIC_FAIL
    monkeypatch.setenv("PORTAL_OTP_VERIFY_IP_MAX", "1000")
    c = await make_customer()
    await req(client, c["phone"])
    rs = [await ver(client, c["phone"], rand6()) for _ in range(40)]
    assert all(r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL for r in rs)
    rate_limit.reset_all()
    r = await ver(client, c["phone"], codes[6])           # kode benar, tetapi sudah terkunci
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert (await db.portal_otps.find_one({"portal_user_id": pu["id"]}))["attempts"] == portal_otp.max_attempts()


async def test_t12b_concurrent_wrong_codes_cannot_exceed_attempt_limit(client, prod, wa_live, make_customer, codes):
    from portal_otp import GENERIC_FAIL
    c = await make_customer()
    await req(client, c["phone"])
    rs = await asyncio.gather(*[ver(client, c["phone"], rand6()) for _ in range(12)])
    assert all(r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL for r in rs)
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert (await db.portal_otps.find_one({"portal_user_id": pu["id"]}))["attempts"] == 5


async def test_request_otp_background_send_same_response_registered_or_not(client, prod, wa_live, make_customer,
                                                                          codes, monkeypatch):
    import portal_otp
    calls = []

    async def fake_send(pu, code):
        calls.append(pu["id"])
        return {"provider": "whatsapp_cloud"}
    monkeypatch.setattr(portal_otp, "send_otp", fake_send)
    c = await make_customer()
    unknown = "+62812" + "".join(str(secrets.randbelow(10)) for _ in range(8))
    a, b = await req(client, c["phone"]), await req(client, unknown)
    assert a.status_code == b.status_code == 200
    ja, jb = a.json(), b.json()
    assert ja["dev_code"] is None and jb["dev_code"] is None
    assert {k: v for k, v in ja.items() if k != "masked"} == {k: v for k, v in jb.items() if k != "masked"}
    assert len(calls) == 1                                  # terkirim lewat jalur latar belakang


async def test_background_send_failure_is_not_surfaced(client, prod, wa_live, make_customer, codes, monkeypatch):
    import portal_otp

    async def boom(pu, code):
        raise RuntimeError("gateway mati")
    monkeypatch.setattr(portal_otp, "send_otp", boom)
    c = await make_customer()
    assert (await req(client, c["phone"])).status_code == 200


async def test_otp_single_use_and_expiry(client, prod, wa_live, make_customer, codes):
    c = await make_customer()
    await req(client, c["phone"])
    assert (await ver(client, c["phone"], codes[6])).status_code == 200
    assert (await ver(client, c["phone"], codes[6])).status_code == 400
    await db.portal_users.update_one({"customer_id": c["id"]}, {"$set": {"last_login_at": None}})
    await req_after_reset(client, c)
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    await db.portal_otps.update_one({"portal_user_id": pu["id"]}, {"$set": {"expires_at": past}})
    assert (await ver(client, c["phone"], codes[6])).status_code == 400


async def req_after_reset(client, c):
    import rate_limit
    rate_limit.reset_all()
    assert (await req(client, c["phone"])).status_code == 200


async def test_t12c_no_builtin_master_otp(client, make_customer):
    c = await make_customer()
    for _ in range(3):
        assert (await ver(client, c["phone"], rand6())).status_code == 400
    pola = re.compile(r'PORTAL_MASTER_OTP"\s*,\s*"')
    root = Path(__file__).resolve().parents[1]
    assert not [p for p in root.rglob("*.py") if not any(x.startswith("tests") for x in p.relative_to(root).parts)
                and not p.name.startswith(("test_", "backend_test", "conftest")) and pola.search(p.read_text())]


async def test_t12d_master_rejected_in_production(client, prod, make_customer, monkeypatch):
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    c = await make_customer()
    assert (await ver(client, c["phone"], m)).status_code == 400
    assert (await client.get("/api/portal/me")).status_code == 401


async def test_master_accepted_in_dev_only_when_explicit_and_long_enough(client, make_customer, monkeypatch):
    c = await make_customer()
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    assert (await ver(client, c["phone"], m)).status_code == 200
    pendek = str(secrets.randbelow(9000) + 1000)
    monkeypatch.setenv("PORTAL_MASTER_OTP", pendek)
    assert (await ver(client, c["phone"], pendek)).status_code == 400


async def test_demo_mode_in_production_keeps_demo_shortcuts(client, prod, make_customer, codes, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    c = await make_customer()
    assert (await req(client, c["phone"])).json()["dev_code"] == codes[6]
    assert (await ver(client, c["phone"], m)).status_code == 200


async def test_t14_unknown_contact_same_response(client, prod, make_customer):
    c = await make_customer()
    unknown = "+62812" + "".join(str(secrets.randbelow(10)) for _ in range(8))
    a, b = (await req(client, c["phone"])).json(), (await req(client, unknown)).json()
    assert a.keys() == b.keys() and {k: a[k] for k in a if k != "masked"} == {k: b[k] for k in b if k != "masked"}
    assert await db.portal_users.count_documents({"phone": unknown}) == 0
    assert await db.messages.count_documents({"to": unknown}) == 0


async def test_t14_verify_unknown_contact_generic_400(client):
    r = await ver(client, "+6281299999999", rand6())
    assert r.status_code == 400 and r.json()["detail"] == "Kode salah atau sudah tidak berlaku."


async def test_email_only_buyer_request_sends_nothing(client, prod, make_customer):
    c = await make_customer(phone=False, email="solo." + secrets.token_hex(3) + "@contoh.co.id")
    r = await req(client, c["email"])
    assert r.status_code == 200 and r.json()["dev_code"] is None
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert not pu or await db.portal_otps.count_documents({"portal_user_id": pu["id"]}) == 0


async def test_request_otp_cooldown_hourly_and_ip_limits(client, prod, make_customer, monkeypatch):
    import rate_limit
    c = await make_customer()
    assert (await req(client, c["phone"])).status_code == 200
    r = await req(client, c["phone"])
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    rate_limit.reset_all()
    monkeypatch.setenv("PORTAL_OTP_COOLDOWN_S", "0")
    monkeypatch.setenv("PORTAL_OTP_MAX_SENDS_PER_HOUR", "2")
    st = [(await req(client, c["phone"])).status_code for _ in range(3)]
    assert st == [200, 200, 429]
    rate_limit.reset_all()
    monkeypatch.setenv("PORTAL_OTP_MAX_SENDS_PER_HOUR", "5")
    monkeypatch.setenv("PORTAL_OTP_IP_MAX", "3")
    cs = [await make_customer() for _ in range(4)]
    st = [(await req(client, x["phone"])).status_code for x in cs]
    assert st == [200, 200, 200, 429]


async def test_lookup_scoped_to_instance_org(client, make_customer, monkeypatch):
    c = await make_customer(org="org-nusa")
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    await req(client, c["phone"])
    assert await db.portal_users.count_documents({"phone": c["phone"]}) == 0
    assert (await ver(client, c["phone"], m)).status_code == 400


async def test_email_lookup_case_insensitive_and_escaped(client, make_customer, monkeypatch):
    await make_customer(phone=False, email="Budi.Uji@Contoh.co.id")
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    assert (await ver(client, "budi.uji@contoh.co.id", m)).status_code == 200
    assert (await ver(client, ".*@contoh.co.id", m)).status_code == 400


async def test_t28_empty_master_and_empty_code(client, make_customer, monkeypatch):
    c = await make_customer()
    monkeypatch.setenv("PORTAL_MASTER_OTP", "")
    r = await ver(client, c["phone"], "")
    assert r.status_code == 400 and "token" not in r.json()


async def test_t15_portal_query_token_only_for_files(client, make_customer, monkeypatch):
    c = await make_customer()
    m = rand6()
    monkeypatch.setenv("PORTAL_MASTER_OTP", m)
    tok = (await ver(client, c["phone"], m)).json()["token"]
    assert (await client.get(f"/api/portal/me?auth={tok}")).status_code == 401
    assert (await client.get("/api/portal/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 200
    assert (await client.get(f"/api/portal/receipts/tidak-ada/pdf?auth={tok}")).status_code != 401


async def test_auth_template_used_when_approved(client, make_customer, codes):
    await db.wa_templates.insert_one({"id": "tpl-otp-uji", "org_id": ORG_ID, "code": "portal_otp",
                                      "status": "approved", "category": "authentication", "body": "Kode {{1}}"})
    try:
        c = await make_customer()
        await req(client, c["phone"])
        m = await db.messages.find_one({"kind": "otp", "to": c["phone"]}, sort=[("created_at", -1)])
        assert m["is_template"] is True and m["template_code"] == "portal_otp"
    finally:
        await db.wa_templates.delete_one({"id": "tpl-otp-uji"})


# ---- I1: OTP hanya diterbitkan bila ada yang bisa menerimanya (WA live) atau jalan pintas demo boleh.
async def test_i1_production_simulated_wa_issues_no_otp(client, prod, make_customer, codes):
    from portal_otp import GENERIC_FAIL
    c = await make_customer()
    unknown = "+62812" + "".join(str(secrets.randbelow(10)) for _ in range(8))
    a, b = await req(client, c["phone"]), await req(client, unknown)
    assert a.status_code == b.status_code == 200
    ja, jb = a.json(), b.json()
    assert ja["dev_code"] is None                       # respons sama dengan kontak tak terdaftar
    assert {k: v for k, v in ja.items() if k != "masked"} == {k: v for k, v in jb.items() if k != "masked"}
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert not pu or await db.portal_otps.count_documents({"portal_user_id": pu["id"]}) == 0
    assert await db.messages.count_documents({"to": c["phone"]}) == 0
    for kode in (codes[6], rand6()):
        r = await ver(client, c["phone"], kode)
        assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL


async def test_i1_demo_mode_production_simulated_wa_still_issues(client, prod, make_customer, codes, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    c = await make_customer()
    r = await req(client, c["phone"])
    assert r.status_code == 200 and r.json()["dev_code"] == codes[6]
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert await db.portal_otps.count_documents({"portal_user_id": pu["id"]}) == 1
    assert (await ver(client, c["phone"], codes[6])).status_code == 200


async def test_i1_simulation_follows_official_channel_and_drives_dev_code(client, make_customer, codes, monkeypatch):
    """Satu penentu "WA berjalan dalam mode simulasi" (R1) untuk dev_code dan untuk penerbitan."""
    import portal_otp as po
    import wa_gateway as gw
    assert await po.wa_simulated(ORG_ID) is True        # harness: tanpa kredensial WA
    ch = await gw._channel(ORG_ID)
    terkirim = []

    async def kirim_palsu(pu, code):                     # tanpa jaringan ke Meta
        terkirim.append(pu["id"])
        return {"provider": "whatsapp_cloud"}
    monkeypatch.setattr(po, "send_otp", kirim_palsu)
    monkeypatch.setenv("WHATSAPP_TOKEN", secrets.token_hex(16))
    monkeypatch.setenv("WHATSAPP_PHONE_ID", str(secrets.randbelow(10 ** 12)))
    await db.channel_accounts.update_one({"id": ch["id"]}, {"$set": {"mode": "live"}})
    try:
        assert await po.wa_simulated(ORG_ID) is False
        c = await make_customer()
        r = await req(client, c["phone"])                # dev: live → kode tidak ditampilkan, tetap dikirim
        assert r.status_code == 200 and r.json()["dev_code"] is None and len(terkirim) == 1
    finally:
        balik = {"$set": {"mode": ch["mode"]}} if "mode" in ch else {"$unset": {"mode": ""}}
        await db.channel_accounts.update_one({"id": ch["id"]}, balik)


async def test_otp_message_ttl_follows_config(client, prod, make_customer, monkeypatch):
    menit = secrets.randbelow(50) + 6                    # bukan 5 (bawaan lama yang tertulis mati)
    monkeypatch.setenv("PORTAL_OTP_TTL_MIN", str(menit))
    c = await make_customer()
    msg = (await req(client, c["phone"])).json()["message"]
    assert f"berlaku {menit} menit" in msg and "berlaku 5 menit" not in msg


# ---- I1 lanjutan: OTP hanya terbit bila benar-benar bisa sampai (live + kanal aktif + template approved).
@pytest_asyncio.fixture
async def kanal_live(monkeypatch):
    """Kanal WA resmi org bawaan dibuat live dengan kredensial env acak. Kiriman ke Meta ditangkap
    (tanpa jaringan). Kanal dan template uji dipulihkan/dihapus di teardown, juga bila uji gagal."""
    import wa_gateway as gw
    ch = await gw._channel(ORG_ID)
    asli = await db.channel_accounts.find_one({"id": ch["id"]})
    monkeypatch.setenv("WHATSAPP_TOKEN", secrets.token_hex(16))
    monkeypatch.setenv("WHATSAPP_PHONE_ID", str(secrets.randbelow(10 ** 12)))
    await db.channel_accounts.update_one({"id": ch["id"]}, {"$set": {"mode": "live", "is_active": True,
                                                                     "channel_mode": "cloud"}})
    terkirim, tpl_ids = [], []

    async def tangkap(self, payload):
        terkirim.append(payload)
        return {"ok": True, "status": "sent", "provider_message_id": "wamid.uji-" + secrets.token_hex(4),
                "error_code": None, "error_detail": None}
    monkeypatch.setattr(gw.MetaCloudAdapter, "send", tangkap)

    async def template(status="approved"):
        doc = {"id": "tpl-otp-" + secrets.token_hex(3), "org_id": ORG_ID, "code": "portal_otp", "status": status,
               "category": "authentication", "body": "Kode {{1}}", "language": "id"}
        await db.wa_templates.insert_one(dict(doc))
        tpl_ids.append(doc["id"])
        return doc
    yield {"channel_id": ch["id"], "terkirim": terkirim, "template": template}
    await db.channel_accounts.replace_one({"_id": asli["_id"]}, asli)
    await db.wa_templates.delete_many({"id": {"$in": tpl_ids}})


async def _otp_count(c) -> int:
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    return await db.portal_otps.count_documents({"portal_user_id": pu["id"]}) if pu else 0


async def test_i1_live_active_but_no_approved_template_issues_no_otp(client, prod, kanal_live, make_customer, codes):
    from portal_otp import GENERIC_FAIL
    await kanal_live["template"](status="draft")          # ada, tetapi belum approved
    c = await make_customer()
    r = await req(client, c["phone"])
    assert r.status_code == 200 and r.json()["dev_code"] is None
    assert await _otp_count(c) == 0 and kanal_live["terkirim"] == []
    for kode in (codes[6], rand6()):
        v = await ver(client, c["phone"], kode)
        assert v.status_code == 400 and v.json()["detail"] == GENERIC_FAIL


async def test_i1_live_template_but_inactive_channel_issues_no_otp(client, prod, kanal_live, make_customer, codes):
    await kanal_live["template"]()
    await db.channel_accounts.update_one({"id": kanal_live["channel_id"]}, {"$set": {"is_active": False}})
    c = await make_customer()
    unknown = "+62812" + "".join(str(secrets.randbelow(10)) for _ in range(8))
    a, b = await req(client, c["phone"]), await req(client, unknown)
    assert a.status_code == b.status_code == 200
    assert {k: v for k, v in a.json().items() if k != "masked"} == {k: v for k, v in b.json().items() if k != "masked"}
    assert await _otp_count(c) == 0 and kanal_live["terkirim"] == []
    assert await db.messages.count_documents({"to": c["phone"]}) == 0


async def test_i1_live_active_and_approved_template_issues_and_sends_template(client, prod, kanal_live,
                                                                             make_customer, codes, monkeypatch):
    import portal_otp as po
    await kanal_live["template"]()
    baca, asli = [], po.wa_config

    async def hitung(org_id):
        baca.append(org_id)
        return await asli(org_id)
    monkeypatch.setattr(po, "wa_config", hitung)
    c = await make_customer()
    r = await req(client, c["phone"])
    assert r.status_code == 200 and r.json()["dev_code"] is None
    assert len(baca) == 1                       # satu bacaan konfigurasi WA per permintaan, tanpa query ganda
    assert await _otp_count(c) == 1
    assert len(kanal_live["terkirim"]) == 1
    kirim = kanal_live["terkirim"][0]
    assert kirim["type"] == "template" and kirim["template"]["name"] == "portal_otp"
    assert (await ver(client, c["phone"], codes[6])).status_code == 200


async def test_i1_otp_deliverable_needs_live_active_channel_and_approved_template(kanal_live, monkeypatch):
    import portal_otp as po
    assert await po.otp_deliverable(ORG_ID) is False                         # live + aktif, tanpa template
    await kanal_live["template"]()
    assert await po.otp_deliverable(ORG_ID) is True
    monkeypatch.setenv("PORTAL_OTP_TEMPLATE_CODE", "kode_lain_" + secrets.token_hex(2))
    assert await po.otp_deliverable(ORG_ID) is False                         # kode template dari env
    monkeypatch.delenv("PORTAL_OTP_TEMPLATE_CODE")
    await db.channel_accounts.update_one({"id": kanal_live["channel_id"]}, {"$set": {"mode": "simulation"}})
    assert await po.otp_deliverable(ORG_ID) is False                         # simulasi
