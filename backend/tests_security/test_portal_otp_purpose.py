"""Perubahan legacy #4 (ADR 0015): OTP dan kode staf ber-purpose, login tanpa provisi, undangan."""
import secrets

import pytest
import pytest_asyncio
from fastapi import HTTPException

import portal_otp as po
from core_utils import new_id, now_iso
from db import ORG_ID, db


def _digits(n: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(n))


def _phone() -> str:
    return "+62812" + _digits(8)


@pytest_asyncio.fixture
async def pu(client):
    doc = {"id": new_id(), "org_id": ORG_ID, "is_active": True, "customer_id": None, "lead_id": None,
           "name": "Warga Uji", "phone": _phone(), "email": None, "created_at": now_iso(),
           "last_login_at": None}
    await db.portal_users.insert_one(dict(doc))
    doc.pop("_id", None)
    return doc


@pytest.fixture
def staff():
    return {"email": "manager@sipro.co.id", "role": "manager", "org_id": ORG_ID}


@pytest.fixture
def fixed_codes(monkeypatch):
    c = {6: _digits(6), 8: _digits(8)}
    monkeypatch.setattr(po, "new_code", lambda digits: c[digits])
    return c


async def _fails(coro):
    with pytest.raises(HTTPException) as e:
        await coro
    assert e.value.status_code == 400 and e.value.detail == po.GENERIC_FAIL


async def test_step_up_otp_cannot_login(pu, fixed_codes):
    assert await po.issue_challenge(pu, "step_up") == fixed_codes[6]
    await _fails(po.verify_challenge(pu, fixed_codes[6], "login"))


async def test_login_otp_cannot_step_up(pu, fixed_codes):
    await po.issue_challenge(pu, "login")
    await _fails(po.verify_challenge(pu, fixed_codes[6], "step_up"))


async def test_new_request_supersedes_other_purpose(pu, fixed_codes, monkeypatch):
    await po.issue_challenge(pu, "step_up")
    monkeypatch.setattr(po, "new_code", lambda digits: "".join(reversed(fixed_codes[6])) if
                        "".join(reversed(fixed_codes[6])) != fixed_codes[6] else _digits(6))
    new = await po.issue_challenge(pu, "login")
    assert new != fixed_codes[6]
    await _fails(po.verify_challenge(pu, fixed_codes[6], "step_up"))
    assert (await po.verify_challenge(pu, new, "login")).method == "otp"


async def test_master_otp_never_satisfies_step_up(monkeypatch, pu):
    master = _digits(8)
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("PORTAL_MASTER_OTP", master)
    await _fails(po.verify_challenge(pu, master, "step_up"))
    assert (await po.verify_challenge(pu, master, "login")).method == "master"


async def test_staff_step_up_code_requires_reason(pu, staff):
    for bad in (None, "pendek", "         "):
        with pytest.raises(ValueError):
            await po.issue_staff_code(pu, staff, purpose="step_up", reason=bad)
    with pytest.raises(ValueError):
        await po.issue_staff_code(pu, staff, purpose="bukan_purpose")


async def test_staff_code_purpose_and_reason_returned(pu, staff, fixed_codes):
    reason = "Warga kehilangan ponsel, verifikasi tatap muka"
    out = await po.issue_staff_code(pu, staff, purpose="step_up", reason=reason)
    assert out["code"] == fixed_codes[8]
    rec = await db.portal_login_codes.find_one({"id": out["id"]})
    assert rec["purpose"] == "step_up" and rec["reason"] == reason
    res = await po.verify_challenge(pu, fixed_codes[8], "step_up")
    assert tuple(res) == ("staff", out["id"], reason)
    audit = await db.audit_logs.find_one({"resource": "portal_login_code", "action": "use",
                                          "entity_id": out["id"]})
    assert audit and fixed_codes[8] not in str(audit)


async def test_staff_login_code_rejected_for_step_up(pu, staff, fixed_codes):
    out = await po.issue_staff_code(pu, staff)
    rec = await db.portal_login_codes.find_one({"id": out["id"]})
    assert rec["purpose"] == "login"
    await _fails(po.verify_challenge(pu, fixed_codes[8], "step_up"))
    res = await po.verify_challenge(pu, fixed_codes[8], "login")
    assert res.method == "staff" and res.record_id == out["id"] and res.reason is None


async def test_legacy_issue_otp_verify_unchanged(pu, fixed_codes):
    assert await po.issue_otp(pu) == fixed_codes[6]
    doc = await db.portal_otps.find_one({"portal_user_id": pu["id"]})
    assert doc["purpose"] == "login"
    assert await po.verify(pu, fixed_codes[6]) == "otp"
    # dokumen lama tanpa purpose dianggap login
    await db.portal_otps.insert_one({"portal_user_id": pu["id"], "org_id": ORG_ID,
                                     "code_hash": po.code_hash(pu["id"], fixed_codes[6]), "attempts": 0,
                                     "expires_at": po.due_in(minutes=5), "created_at": now_iso()})
    assert await po.verify(pu, fixed_codes[6]) == "otp"


async def test_find_login_does_not_provision(client):
    from db import db as _db
    phone = _phone()
    await _db.customers.insert_one({"id": new_id(), "org_id": ORG_ID, "name": "Hanya Customer",
                                    "phone": phone, "email": None, "created_at": now_iso()})
    assert await po.find_login(ORG_ID, phone) is None
    assert await _db.portal_users.count_documents({"org_id": ORG_ID, "phone": phone}) == 0


async def test_find_login_returns_active_only(pu):
    assert (await po.find_login(ORG_ID, pu["phone"]))["id"] == pu["id"]
    await db.portal_users.update_one({"id": pu["id"]}, {"$set": {"is_active": False}})
    assert await po.find_login(ORG_ID, pu["phone"]) is None


async def test_ensure_portal_user_for_invite_normalizes_phone(client):
    tail = _digits(8)
    a = await po.ensure_portal_user_for_invite(ORG_ID, f"0812-{tail[:4]}-{tail[4:]}", "Tamu Satu")
    b = await po.ensure_portal_user_for_invite(ORG_ID, f"+62 812 {tail[:4]} {tail[4:]}", "Tamu Satu")
    assert a["id"] == b["id"] and a["phone"] == f"+62812{tail}"
    assert a["source"] == "estate_invite" and a["customer_id"] is None and a["is_active"] is True
    assert await db.portal_users.count_documents({"org_id": ORG_ID, "phone": a["phone"]}) == 1


async def test_ensure_portal_user_for_invite_reuses_existing_buyer(client):
    phone = _phone()
    cid = new_id()
    buyer = {"id": new_id(), "org_id": ORG_ID, "is_active": True, "customer_id": cid, "lead_id": None,
             "name": "Pembeli", "phone": phone, "email": None, "created_at": now_iso(), "last_login_at": None}
    await db.portal_users.insert_one(dict(buyer))
    got = await po.ensure_portal_user_for_invite(ORG_ID, phone, "Nama Lain")
    assert got["id"] == buyer["id"] and got["customer_id"] == cid
    assert "_id" not in got
