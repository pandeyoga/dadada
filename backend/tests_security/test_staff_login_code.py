import asyncio
import json
from datetime import datetime, timedelta, timezone

from db import db
from helpers import req, ver
from portal_otp import GENERIC_FAIL


async def new_code_for(client, h, cid):
    return await client.post(f"/api/customers/{cid}/portal-login-code", headers=h)


async def _mgr(login, auth):
    return auth(await login("manager@sipro.co.id"))


async def test_staff_code_requires_portal_access_permission(client, login, auth, make_customer):
    c = await make_customer()
    assert (await new_code_for(client, auth(await login("sales@sipro.co.id")), c["id"])).status_code == 403
    for who in ("manager@sipro.co.id", "marketing@sipro.co.id", "owner@sipro.co.id"):
        assert (await new_code_for(client, auth(await login(who)), c["id"])).status_code == 200


async def test_staff_code_hashed_ten_minutes_and_audited(client, login, auth, make_customer, codes):
    c = await make_customer()
    d = (await new_code_for(client, await _mgr(login, auth), c["id"])).json()["data"]
    assert d["code"] == codes[8] and d["ttl_minutes"] == 10 and d["login_with"] == c["phone"]
    rec = await db.portal_login_codes.find_one({"customer_id": c["id"]}, {"_id": 0})
    assert codes[8] not in json.dumps(rec) and rec["used_at"] is None and len(rec["code_hash"]) == 64
    exp = datetime.fromisoformat(rec["expires_at"].replace("Z", "+00:00"))
    assert timedelta(minutes=9) < exp - datetime.now(timezone.utc) <= timedelta(minutes=10)
    log = await db.audit_logs.find_one({"resource": "portal_login_code", "action": "create",
                                        "entity_id": rec["id"]})
    assert log["actor"] == "manager@sipro.co.id" and codes[8] not in json.dumps(log, default=str)


async def test_staff_code_logs_in_once_through_verify_otp(client, login, auth, make_customer, codes):
    c = await make_customer()
    await new_code_for(client, await _mgr(login, auth), c["id"])
    assert (await ver(client, c["phone"], codes[8])).status_code == 200
    r = await ver(client, c["phone"], codes[8])
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    assert await db.audit_logs.count_documents({"resource": "portal_login_code", "action": "use"}) >= 1


async def test_staff_code_expires_and_new_code_supersedes_old(client, login, auth, make_customer, monkeypatch):
    import portal_otp
    seq = iter(["11111111", "22222222", "33333333"])
    monkeypatch.setattr(portal_otp, "new_code", lambda digits: next(seq))
    h = await _mgr(login, auth)
    c = await make_customer()
    await new_code_for(client, h, c["id"])
    await db.portal_login_codes.update_many({"customer_id": c["id"]}, {"$set": {
        "expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}})
    r = await ver(client, c["phone"], "11111111")
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    await new_code_for(client, h, c["id"])          # 22222222
    await new_code_for(client, h, c["id"])          # 33333333 menggantikan yang sebelumnya
    r = await ver(client, c["phone"], "22222222")
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    assert (await ver(client, c["phone"], "33333333")).status_code == 200


async def test_staff_code_other_org_customer_404_and_no_contact_400(client, login, auth, make_customer):
    sipro = await make_customer()
    assert (await new_code_for(client, auth(await login("owner@nusaproperti.co.id")), sipro["id"])).status_code == 404
    kosong = await make_customer(phone=False, email=None)
    assert (await new_code_for(client, auth(await login("owner@sipro.co.id")), kosong["id"])).status_code == 400


async def test_staff_code_inactive_portal_user_409(client, login, auth, make_customer):
    c = await make_customer()
    h = await _mgr(login, auth)
    assert (await new_code_for(client, h, c["id"])).status_code == 200
    await db.portal_users.update_one({"customer_id": c["id"]}, {"$set": {"is_active": False}})
    assert (await new_code_for(client, h, c["id"])).status_code == 409


async def test_email_only_buyer_uses_staff_code(client, prod, login, auth, make_customer, codes):
    c = await make_customer(phone=False, email="Ani.Pembeli@Contoh.co.id")
    assert (await req(client, "ani.pembeli@contoh.co.id")).status_code == 200
    assert await db.messages.count_documents({"to": {"$regex": "contoh.co.id", "$options": "i"}}) == 0
    pu = await db.portal_users.find_one({"customer_id": c["id"]})
    assert pu is None or await db.portal_otps.count_documents({"portal_user_id": pu["id"]}) == 0
    d = (await new_code_for(client, await _mgr(login, auth), c["id"])).json()["data"]
    assert d["login_with"] == "ani.pembeli@contoh.co.id"
    assert (await ver(client, "ani.pembeli@contoh.co.id", codes[8])).status_code == 200


async def test_staff_code_concurrent_single_use(client, login, auth, make_customer, codes):
    c = await make_customer()
    await new_code_for(client, await _mgr(login, auth), c["id"])
    rs = await asyncio.gather(*[ver(client, c["phone"], codes[8]) for _ in range(5)])
    assert sorted(r.status_code for r in rs) == [200, 400, 400, 400, 400]


async def test_staff_code_attempts_lock(client, login, auth, make_customer, codes):
    c = await make_customer()
    await new_code_for(client, await _mgr(login, auth), c["id"])
    wrong = "0" * 8 if codes[8] != "0" * 8 else "1" * 8
    for _ in range(5):
        r = await ver(client, c["phone"], wrong)
        assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    r = await ver(client, c["phone"], codes[8])      # benar, tetapi terkunci: sama dengan salah
    assert r.status_code == 400 and r.json()["detail"] == GENERIC_FAIL
    rec = await db.portal_login_codes.find_one({"customer_id": c["id"]})
    assert rec["used_at"] is None


async def test_staff_code_never_in_logs(client, login, auth, make_customer, codes, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    c = await make_customer()
    await new_code_for(client, await _mgr(login, auth), c["id"])
    await ver(client, c["phone"], codes[8])
    assert codes[8] not in caplog.text
    async for log in db.audit_logs.find({"resource": "portal_login_code"}):
        assert codes[8] not in json.dumps(log, default=str)
