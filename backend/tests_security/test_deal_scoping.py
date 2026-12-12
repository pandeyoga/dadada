"""D6 untuk deal: id deal milik org lain harus 404 dan tidak mengubah apa pun."""
import pytest
import pytest_asyncio

from core_utils import new_id, now_iso
from db import db, ORG_ID

OWNER_NUSA = "owner@nusaproperti.co.id"
VALID_BODY = {"DealAction": {}, "PpjbSign": {}, "AjbSign": {},
              "DealPricingDecision": {"approve": True, "reason": "uji lintas org"}}


@pytest_asyncio.fixture
async def booked():
    """Deal booked + unit milik ORG_ID; dihapus lagi setelah uji, lulus atau gagal."""
    unit_id, deal_id = new_id(), new_id()
    unit = {"id": unit_id, "org_id": ORG_ID, "code": "UJI-" + unit_id[:4], "status": "booked",
            "booked_by_deal": deal_id, "created_at": now_iso()}
    deal = {"id": deal_id, "org_id": ORG_ID, "unit_id": unit_id, "unit_code": unit["code"],
            "lead_id": new_id(), "status": "booked", "price": 100000000,
            "pricing_approval": {"state": "pending", "requested_by": "x@uji.example.com"},
            "created_at": now_iso()}
    await db.units.insert_one(dict(unit))
    await db.deals.insert_one(dict(deal))
    yield deal
    await db.deals.delete_one({"id": deal_id})
    await db.units.delete_one({"id": unit_id})


async def snapshot(d):
    return (await db.deals.find_one({"id": d["id"]}, {"_id": 0}),
            await db.units.find_one({"id": d["unit_id"]}, {"_id": 0}))


async def test_t05_other_org_owner_cannot_read_deal(client, login, auth, booked):
    h = auth(await login(OWNER_NUSA))
    assert (await client.get(f"/api/deals/{booked['id']}", headers=h)).status_code == 404
    own = auth(await login("owner@sipro.co.id"))
    assert (await client.get(f"/api/deals/{booked['id']}", headers=own)).status_code == 200


async def test_t05b_cancel_preview_404(client, login, auth, booked):
    h = auth(await login(OWNER_NUSA))
    assert (await client.get(f"/api/deals/{booked['id']}/cancel-preview", headers=h)).status_code == 404


async def test_t06_other_org_owner_cannot_cancel_deal(client, login, auth, booked):
    before = await snapshot(booked)
    h = auth(await login(OWNER_NUSA))
    r = await client.post(f"/api/deals/{booked['id']}/cancel",
                          json={"reason": "uji lintas org", "refund_mode": "forfeit"}, headers=h)
    assert r.status_code == 404
    assert await snapshot(booked) == before


@pytest.mark.parametrize("method,path,body", [
    ("get", "/legal", None), ("post", "/book", "DealAction"), ("post", "/ppjb", "PpjbSign"),
    ("post", "/ajb", "AjbSign"), ("post", "/pricing-approval", "DealPricingDecision"),
    ("delete", "?reason=uji+lintas+org+x", None)])
async def test_other_org_cannot_touch_deal_endpoints(client, login, auth, booked, method, path, body):
    before = await snapshot(booked)
    h = auth(await login(OWNER_NUSA))
    r = await client.request(method.upper(), f"/api/deals/{booked['id']}{path}",
                             json=VALID_BODY.get(body) if body else None, headers=h)
    assert r.status_code == 404, r.text
    assert await snapshot(booked) == before


async def test_booking_fee_invoice_pdf_404_for_other_org(client, login, auth, booked):
    h = auth(await login(OWNER_NUSA))
    assert (await client.get(f"/api/deals/{booked['id']}/invoice/pdf", headers=h)).status_code == 404
