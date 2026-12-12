import json, secrets
from db import db
from helpers import req


async def test_t13_sales_cannot_read_wa_log(client, login, auth):
    hs = auth(await login("sales@sipro.co.id"))
    assert (await client.get("/api/wa/messages", headers=hs)).status_code == 403
    assert (await client.get("/api/wa/stats", headers=hs)).status_code == 403
    hm = auth(await login("manager@sipro.co.id"))
    assert (await client.get("/api/wa/messages", headers=hm)).status_code == 200
    assert (await client.get("/api/wa/stats", headers=hm)).status_code == 200


async def test_otp_body_redacted_but_adapter_gets_code(client, make_customer, codes, monkeypatch):
    import wa_gateway as gw
    terkirim = []

    async def tangkap(self, payload):
        terkirim.append(payload)
        return {"ok": True, "status": "simulated", "provider_message_id": None}
    monkeypatch.setattr(gw.SimulationAdapter, "send", tangkap)
    c = await make_customer()
    await req(client, c["phone"])
    m = await db.messages.find_one({"kind": "otp", "to": c["phone"]}, {"_id": 0})
    assert m["body"] == gw.REDACTED_OTP_BODY and m["redacted"] is True
    assert codes[6] not in json.dumps(m, default=str)
    assert codes[6] in json.dumps(terkirim)
    semua = [json.dumps(x, default=str) async for x in db.messages.find({"to": c["phone"]})]
    assert all(codes[6] not in s for s in semua)


async def test_non_otp_body_not_redacted(monkeypatch):
    import wa_gateway as gw
    await gw.send("org_x_nonexistent", "+628123456789", kind="test", body="halo biasa")
    try:
        m = await db.messages.find_one({"org_id": "org_x_nonexistent", "kind": "test"}, {"_id": 0})
        assert m["body"] == "halo biasa" and m["redacted"] is False
    finally:
        await db.messages.delete_many({"org_id": "org_x_nonexistent"})


def test_auth_template_payload_has_copy_code_button():
    import wa_gateway as gw
    kode = str(secrets.randbelow(900000) + 100000)
    p = gw._template_payload("62812", {"code": "portal_otp", "category": "authentication"}, [kode])
    assert {"type": "button", "sub_type": "url", "index": "0",
            "parameters": [{"type": "text", "text": kode}]} in p["template"]["components"]
    p2 = gw._template_payload("62812", {"code": "x", "category": "utility"}, [kode])
    assert all(c["type"] != "button" for c in p2["template"]["components"])
