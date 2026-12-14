"""Auth warga (Task 10): OTP/kode staf, perangkat, refresh berputar, step-up, app-config."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import os
import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timedelta

import handover_engine as he
import httpx
import pytest
import pytest_asyncio
from db import ORG_ID as ORG
from db import db
from estate.adapters import identity
from estate.adapters.staff_auth import StaffUser
from estate.identity import auth_service, queries, service, setup_service, tokens
from estate.identity.household_models import DEVICES, MEMBERS, PERSONS
from estate.identity.models import Estate
from estate_world import make_bast_unit
from helpers import STAFF, SYSTEM, auth, enable, owner_user
from platform_data import bizdate, collections, crypto, errors, flags, outbox, repo, specs, tx

pytestmark = pytest.mark.usefixtures("schema")

BASE = "/api/resident/v1"
COOKIE = "rdg_refresh"
COOKIE_PATH = "/api/resident/v1/auth"
MSG = (
    "Bila nomor terdaftar, kode dikirim lewat WhatsApp. "
    "Belum menerima? Minta kode masuk ke pengelola kawasan."
)
STEP_REASON = "verifikasi ganti anggota rumah"


@pytest.fixture(autouse=True)
def _limits():
    import rate_limit

    rate_limit.reset_all()
    yield
    rate_limit.reset_all()


@pytest_asyncio.fixture
async def rc(app):
    """Klien segar per uji: jar cookie sendiri, jadi cookie refresh tidak bocor ke klien sesi."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def staff(world) -> StaffUser:
    await enable(world.a)
    u = await owner_user(world.a)
    return StaffUser(user_id=u["id"], org_id=u["org_id"], roles=frozenset({u["role"]}), raw=u)


# --- pembantu ------------------------------------------------------------------------------------


def _phone() -> str:
    return f"+62857{secrets.randbelow(10**8):08d}"


def _device(device_id: str | None = None) -> dict:
    return {"device_id": device_id or secrets.token_hex(16), "platform": "web", "name": "Peramban Uji"}


@dataclass
class Sess:
    login: identity.LoginRef
    phone: str
    device_id: str
    access: str
    refresh: str
    did: str


async def _new_login(name: str = "Warga Uji") -> tuple[str, identity.LoginRef]:
    phone = _phone()
    return phone, await identity.ensure_login_for_invite(ORG, phone, name)


async def _code(staff: StaffUser, ref: identity.LoginRef, purpose: str = "login", reason=None) -> str:
    return (await identity.issue_staff_code(ORG, ref.portal_user_id, staff, purpose, reason)).code


async def _verify(c, phone: str, code: str, device: dict | None = None):
    body = {"phone": phone, "code": code, "device": device or _device()}
    return await c.post(f"{BASE}/auth/otp/verify", json=body)


async def _session(c, staff: StaffUser, *, phone=None, ref=None, device_id=None) -> Sess:
    if ref is None:
        phone, ref = await _new_login()
    device_id = device_id or secrets.token_hex(16)
    r = await _verify(c, phone, await _code(staff, ref), _device(device_id))
    assert r.status_code == 200, r.text
    access = r.json()["access_token"]
    return Sess(ref, phone, device_id, access, r.cookies.get(COOKIE), tokens.decode_access(access).did)


async def _cookie_post(c, path: str, token: str | None):
    """POST dengan cookie refresh eksplisit (atau tanpa cookie sama sekali)."""
    c.cookies.clear()
    headers = {"Cookie": f"{COOKIE}={token}"} if token else {}
    return await c.post(f"{BASE}{path}", headers=headers)


async def _device_doc(did: str) -> dict:
    return await collections.raw(DEVICES).find_one({"id": did}, {"_id": 0})


def _set_cookie(resp) -> list[str]:
    raw = [h for h in resp.headers.get_list("set-cookie") if h.startswith(f"{COOKIE}=")]
    assert len(raw) == 1, resp.headers.get_list("set-cookie")
    return [p.strip().lower() for p in raw[0].split(";")]


async def _otp_request(c, phone: str):
    return await c.post(f"{BASE}/auth/otp/request", json={"phone": phone})


def _problem(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == code


def _unauth(resp) -> None:
    _problem(resp, 401, "unauthenticated")
    assert resp.headers["www-authenticate"] == "Bearer"


# --- OTP request -----------------------------------------------------------------------------------


async def test_otp_request_uniform_for_unknown_phone(rc, staff, monkeypatch):
    import portal_otp
    import rate_limit

    known, _ = await _new_login()
    unknown = _phone()
    pu_before = await db.portal_users.count_documents({"org_id": ORG})
    otp_before = await db.portal_otps.count_documents({})
    a, b = await _otp_request(rc, known), await _otp_request(rc, unknown)
    assert a.status_code == b.status_code == 200
    ja, jb = a.json(), b.json()
    assert set(ja) == set(jb) == {"sent", "masked", "dev_code", "message"}
    assert ja["dev_code"] and jb["dev_code"] is None  # dev: WA simulasi + jalan pintas demo
    same = {k: v for k, v in ja.items() if k not in ("masked", "dev_code")}
    assert same == {k: v for k, v in jb.items() if k not in ("masked", "dev_code")}
    assert same == {"sent": True, "message": MSG}
    assert jb["masked"] == crypto.mask_phone(unknown) and unknown not in b.text
    assert await db.portal_users.count_documents({"org_id": ORG}) == pu_before
    assert await db.portal_otps.count_documents({}) == otp_before + 1
    assert await db.portal_users.count_documents({"phone": unknown}) == 0

    # Produksi, WA resmi live: kode terbit di latar (setelah respons) hanya untuk nomor terdaftar.
    sent: list[str] = []

    async def _no(org_id, cfg=None):
        return False

    async def _yes(org_id, cfg=None):
        return True

    async def fake_send(pu, code):
        sent.append(pu["id"])

    monkeypatch.setenv("ENV", "production")
    monkeypatch.setattr(portal_otp, "wa_simulated", _no)
    monkeypatch.setattr(portal_otp, "otp_deliverable", _yes)
    monkeypatch.setattr(portal_otp, "send_otp", fake_send)
    rate_limit.reset_all()
    a, b = await _otp_request(rc, known), await _otp_request(rc, unknown)
    ja, jb = a.json(), b.json()
    assert ja["dev_code"] is None and jb["dev_code"] is None
    assert {k: v for k, v in ja.items() if k != "masked"} == {k: v for k, v in jb.items() if k != "masked"}
    assert len(sent) == 1
    assert await db.portal_otps.count_documents({}) == otp_before + 1  # dokumen OTP nomor terdaftar diganti
    assert await db.portal_users.count_documents({"org_id": ORG}) == pu_before


async def test_otp_request_rate_limited_and_validated(rc, staff):
    phone, _ = await _new_login()
    assert (await _otp_request(rc, phone)).status_code == 200
    r = await _otp_request(rc, phone)
    _problem(r, 429, "rate_limited")
    assert int(r.headers["retry-after"]) >= 1
    _problem(await _otp_request(rc, "abc"), 422, "invalid_request")


# --- login -----------------------------------------------------------------------------------------


async def test_login_with_staff_code_creates_device(rc, staff, monkeypatch):
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    phone, ref = await _new_login("Budi Uji")
    device_id = secrets.token_hex(16)
    r = await _verify(rc, phone, await _code(staff, ref), _device(device_id))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"access_token", "expires_in", "profile"}
    assert body["expires_in"] == 900
    assert body["profile"] == {"name": "Budi Uji", "phone_masked": crypto.mask_phone(phone)}
    attrs = _set_cookie(r)
    assert {"httponly", "samesite=strict", f"path={COOKIE_PATH}", "max-age=2592000"} <= set(attrs)
    assert "secure" not in attrs
    refresh = r.cookies.get(COOKIE)
    claims = tokens.decode_access(body["access_token"])
    assert claims.sub == ref.portal_user_id and claims.org_id == ORG
    dev = await _device_doc(claims.did)
    assert dev["status"] == "active" and dev["device_id"] == device_id
    assert dev["portal_user_id"] == ref.portal_user_id and dev["platform"] == "web"
    assert dev["refresh_hash"] == hashlib.sha256(refresh.encode()).hexdigest()
    assert refresh not in str(dev) and refresh.split(".", 1)[0] == claims.did
    idle = dev["idle_expires_at"] - bizdate.now_utc()
    assert timedelta(days=29, hours=23) < idle <= timedelta(days=30)
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(body["access_token"]))).status_code == 200

    monkeypatch.setenv("COOKIE_SECURE", "true")
    r = await _verify(rc, phone, await _code(staff, ref))
    assert r.status_code == 200 and "secure" in _set_cookie(r)


async def test_relogin_same_device_rotates_family(rc, staff):
    s1 = await _session(rc, staff)
    first = await _device_doc(s1.did)
    s2 = await _session(rc, staff, phone=s1.phone, ref=s1.login, device_id=s1.device_id)
    assert s2.did == s1.did and s2.refresh != s1.refresh
    again = await _device_doc(s1.did)
    assert again["refresh_family"] != first["refresh_family"] and again["status"] == "active"
    n = await collections.raw(DEVICES).count_documents({"portal_user_id": s1.login.portal_user_id})
    assert n == 1


async def test_step_up_code_cannot_login(rc, staff):
    phone, ref = await _new_login()
    code = await _code(staff, ref, "step_up", STEP_REASON)
    _problem(await _verify(rc, phone, code), 400, "invalid_code")
    _problem(await _verify(rc, _phone(), "12345678"), 400, "invalid_code")  # nomor tak dikenal: sama


async def test_bast_invited_owner_logs_in_with_staff_code(rc, staff, world):
    org = world.a.org_id
    est_ctx, project_id = await _fresh_estate(org)
    phone = _phone()
    unit_id = await make_bast_unit(org, project_id, phone=phone)
    await he.issue(org, unit_id, "uji", override=True, override_reason="uji login pemilik BAST")
    await _drain(org)
    person = (await repo.scoped(PERSONS, repo.Ctx(org_id=org, actor=SYSTEM)).find({"phone_e164": phone}))[0]
    login = await identity.find_login(org, phone)
    assert login is not None and person["portal_user_id"] == login.portal_user_id
    member = (await repo.scoped(MEMBERS, est_ctx).find({"person_id": person["id"]}))[0]
    ev = await _event(org, f"member.invited:{member['id']}:1")
    assert ev["status"] == "done", ev.get("last_error")
    r = await _verify(rc, phone, await _code(staff, login))
    assert r.status_code == 200, r.text


async def test_bast_owner_invite_login_keeps_buyer_portal_data(rc, staff, world):
    """T10-e: pemilik BAST tanpa baris `portal_users` sebelumnya mendapat login tertaut `customer_id`
    (provisi legacy), sehingga portal pembeli legacy tetap menampilkan unitnya."""
    from portal_security import create_portal_token

    org = world.a.org_id
    _, project_id = await _fresh_estate(org)
    phone = _phone()
    unit_id = await make_bast_unit(org, project_id, phone=phone)
    assert await db.portal_users.count_documents({"org_id": org, "phone": phone}) == 0
    cust = await db.customers.find_one({"org_id": org, "phone": phone}, {"_id": 0})
    await he.issue(org, unit_id, "uji", override=True, override_reason="uji portal pembeli tetap")
    await _drain(org)
    person = (await repo.scoped(PERSONS, repo.Ctx(org_id=org, actor=SYSTEM)).find({"phone_e164": phone}))[0]
    pu = await db.portal_users.find_one({"id": person["portal_user_id"]}, {"_id": 0})
    assert pu["customer_id"] == cust["id"] and pu.get("source") != "estate_invite"
    assert await db.portal_users.count_documents({"org_id": org, "phone": phone}) == 1
    unit = await db.units.find_one({"id": unit_id}, {"_id": 0})
    r = await rc.get("/api/portal/overview", headers=auth(create_portal_token(pu)))
    assert r.status_code == 200, r.text
    assert [d["unit_code"] for d in r.json()["data"]] == [unit["code"]]
    login = await identity.find_login(org, phone)
    assert login is not None and login.portal_user_id == pu["id"]
    assert (await _verify(rc, phone, await _code(staff, login))).status_code == 200


async def test_inactive_login_blocks_invite_login(world):
    from core_utils import new_id

    org = world.a.org_id
    await enable(world.a)
    phone = _phone()
    await db.portal_users.insert_one(
        {"id": new_id(), "org_id": org, "is_active": False, "phone": phone, "name": "Nonaktif",
         "customer_id": None, "lead_id": None}
    )
    with pytest.raises(errors.InvalidRequest) as ei:
        await identity.ensure_login_for_invite(org, phone, "Nonaktif")
    assert ei.value.context["reason"] == "portal_user_inactive"
    est_ctx, project_id = await _fresh_estate(org)
    unit_id = await make_bast_unit(org, project_id, phone=phone)
    await he.issue(org, unit_id, "uji", override=True, override_reason="uji login nonaktif")
    await _drain(org)
    person = (await repo.scoped(PERSONS, repo.Ctx(org_id=org, actor=SYSTEM)).find({"phone_e164": phone}))[0]
    assert person.get("portal_user_id") is None
    member = (await repo.scoped(MEMBERS, est_ctx).find({"person_id": person["id"]}))[0]
    assert (await _event(org, f"member.invited:{member['id']}:1"))["status"] == "done"
    assert await db.portal_users.count_documents({"org_id": org, "phone": phone}) == 1


async def test_ensure_login_for_invite_rejects_bad_phone():
    for bad in ("abc", "+62", "", "+62" + "1" * 20):
        with pytest.raises(errors.InvalidRequest):
            await identity.ensure_login_for_invite(ORG, bad, "Siapa")


async def test_adapter_maps_legacy_methods(staff, monkeypatch):
    _, ref = await _new_login()
    rec = await identity.issue_staff_code(ORG, ref.portal_user_id, staff, "step_up", STEP_REASON)
    res = await identity.otp_verify(ORG, ref.portal_user_id, rec.code, "step_up")
    assert (res.method, res.challenge_id, res.reason) == ("staff_code", rec.id, STEP_REASON)
    assert rec.expires_at.tzinfo is not None and rec.code not in repr(rec)
    master = f"{secrets.randbelow(10**6):06d}"
    monkeypatch.setenv("PORTAL_MASTER_OTP", master)
    res = await identity.otp_verify(ORG, ref.portal_user_id, master, "login")
    assert (res.method, res.challenge_id) == ("otp", None)
    with pytest.raises(errors.InvalidCode):
        await identity.otp_verify(ORG, ref.portal_user_id, master, "step_up")
    with pytest.raises(errors.NotFound):
        await identity.issue_staff_code("org-lain", ref.portal_user_id, staff, "login", None)


# --- token dan perangkat ---------------------------------------------------------------------------


async def test_access_token_dies_with_device(rc, staff):
    s1 = await _session(rc, staff)
    s2 = await _session(rc, staff, phone=s1.phone, ref=s1.login)
    assert s1.did != s2.did
    lst = await rc.get(f"{BASE}/me/devices", headers=auth(s2.access))
    items = lst.json()["items"]
    assert {d["id"] for d in items} == {s1.did, s2.did}
    assert [d["current"] for d in items if d["id"] == s2.did] == [True]
    assert all(not k.endswith("_hash") and k != "_id" for d in items for k in d)
    r = await rc.delete(f"{BASE}/me/devices/{s1.did}", headers=auth(s2.access))
    assert r.status_code == 204, r.text
    _unauth(await rc.get(f"{BASE}/me/devices", headers=auth(s1.access)))
    dev = await _device_doc(s1.did)
    assert dev["status"] == "revoked" and dev["revoked_by"] == "self"
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(s2.access))).status_code == 200


async def test_foreign_device_404(rc, staff):
    mine = await _session(rc, staff)
    other = await _session(rc, staff)
    for did in (other.did, "perangkat-tidak-ada"):
        _problem(await rc.delete(f"{BASE}/me/devices/{did}", headers=auth(mine.access)), 404, "not_found")
    assert (await _device_doc(other.did))["status"] == "active"


async def test_refresh_rotates_and_reuse_revokes(rc, staff):
    s = await _session(rc, staff)
    r1 = await _cookie_post(rc, "/auth/refresh", s.refresh)
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert set(body) == {"access_token", "expires_in", "profile"} and body["expires_in"] == 900
    new = r1.cookies.get(COOKIE)
    assert new and new != s.refresh and "httponly" in _set_cookie(r1)
    assert tokens.decode_access(body["access_token"]).did == s.did
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(body["access_token"]))).status_code == 200

    _unauth(await _cookie_post(rc, "/auth/refresh", s.refresh))  # pakai ulang
    dev = await _device_doc(s.did)
    assert dev["status"] == "revoked" and dev["revoked_by"] == "refresh_reuse"
    _unauth(await _cookie_post(rc, "/auth/refresh", new))
    _unauth(await rc.get(f"{BASE}/me/devices", headers=auth(body["access_token"])))


async def test_parallel_refresh_one_wins(rc, staff):
    s = await _session(rc, staff)

    async def one():
        async with httpx.AsyncClient(transport=rc._transport, base_url="http://test") as c:
            return await _cookie_post(c, "/auth/refresh", s.refresh)

    rs = await asyncio.gather(*[one() for _ in range(5)])
    assert sorted(r.status_code for r in rs) == [200, 401, 401, 401, 401]
    dev = await _device_doc(s.did)
    assert dev["status"] == "revoked" and dev["revoked_by"] == "refresh_reuse"


async def test_idle_expired_device_refused(rc, staff):
    s = await _session(rc, staff)
    past = bizdate.now_utc() - timedelta(seconds=1)
    await collections.raw(DEVICES).update_one({"id": s.did}, {"$set": {"idle_expires_at": past}})
    _unauth(await rc.get(f"{BASE}/me/devices", headers=auth(s.access)))
    _unauth(await _cookie_post(rc, "/auth/refresh", s.refresh))
    assert (await _device_doc(s.did))["refresh_hash"] == hashlib.sha256(s.refresh.encode()).hexdigest()


async def test_logout_revokes_and_clears_cookie(rc, staff):
    s = await _session(rc, staff)
    _unauth(await _cookie_post(rc, "/auth/logout", None))
    r = await _cookie_post(rc, "/auth/logout", s.refresh)
    assert r.status_code == 204, r.text
    attrs = _set_cookie(r)
    assert "max-age=0" in attrs and f"path={COOKIE_PATH}" in attrs
    dev = await _device_doc(s.did)
    assert dev["status"] == "revoked" and dev["revoked_by"] == "logout"
    _unauth(await _cookie_post(rc, "/auth/refresh", s.refresh))
    assert (await _cookie_post(rc, "/auth/logout", "sampah.tidak-sah")).status_code == 204
    assert (await _cookie_post(rc, "/auth/logout", s.refresh)).status_code == 204  # sudah dicabut


async def test_portal_token_rejected_and_vice_versa(rc, staff):
    from portal_security import create_portal_token

    s = await _session(rc, staff)
    pu = await db.portal_users.find_one({"id": s.login.portal_user_id}, {"_id": 0})
    _unauth(await rc.get(f"{BASE}/me/devices", headers=auth(create_portal_token(pu))))
    r = await rc.get("/api/portal/me", headers=auth(s.access))
    assert r.status_code == 401
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(s.access))).status_code == 200


async def test_invite_only_login_sees_no_buyer_data_in_portal(rc):
    from portal_security import create_portal_token

    phone, ref = await _new_login("Hanya Undangan")
    pu = await db.portal_users.find_one({"id": ref.portal_user_id}, {"_id": 0})
    assert pu["source"] == "estate_invite" and pu["customer_id"] is None and pu["lead_id"] is None
    counts = (await db.customers.count_documents({}), await db.portal_users.count_documents({}))
    h = auth(create_portal_token(pu))
    r = await rc.get("/api/portal/overview", headers=h)
    assert r.status_code == 200 and r.json()["data"] == []
    for path in ("/api/portal/me", "/api/portal/payments", "/api/portal/documents"):
        assert (await rc.get(path, headers=h)).status_code == 200, path
    assert (await db.customers.count_documents({}), await db.portal_users.count_documents({})) == counts
    assert phone not in r.text


# --- step-up ---------------------------------------------------------------------------------------


async def test_step_up_with_staff_code_sets_window(rc, staff):
    s = await _session(rc, staff)
    rec = await identity.issue_staff_code(ORG, s.login.portal_user_id, staff, "step_up", STEP_REASON)
    r = await rc.post(f"{BASE}/auth/step-up/verify", json={"code": rec.code}, headers=auth(s.access))
    assert r.status_code == 200, r.text
    until = datetime.fromisoformat(r.json()["step_up_until"])
    assert abs((until - bizdate.now_utc()) - timedelta(seconds=300)) < timedelta(seconds=10)
    dev = await _device_doc(s.did)
    assert dev["step_up_method"] == "staff_code" and dev["step_up_ref"] == rec.id
    ev = await _event(ORG, f"step_up:{rec.id}")
    assert ev["topic"] == "step_up.staff_code_used"
    assert ev["payload"] == {"portal_user_id": s.login.portal_user_id, "reason": STEP_REASON}


async def test_step_up_with_otp(rc, staff):
    s = await _session(rc, staff)
    r = await rc.post(f"{BASE}/auth/step-up/request", headers=auth(s.access))
    assert r.status_code == 200, r.text
    code = r.json()["dev_code"]
    assert r.json()["sent"] is True and code
    r = await rc.post(f"{BASE}/auth/step-up/verify", json={"code": code}, headers=auth(s.access))
    assert r.status_code == 200, r.text
    dev = await _device_doc(s.did)
    assert dev["step_up_method"] == "otp" and dev["step_up_ref"] is None


async def test_step_up_login_code_refused(rc, staff):
    s = await _session(rc, staff)
    code = await _code(staff, s.login)
    r = await rc.post(f"{BASE}/auth/step-up/verify", json={"code": code}, headers=auth(s.access))
    _problem(r, 400, "invalid_code")
    assert (await _device_doc(s.did))["step_up_at"] is None


async def test_require_step_up_window():
    from estate.api import deps_resident

    login = identity.LoginRef("pu-1", ORG, "Uji", "+6285700000000")
    now = bizdate.now_utc()

    def p(at, method="otp"):
        return deps_resident.ResidentPrincipal(ORG, "pu-1", "d-1", login, at, method if at else None)

    for bad in (None, now - timedelta(seconds=301)):
        with pytest.raises(errors.StepUpRequired):
            deps_resident.require_step_up(p(bad))
    assert deps_resident.require_step_up(p(now - timedelta(seconds=290))).device_doc_id == "d-1"


async def test_resident_idempotency_folds_path():
    from estate.api import deps, deps_resident
    from starlette.requests import Request

    body = b'{"a": 1}'

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {"type": "http", "method": "POST", "path": "/api/resident/v1/x/1", "headers": [
        (b"idempotency-key", b"kunci-uji-123")], "query_string": b""}
    login = identity.LoginRef("pu-9", ORG, None, None)
    principal = deps_resident.ResidentPrincipal(ORG, "pu-9", "d-9", login, None, None)
    dep = deps_resident.require_resident_idempotency("resident.v1.uji")
    assert dep._pd_idempotency is True
    idem = await dep(Request(scope, receive), principal)
    assert (idem.org_id, idem.actor_key, idem.route, idem.key) == (
        ORG, "resident:pu-9", "resident.v1.uji", "kunci-uji-123")
    assert idem.body_hash == deps._request_hash("/api/resident/v1/x/1", body)


# --- konfigurasi -----------------------------------------------------------------------------------


async def test_missing_app_token_secret_503(rc, staff, world, monkeypatch):
    phone, ref = await _new_login()
    code = await _code(staff, ref)
    monkeypatch.setenv("APP_TOKEN_SECRET", "terlalu-pendek")
    _problem(await _verify(rc, phone, code), 503, "config_missing")
    _problem(await rc.get(f"{BASE}/me/devices", headers=auth(world.a.residents[0].access_token)), 503,
             "config_missing")
    assert (await rc.get("/api/health")).status_code == 200
    monkeypatch.delenv("APP_TOKEN_SECRET")
    _problem(await _verify(rc, phone, code), 503, "config_missing")
    monkeypatch.undo()
    assert (await _verify(rc, phone, code)).status_code == 200  # kode belum terpakai saat 503


async def test_app_config_demo_allowed_matrix(client, monkeypatch):
    cases = [
        ("true", "demo.contoh.id", True),
        ("true", "trial.contoh.id:8443", True),
        ("true", "app.contoh.id", False),
        ("true", "localhost:3000", True),
        ("true", "127.0.0.1", True),
        ("true", "contoh-demo.id", False),
        ("false", "localhost", False),
        ("false", "demo.contoh.id", False),
    ]
    for flag, host, want in cases:
        monkeypatch.setenv("DEMO_MODE", flag)
        r = await client.get(f"{BASE}/app-config", headers={"host": host})
        assert r.status_code == 200, r.text
        assert r.json()["demo_allowed"] is want, (flag, host)
    body = r.json()
    assert set(body) == {"demo_allowed", "estate_enabled", "api_version", "estate"}
    assert body["api_version"] == "v1"


async def test_app_config_estate_only_when_single_active(client, world):
    from estate.identity.models import ESTATES, EscalationContact
    from platform_data import transitions

    org = f"org-cfg-{secrets.token_hex(4)}"
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    assert await queries.app_config_estate(org) is None

    def contact(i: str, phone: str, kind: str, order: int) -> EscalationContact:
        return EscalationContact(id=i, name=f"Kontak {i}", phone_e164=phone, kind=kind, order=order)

    contacts = [
        contact("b", "+628111111112", "estate_emergency", 2),
        contact("a", "+628111111111", "estate_emergency", 1),
        contact("m", "+628111111113", "on_call_manager", 0),
    ]

    async def make(code: str, active: bool) -> None:
        r = repo.scoped(ESTATES, ctx)
        data = Estate(project_id=f"p-{code}", code=code, name=f"Kawasan {code}", kind="perumahan",
                      escalation_contacts=contacts)

        async def go(s):
            est = await r.insert(data, session=s)
            if active:
                await transitions.transition(r, est["id"], field="status", from_states=["setup"],
                                             to_state="active", expected_version=est["version"], session=s)

        await tx.run_in_transaction(go)

    await make("CFG-A", True)
    await make("CFG-S", False)
    want = {"name": "Kawasan CFG-A", "emergency_numbers": ["+628111111111", "+628111111112"]}
    assert await queries.app_config_estate(org) == want
    await make("CFG-B", True)
    assert await queries.app_config_estate(org) is None
    await enable(world.a)
    r = (await client.get(f"{BASE}/app-config")).json()
    assert r["estate_enabled"] is True and r["estate"] == await queries.app_config_estate(ORG)


async def test_estate_disabled_routes_503_app_config_200(rc, staff, world):
    s = await _session(rc, staff)
    await flags.disable(world.a.org_id, STAFF)
    try:
        r = await rc.get(f"{BASE}/app-config")
        assert r.status_code == 200 and r.json()["estate_enabled"] is False and r.json()["estate"] is None
        _problem(await _otp_request(rc, s.phone), 503, "estate_disabled")
        _problem(await _verify(rc, s.phone, "12345678"), 503, "estate_disabled")
        _problem(await _cookie_post(rc, "/auth/refresh", s.refresh), 503, "estate_disabled")
        h = auth(s.access)
        _problem(await rc.get(f"{BASE}/me/devices", headers=h), 503, "estate_disabled")
        _problem(await rc.post(f"{BASE}/auth/step-up/request", headers=h), 503, "estate_disabled")
        _problem(await rc.delete(f"{BASE}/me/devices/{s.did}", headers=h), 503, "estate_disabled")
    finally:
        await enable(world.a)
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(s.access))).status_code == 200


# --- dunia uji -------------------------------------------------------------------------------------


async def test_world_residents_have_sessions(rc, world):
    await enable(world.a)
    await enable(world.b)
    assert len(world.a.residents) == 2 and len(world.b.residents) == 1
    assert [x.household_id for x in world.a.residents] == world.a.household_ids[:2]
    for org in (world.a, world.b):
        for res in org.residents:
            r = await rc.get(f"{BASE}/me/devices", headers=auth(res.token))
            assert r.status_code == 200, r.text
            assert res.device_doc_id in {d["id"] for d in r.json()["items"]}
            assert tokens.decode_access(res.token).org_id == org.org_id


# --- token murni -----------------------------------------------------------------------------------


def test_access_token_is_strict_hs256(monkeypatch):
    import base64
    import json

    import jwt

    secret = secrets.token_urlsafe(48)  # 64 karakter: cukup juga untuk HS512 di kasus tolak
    monkeypatch.setenv("APP_TOKEN_SECRET", secret)
    now = bizdate.now_utc()
    t = tokens.mint_access(org_id="o1", portal_user_id="u1", device_doc_id="d1", now=now)
    c = tokens.decode_access(t)
    assert (c.sub, c.org_id, c.did, c.exp) == ("u1", "o1", "d1", int(now.timestamp()) + 900)
    claims = jwt.decode(t, secret, algorithms=["HS256"])  # standar: PyJWT membacanya
    assert claims["type"] == "resident_app" and claims["exp"] - claims["iat"] == tokens.ACCESS_TTL_SECONDS
    ok = {"sub": "u2", "org_id": "o1", "did": "d2", "type": "resident_app", "exp": claims["exp"]}
    assert tokens.decode_access(jwt.encode(ok, secret, algorithm="HS256")).sub == "u2"

    def b64(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    head, payload, sig = t.split(".")
    bad = [
        f"{b64({'alg': 'none', 'typ': 'JWT'})}.{payload}.",
        f"{b64({'alg': 'none'})}.{payload}.{sig}",
        f"{b64({'alg': 'HS256', 'crit': ['x']})}.{payload}.{sig}",
        f"{head}.{b64({**claims, 'sub': 'penyusup'})}.{sig}",
        jwt.encode({**ok, "type": "portal"}, secret, algorithm="HS256"),
        jwt.encode({**ok, "exp": int(now.timestamp()) - 1}, secret, algorithm="HS256"),
        jwt.encode({**ok, "sub": ""}, secret, algorithm="HS256"),
        jwt.encode(ok, secret, algorithm="HS512"),
        jwt.encode(ok, secrets.token_urlsafe(40), algorithm="HS256"),
        "bukan.token",
        "",
        "a.b.c.d",
        t + "x" * 5000,
    ]
    for b in bad:
        with pytest.raises(errors.Unauthenticated):
            tokens.decode_access(b)
    monkeypatch.setenv("APP_TOKEN_SECRET", "x" * 31)
    for fn in (lambda: tokens.decode_access(t), lambda: tokens.mint_access(
            org_id="o", portal_user_id="u", device_doc_id="d", now=now)):
        with pytest.raises(errors.ConfigMissing):
            fn()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _crafted_tokens(secret: str, genuine: str) -> list[str]:
    """T10-c: header bersarang (RecursionError di Python 3.11), klaim bersarang bertanda tangan sah, header
    non-kanonik dengan HMAC sah, dan setiap karakter akhir tanda tangan alternatif (kelenturan base64)."""
    import jwt

    def signed(head: str, body: str) -> str:
        si = f"{head}.{body}"
        return f"{si}.{_b64(hmac.new(secret.encode(), si.encode(), hashlib.sha256).digest())}"

    head, body, sig = genuine.split(".")
    nested = ("[" * 1400 + "]" * 1400).encode()
    claims = jwt.decode(genuine, secret, algorithms=["HS256"])
    out = [
        f"{_b64(nested)}.eyJhIjoxfQ.{'A' * 43}",
        signed(head, _b64(nested)),
        signed(_b64(b'{"typ":"JWT","alg":"HS256"}'), body),
        signed(_b64(b'{"alg": "HS256", "typ": "JWT"}'), body),
        signed(head + "=", body),
        jwt.encode(claims, secret, algorithm="HS256", headers={"kid": "k1"}),
    ]
    assert all(len(t) <= 4096 for t in out[:2])  # sampai ke parse JSON di implementasi lama
    alphabet = string.ascii_letters + string.digits + "-_"
    return out + [f"{head}.{body}.{sig[:-1]}{c}" for c in alphabet if c != sig[-1]]


def test_crafted_tokens_rejected_without_parsing_header(monkeypatch):
    secret = secrets.token_urlsafe(48)
    monkeypatch.setenv("APP_TOKEN_SECRET", secret)
    genuine = tokens.mint_access(org_id="o1", portal_user_id="u1", device_doc_id="d1", now=bizdate.now_utc())
    assert genuine.split(".")[0] == _b64(b'{"alg":"HS256","typ":"JWT"}')
    assert tokens.decode_access(genuine).sub == "u1"
    for t in _crafted_tokens(secret, genuine):
        with pytest.raises(errors.Unauthenticated):
            tokens.decode_access(t)


async def test_crafted_tokens_401_on_resident_route(rc, staff):
    s = await _session(rc, staff)
    assert (await rc.get(f"{BASE}/me/devices", headers=auth(s.access))).status_code == 200
    for t in _crafted_tokens(os.environ["APP_TOKEN_SECRET"], s.access):
        _unauth(await rc.get(f"{BASE}/me/devices", headers=auth(t)))


def test_refresh_token_format():
    token, digest = tokens.new_refresh("2f1c-uji")
    did, rest = token.split(".", 1)
    assert did == "2f1c-uji" and len(rest) >= 43
    assert digest == hashlib.sha256(token.encode()).hexdigest() == tokens.refresh_hash(token)
    assert tokens.split_refresh(token) == ("2f1c-uji", rest)
    assert tokens.new_refresh("2f1c-uji")[0] != token
    bad_tokens = ("", "tanpa-titik", ".rahasia", "id.", "a.b.c", "id." + "x" * 500, "id spasi.abc", None)
    for bad in bad_tokens:
        assert tokens.split_refresh(bad) is None


async def test_service_never_stores_plain_refresh(world):
    _, ref = await _new_login()
    out = await auth_service.login(ORG, ref, auth_service.DeviceIn(**_device()))
    dev = await _device_doc(out.device_doc_id)
    assert out.refresh_token not in str(dev) and out.expires_in == 900
    assert out.login == ref


# --- pembantu dunia BAST ---------------------------------------------------------------------------


async def _fresh_estate(org: str) -> tuple[repo.Ctx, str]:
    """Kawasan baru (cakupan proyek utuh) di org A, agar BAST uji tidak mengubah kawasan dunia."""
    import indexes
    from core_utils import new_id

    assert await indexes.ensure_handover_issued_unique()
    project_id, tag = new_id(), secrets.token_hex(3).upper()
    await db.projects.insert_one({"id": project_id, "org_id": org, "name": f"P {tag}", "code": f"R{tag}"})
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    data = Estate(project_id=project_id, code=f"RA-{tag}", name="Kawasan Auth", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, est["id"], None, session=s))
    return repo.Ctx(org_id=org, actor=SYSTEM, estate_id=est["id"]), project_id


async def _drain(org: str) -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[org]) == 0:
            return


async def _event(org: str, dedup: str) -> dict | None:
    return await collections.raw(specs.OUTBOX_EVENTS).find_one(
        {"dedup_key": outbox.stored_dedup_key(org, dedup)}, {"_id": 0}
    )
