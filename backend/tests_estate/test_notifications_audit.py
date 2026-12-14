"""Notifikasi warga, log akses, dan kode masuk dari pengelola (Task 12, DD-31)."""

from __future__ import annotations

import json
import re
import secrets
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import handover_engine as he
import httpx
import pymongo.errors
import pytest
import pytest_asyncio
from db import ORG_ID as ORG
from db import db
from estate.adapters import identity
from estate.adapters.staff_auth import StaffUser
from estate.communication import service as communication
from estate.communication.models import NOTIFICATIONS
from estate.compliance import service as compliance
from estate.compliance.models import ACCESS_AUDIT
from estate.identity import member_service, service, setup_service, tokens
from estate.identity.household_models import HOUSEHOLDS, MEMBERS, PERSONS, HouseholdMember, Invite, Person
from estate.identity.models import Estate
from estate_world import make_bast_unit
from helpers import SYSTEM, auth, enable, key, owner_user
from platform_data import bizdate, collections, crypto, errors, outbox, registry, repo, specs, tx
from platform_data.schema import ActorRef

pytestmark = pytest.mark.usefixtures("schema")

BASE = "/api/resident/v1"
MGR = "/api/manager/v1"
STEP_REASON = "verifikasi ubah anggota rumah"
CONSENT = {"consent": {"text_version": member_service.CONSENT_TEXT_VERSION}}
STAFF_ACTOR = {"type": "staff"}


@pytest.fixture(autouse=True)
def _limits():
    import rate_limit

    rate_limit.reset_all()
    yield
    rate_limit.reset_all()


@pytest_asyncio.fixture
async def rc(app):
    """Klien segar per uji: cookie refresh tidak masuk jar klien sesi."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def staff(world) -> StaffUser:
    await enable(world.a)
    u = await owner_user(world.a)
    return StaffUser(user_id=u["id"], org_id=u["org_id"], roles=frozenset({u["role"]}), raw=u)


# --- pembantu ------------------------------------------------------------------------------------


def _phone() -> str:
    return f"+62878{secrets.randbelow(10**8):08d}"


def _h(token: str, idem: str | None = None) -> dict:
    return {**auth(token), "Idempotency-Key": idem or key()}


def _problem(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == code


def _puid(token: str) -> str:
    return tokens.decode_access(token).sub


async def _drain() -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[ORG]) == 0:
            return


async def _login(c, staff: StaffUser, phone: str) -> str:
    ref = await identity.find_login(ORG, phone)
    assert ref is not None, "nomor ini harus sudah punya login"
    code = (await identity.issue_staff_code(ORG, ref.portal_user_id, staff, "login", None)).code
    return await _verify(c, phone, code)


async def _verify(c, phone: str, code: str) -> str:
    dev = {"device_id": secrets.token_hex(16), "platform": "web", "name": "Peramban Uji"}
    r = await c.post(f"{BASE}/auth/otp/verify", json={"phone": phone, "code": code, "device": dev})
    assert r.status_code == 200, r.text
    c.cookies.clear()
    return r.json()["access_token"]


async def _step_up_otp(c, token: str) -> None:
    r = await c.post(f"{BASE}/auth/step-up/request", headers=auth(token))
    assert r.status_code == 200 and r.json()["dev_code"], r.text
    r = await c.post(f"{BASE}/auth/step-up/verify", json={"code": r.json()["dev_code"]}, headers=auth(token))
    assert r.status_code == 200, r.text


async def _step_up_staff(c, staff: StaffUser, token: str, reason: str = STEP_REASON) -> str:
    rec = await identity.issue_staff_code(ORG, _puid(token), staff, "step_up", reason)
    r = await c.post(f"{BASE}/auth/step-up/verify", json={"code": rec.code}, headers=auth(token))
    assert r.status_code == 200, r.text
    return rec.id


@dataclass
class Home:
    ectx: repo.Ctx
    hid: str
    owner_mid: str
    owner_phone: str
    token: str  # pemilik


async def _home(c, staff: StaffUser, *, step_up: bool = True) -> Home:
    """Kawasan baru + BAST live; pemilik login, menerima (rumah tangga `active`), dan step-up lewat OTP
    (bukan kode staf: uji menghitung notifikasi step-up)."""
    import indexes
    from core_utils import new_id

    assert await indexes.ensure_handover_issued_unique()
    project_id, tag = new_id(), secrets.token_hex(3).upper()
    await db.projects.insert_one({"id": project_id, "org_id": ORG, "name": f"P {tag}", "code": f"N{tag}"})
    ctx = repo.Ctx(org_id=ORG, actor=SYSTEM)
    data = Estate(project_id=project_id, code=f"NT-{tag}", name="Kawasan Notifikasi", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, est["id"], None, session=s))
    ectx = replace(ctx, estate_id=est["id"])
    phone = _phone()
    unit_id = await make_bast_unit(ORG, project_id, phone=phone)
    await he.issue(ORG, unit_id, "uji", override=True, override_reason="uji notifikasi warga")
    await _drain()
    (hh,) = await repo.scoped(HOUSEHOLDS, ectx).find()
    (owner,) = await repo.scoped(MEMBERS, ectx).find({"household_id": hh["id"]})
    token = await _login(c, staff, phone)
    r = await c.post(f"{BASE}/invitations/{owner['id']}/accept", json=CONSENT, headers=_h(token))
    assert r.status_code == 200, r.text
    if step_up:
        await _step_up_otp(c, token)
    return Home(ectx, hh["id"], owner["id"], phone, token)


async def _invite(c, home: Home, **over):
    body = {"full_name": "Anggota Uji", "phone": _phone(), "role": "adult_member", "resides": True, **over}
    return await c.post(f"{BASE}/households/{home.hid}/members", json=body, headers=_h(home.token))


async def _join(c, staff: StaffUser, home: Home, **over) -> tuple[str, str]:
    """Undang, login, terima: (token anggota, id anggota)."""
    phone = _phone()
    r = await _invite(c, home, phone=phone, **over)
    assert r.status_code == 201, r.text
    token = await _login(c, staff, phone)
    acc = await c.post(f"{BASE}/invitations/{r.json()['id']}/accept", json=CONSENT, headers=_h(token))
    assert acc.status_code == 200, acc.text
    return token, r.json()["id"]


async def _suspend(c, world, home: Home) -> None:
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    body = {"reason": "penangguhan uji notifikasi", "version": hh["version"]}
    r = await c.post(f"{MGR}/households/{home.hid}/suspend", json=body, headers=_h(world.a.owner_token))
    assert r.status_code == 200, r.text


async def _event(dedup_key: str) -> dict:
    ev = await collections.raw(specs.OUTBOX_EVENTS).find_one(
        {"dedup_key": outbox.stored_dedup_key(ORG, dedup_key)}, {"_id": 0}
    )
    assert ev is not None, dedup_key
    return ev


async def _notices(**flt) -> list[dict]:
    rows = collections.raw(NOTIFICATIONS).find({"org_id": ORG, **flt}, {"_id": 0})
    return await rows.to_list(length=None)


async def _of_event(event_id: str) -> list[dict]:
    return await _notices(dedup_key={"$regex": f"^{re.escape(event_id)}:"})


async def _audits(target_id: str) -> list[dict]:
    rows = collections.raw(ACCESS_AUDIT).find({"org_id": ORG, "target.id": target_id}, {"_id": 0})
    return await rows.to_list(length=None)


async def _codes(portal_user_id: str) -> int:
    return await db.portal_login_codes.count_documents({"portal_user_id": portal_user_id})


async def _login_code(c, token: str, home: Home, mid: str, body: dict, idem: str | None = None):
    url = f"{MGR}/households/{home.hid}/members/{mid}/login-code"
    return await c.post(url, json=body, headers=_h(token, idem))


async def _owner_staff_id(world) -> str:
    u = await db.users.find_one({"org_id": world.a.org_id, "email": "owner@sipro.co.id"}, {"_id": 0, "id": 1})
    return u["id"]


async def _member_doc(home: Home, person: Person, *, role: str = "adult_member") -> str:
    """Orang baru (tanpa login tertaut) + anggota `invited` di rumah `home`, ditulis langsung lewat repo."""
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)

    async def fn(s):
        p = await repo.scoped(PERSONS, replace(home.ectx, estate_id=None)).insert(person, session=s)
        invite = Invite(
            status="pending",
            name=person.full_name,
            expires_at=bizdate.now_utc() + timedelta(hours=72),
            invited_by=SYSTEM,
        )
        m = HouseholdMember(
            household_id=hh["id"],
            unit_id=hh["unit_id"],
            person_id=p["id"],
            role=role,
            resides=True,
            status="invited",
            invite=invite,
        )
        return (await repo.scoped(MEMBERS, home.ectx).insert(m, session=s))["id"]

    return await tx.run_in_transaction(fn)


# --- notifikasi step-up (DD-31) ------------------------------------------------------------------


async def test_step_up_staff_code_notifies_all_owners(rc, staff):
    home = await _home(rc, staff)
    co_token, _ = await _join(rc, staff, home, role="co_owner", full_name="Wakil Pemilik")
    ad_token, _ = await _join(rc, staff, home, role="adult_member", full_name="Adik Dewasa")
    assert (await _invite(rc, home, role="co_owner")).status_code == 201  # `invited`, belum menerima
    await _drain()
    challenge = await _step_up_staff(rc, staff, ad_token)
    ev = await _event(f"step_up:{challenge}")
    await _drain()
    rows = await _of_event(ev["id"])
    assert sorted(r["portal_user_id"] for r in rows) == sorted([_puid(home.token), _puid(co_token)])
    for r in rows:
        assert (r["kind"], r["title"]) == ("step_up_notice", "Verifikasi akun dengan kode dari pengelola")
        assert "Adik Dewasa" in r["body"] and STEP_REASON in r["body"]
        assert r["household_id"] == home.hid and r["ref"] == {"type": "household", "id": home.hid}
        assert r["dedup_key"] == f"{ev['id']}:{r['portal_user_id']}" and r["read_at"] is None
        assert timedelta(days=179) < r["purge_after"] - r["created_at"] <= timedelta(days=180)
    items = (await rc.get(f"{BASE}/me/notifications", headers=auth(co_token))).json()["items"]
    assert [i["kind"] for i in items if "Adik Dewasa" in i["body"]] == ["step_up_notice"]
    mine = (await rc.get(f"{BASE}/me/notifications", headers=auth(ad_token))).json()["items"]
    assert [i for i in mine if i["kind"] == "step_up_notice"] == []


async def test_step_up_notice_reaches_suspended_household(rc, staff, world):
    """T12-b: pemilik rumah tangga `suspended` tetap mendapat pemberitahuan keamanan."""
    home = await _home(rc, staff)
    ad_token, _ = await _join(rc, staff, home, full_name="Penghuni Ditangguhkan")
    await _suspend(rc, world, home)
    challenge = await _step_up_staff(rc, staff, ad_token)
    ev = await _event(f"step_up:{challenge}")
    await _drain()
    assert [r["portal_user_id"] for r in await _of_event(ev["id"])] == [_puid(home.token)]


async def test_step_up_notice_skips_owner_outside_window(rc, staff):
    """T12-b: `co_owner` yang masih `active` tetapi `valid_until` sudah lewat (penyapu belum jalan) tidak
    menerima pemberitahuan."""
    home = await _home(rc, staff)
    _, co_mid = await _join(rc, staff, home, role="co_owner", full_name="Wakil Kedaluwarsa")
    ad_token, _ = await _join(rc, staff, home, full_name="Penghuni Biasa")
    members = repo.scoped(MEMBERS, home.ectx)
    yesterday = (datetime.fromisoformat(bizdate.local_date(bizdate.now_utc())) - timedelta(days=1)).date()

    async def expire(s):
        m = await members.get(co_mid, session=s)
        fields = {"valid_from": "2020-01-01", "valid_until": yesterday.isoformat()}
        await members.patch(co_mid, fields, expected_version=m["version"], session=s)

    await tx.run_in_transaction(expire)
    challenge = await _step_up_staff(rc, staff, ad_token)
    ev = await _event(f"step_up:{challenge}")
    await _drain()
    assert [r["portal_user_id"] for r in await _of_event(ev["id"])] == [_puid(home.token)]


async def test_otp_step_up_does_not_notify(rc, staff):
    home = await _home(rc, staff, step_up=False)
    owner = _puid(home.token)
    await _step_up_otp(rc, home.token)
    await _drain()
    flt = {"topic": "step_up.staff_code_used", "payload.portal_user_id": owner}
    assert await collections.raw(specs.OUTBOX_EVENTS).count_documents(flt) == 0
    assert await _notices(portal_user_id=owner, kind="step_up_notice") == []
    await _step_up_staff(rc, staff, home.token)  # kontrol: kode staf memang memberi tahu
    await _drain()
    assert len(await _notices(portal_user_id=owner, kind="step_up_notice")) == 1


# --- kode masuk dari pengelola (R16) -------------------------------------------------------------


async def test_login_code_audited_without_plain_code(rc, staff, world):
    home = await _home(rc, staff, step_up=False)
    body = {"purpose": "login", "reason": "warga ganti perangkat"}
    r = await _login_code(rc, world.a.owner_token, home, home.owner_mid, body)
    assert r.status_code == 200, r.text
    out = r.json()
    code = out["code"]
    assert re.fullmatch(r"\d{8}", code)
    assert (out["ttl_minutes"], out["replayed"]) == (10, False)
    assert out["login_with"] == crypto.mask_phone(home.owner_phone) and home.owner_phone not in r.text
    assert r.headers["cache-control"] == "no-store"
    left = datetime.fromisoformat(out["expires_at"]) - bizdate.now_utc()
    assert timedelta(minutes=9) < left <= timedelta(minutes=10)
    (row,) = await _audits(home.owner_mid)
    assert (row["action"], row["reason"]) == ("staff_login_code", "warga ganti perangkat")
    assert row["target"] == {"type": "household_member", "id": home.owner_mid}
    assert row["actor"] == {**STAFF_ACTOR, "id": await _owner_staff_id(world)}
    assert row["purge_after"] - row["at"] == timedelta(days=730) and row["ip_hash"] is None
    assert await _verify(rc, home.owner_phone, code)  # kode itu benar-benar bisa dipakai masuk
    await _drain()
    scanned = registry.load_all()
    names = {s.name for s in scanned}
    assert {"pd_idempotency_keys", "access_audit_logs", "pd_outbox_events", "resident_notifications"} <= names
    for spec in scanned:
        docs = await collections.raw(spec).find({}, {"_id": 0}).to_list(None)
        assert code not in json.dumps(docs, default=str), f"kode polos tersimpan di {spec.name}"
    for legacy in ("portal_login_codes", "audit_logs"):
        docs = await db[legacy].find({}, {"_id": 0}).to_list(None)
        assert code not in json.dumps(docs, default=str), f"kode polos tersimpan di {legacy}"


async def test_login_code_replay_has_no_code(rc, staff, world):
    home = await _home(rc, staff, step_up=False)
    idem, body = key(), {"purpose": "login"}
    first = await _login_code(rc, world.a.owner_token, home, home.owner_mid, body, idem)
    assert first.status_code == 200, first.text
    owner = _puid(home.token)
    issued = await _codes(owner)
    again = await _login_code(rc, world.a.owner_token, home, home.owner_mid, body, idem)
    assert again.status_code == 200, again.text
    assert again.json() == {"replayed": True, "expires_at": first.json()["expires_at"], "ttl_minutes": 10}
    assert await _codes(owner) == issued  # tanpa kode baru
    (row,) = await _audits(home.owner_mid)
    assert row["reason"] == "login"
    stored = await collections.raw(specs.IDEMPOTENCY_KEYS).find_one({"key": idem}, {"_id": 0})
    assert stored["status"] == "completed" and "code" not in stored["response_body"]
    other = {"purpose": "login", "reason": "badan permintaan lain"}
    _problem(
        await _login_code(rc, world.a.owner_token, home, home.owner_mid, other, idem),
        422,
        "idempotency_key_reused",
    )
    assert await _verify(rc, home.owner_phone, first.json()["code"])  # kode pertama tetap berlaku


async def test_step_up_code_requires_reason(rc, staff, world):
    home = await _home(rc, staff, step_up=False)
    owner = _puid(home.token)
    issued = await _codes(owner)
    for body in (
        {"purpose": "step_up"},
        {"purpose": "step_up", "reason": "pendek"},
        {"purpose": "step_up", "reason": "  spasi   "},
    ):
        _problem(
            await _login_code(rc, world.a.owner_token, home, home.owner_mid, body), 422, "invalid_request"
        )
    assert await _audits(home.owner_mid) == [] and await _codes(owner) == issued
    body = {"purpose": "step_up", "reason": STEP_REASON}
    r = await _login_code(rc, world.a.owner_token, home, home.owner_mid, body)
    assert r.status_code == 200, r.text
    assert [a["reason"] for a in await _audits(home.owner_mid)] == [STEP_REASON]
    # Alur DD-31 utuh: warga memakai kode step-up itu -> pemilik diberi tahu beserta alasannya.
    v = await rc.post(
        f"{BASE}/auth/step-up/verify", json={"code": r.json()["code"]}, headers=auth(home.token)
    )
    assert v.status_code == 200, v.text
    await _drain()
    (notice,) = await _notices(portal_user_id=owner, kind="step_up_notice")
    assert STEP_REASON in notice["body"] and r.json()["code"] not in notice["body"]


async def test_login_code_target_rules(rc, staff, world):
    """T12-a: anggota rumah tangga lain/tidak ada -> 404; status anggota/rumah tangga, anak, dan tanpa
    nomor -> 422 dengan alasan singkat; tanpa audit dan tanpa catatan idempotensi yang tertinggal."""
    home = await _home(rc, staff)
    other = await _home(rc, staff, step_up=False)
    tok = world.a.owner_token
    login = {"purpose": "login"}
    for mid in (other.owner_mid, "anggota-tidak-ada"):
        _problem(await _login_code(rc, tok, home, mid, login), 404, "not_found")
    owner_person = (
        await repo.scoped(PERSONS, replace(home.ectx, estate_id=None)).find({"phone_e164": home.owner_phone})
    )[0]
    minor = Person(
        full_name="Anak Uji", is_minor=True, guardian_person_ids=[owner_person["id"]], phone_e164=_phone()
    )
    no_phone = Person(full_name="Tanpa Nomor")
    cases = [
        (await _member_doc(home, minor, role="minor"), "minor"),
        (await _member_doc(home, no_phone), "no_phone"),
    ]
    _, revoked = await _join(rc, staff, home, full_name="Akan Dicabut")
    m = await repo.scoped(MEMBERS, home.ectx).get(revoked)
    url = f"{BASE}/households/{home.hid}/members/{revoked}"
    assert (await rc.delete(url, params={"version": m["version"]}, headers=_h(home.token))).status_code == 200
    cases.append((revoked, "member_not_open"))
    for mid, why in cases:
        r = await _login_code(rc, tok, home, mid, login)
        _problem(r, 422, "invalid_request")
        assert r.json()["reason"] == why
    await _suspend(rc, world, home)
    r = await _login_code(rc, tok, home, home.owner_mid, login)
    _problem(r, 422, "invalid_request")
    assert r.json()["reason"] == "household_not_open"
    for mid, _ in cases:
        assert await _audits(mid) == []
    assert await _audits(home.owner_mid) == []
    assert (
        await collections.raw(specs.IDEMPOTENCY_KEYS).count_documents(
            {"route": "manager.v1.members.login-code", "status": "in_progress"}
        )
        == 0
    )


async def test_login_code_for_unlinked_invitee_creates_login(rc, staff, world):
    """`persons.portal_user_id` kosong: login dibuat lewat fungsi legacy (R6) sebelum kode terbit."""
    home = await _home(rc, staff, step_up=False)
    phone = _phone()
    mid = await _member_doc(home, Person(full_name="Undangan Tanpa Login", phone_e164=phone))
    assert await identity.find_login(ORG, phone) is None
    r = await _login_code(rc, world.a.owner_token, home, mid, {"purpose": "login"})
    assert r.status_code == 200, r.text
    assert r.json()["login_with"] == crypto.mask_phone(phone)
    assert await identity.find_login(ORG, phone) is not None
    token = await _verify(rc, phone, r.json()["code"])
    items = (await rc.get(f"{BASE}/me/invitations", headers=auth(token))).json()["items"]
    assert [i["id"] for i in items] == [mid]


# --- notifikasi: baca, BOLA, undangan, dedup -----------------------------------------------------


async def _fresh_login(c, staff: StaffUser) -> tuple[str, str]:
    phone = _phone()
    ref = await identity.ensure_login_for_invite(ORG, phone, "Warga Notifikasi")
    return ref.portal_user_id, await _login(c, staff, phone)


async def _put(portal_user_id: str, tag: str) -> str:
    ctx = repo.Ctx(org_id=ORG, actor=SYSTEM)

    async def fn(s):
        ok = await communication.notify(
            ctx,
            portal_user_id=portal_user_id,
            household_id=None,
            kind="household_status",
            title=f"Judul {tag}",
            body=f"Isi {tag}",
            ref={"type": "household", "id": f"h-{tag}"},
            dedup_key=f"uji:{tag}",
            session=s,
        )
        assert ok
        (doc,) = await repo.scoped(NOTIFICATIONS, ctx).find({"dedup_key": f"uji:{tag}"}, session=s)
        return doc["id"]

    return await tx.run_in_transaction(fn)


async def test_notifications_read_and_bola(rc, staff):
    me, token = await _fresh_login(rc, staff)
    other, other_token = await _fresh_login(rc, staff)
    tags = [uuid.uuid4().hex for _ in range(3)]
    mine = [await _put(me, t) for t in tags]
    theirs = await _put(other, uuid.uuid4().hex)
    docs = await _notices(portal_user_id=me)
    expected = [d["id"] for d in sorted(docs, key=lambda d: (d["created_at"], d["id"]), reverse=True)]
    assert sorted(expected) == sorted(mine)
    p1 = await rc.get(f"{BASE}/me/notifications", params={"limit": 2}, headers=auth(token))
    assert p1.status_code == 200, p1.text
    assert [i["id"] for i in p1.json()["items"]] == expected[:2] and p1.json()["next_cursor"]
    p2 = await rc.get(
        f"{BASE}/me/notifications",
        params={"limit": 2, "cursor": p1.json()["next_cursor"]},
        headers=auth(token),
    )
    assert [i["id"] for i in p2.json()["items"]] == expected[2:] and p2.json()["next_cursor"] is None
    item = p1.json()["items"][0]
    assert set(item) == {"id", "kind", "title", "body", "ref", "read_at", "created_at"}
    assert item["read_at"] is None and me not in p1.text
    # BOLA: notifikasi warga lain -> 404, juga sebagai kursor; notifikasinya tidak berubah
    _problem(await rc.post(f"{BASE}/me/notifications/{theirs}/read", headers=auth(token)), 404, "not_found")
    bad = await rc.get(f"{BASE}/me/notifications", params={"cursor": theirs}, headers=auth(token))
    _problem(bad, 422, "invalid_request")
    one = await rc.post(f"{BASE}/me/notifications/{mine[0]}/read", headers=auth(token))
    assert one.status_code == 200 and one.json()["id"] == mine[0] and one.json()["read_at"]
    twice = await rc.post(f"{BASE}/me/notifications/{mine[0]}/read", headers=auth(token))
    assert twice.json()["read_at"] == one.json()["read_at"]
    assert (await rc.post(f"{BASE}/me/notifications/read-all", headers=auth(token))).json() == {"updated": 2}
    assert (await rc.post(f"{BASE}/me/notifications/read-all", headers=auth(token))).json() == {"updated": 0}
    assert all(d["read_at"] for d in await _notices(portal_user_id=me))
    assert [d["read_at"] for d in await _notices(portal_user_id=other)] == [None]
    assert (await rc.get(f"{BASE}/me/notifications", headers=auth(other_token))).json()["items"][0][
        "read_at"
    ] is None


async def test_member_invited_inapp_when_login_exists(rc, staff, world):
    home = await _home(rc, staff)
    phone = _phone()
    existing = await identity.ensure_login_for_invite(ORG, phone, "Saudara Lama")
    r = await _invite(rc, home, phone=phone, full_name="Saudara Diundang")
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    await _drain()
    (row,) = await _notices(portal_user_id=existing.portal_user_id, kind="member_invited")
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert row["ref"] == {"type": "household_member", "id": mid} and row["household_id"] == home.hid
    assert hh["unit_code"] in row["body"] and "Kawasan Notifikasi" in row["body"]
    owner = (
        await repo.scoped(PERSONS, replace(home.ectx, estate_id=None)).find({"phone_e164": home.owner_phone})
    )[0]
    for secret in (owner["full_name"], home.owner_phone, crypto.mask_phone(home.owner_phone)):
        assert secret not in json.dumps(row, default=str)
    token = await _login(rc, staff, phone)
    items = (await rc.get(f"{BASE}/me/notifications", headers=auth(token))).json()["items"]
    assert [(i["kind"], i["ref"]["id"]) for i in items] == [("member_invited", mid)]
    # Rumah tangga tidak lagi menerima undangan saat event diproses -> tanpa notifikasi.
    late_phone = _phone()
    late = await identity.ensure_login_for_invite(ORG, late_phone, "Saudara Telat")
    assert (await _invite(rc, home, phone=late_phone)).status_code == 201
    await _suspend(rc, world, home)
    await _drain()
    assert await _notices(portal_user_id=late.portal_user_id) == []


async def test_bast_owner_invite_notifies_in_app(world):
    """Undangan pemilik BAST dunia uji (login dibuat handler P2 lebih dulu) menjadi notifikasi in-app."""
    res = world.a.residents[0]
    rows = await _notices(portal_user_id=res.portal_user_id, kind="member_invited")
    assert [r["ref"] for r in rows] == [{"type": "household_member", "id": res.member_id}]
    assert res.notification_id == rows[0]["id"]


async def test_notify_dedup_on_redelivery(world):
    res = world.a.residents[0]
    event = {
        "id": uuid.uuid4().hex,
        "org_id": res.org_id,
        "topic": "step_up.staff_code_used",
        "payload": {"portal_user_id": res.portal_user_id, "reason": "uji kirim ulang event"},
    }
    for _ in range(2):
        await tx.run_in_transaction(lambda s: communication.on_step_up_staff_code(dict(event), s))
    rows = await _of_event(event["id"])
    assert [r["portal_user_id"] for r in rows] == [res.portal_user_id]  # pemilik rumah tangga 1
    ctx = repo.Ctx(org_id=res.org_id, actor=SYSTEM)

    async def notify(s):
        return await communication.notify(
            ctx,
            portal_user_id=res.portal_user_id,
            household_id=res.household_id,
            kind="step_up_notice",
            title="Uji",
            body="Uji dedup",
            ref={"type": "household", "id": res.household_id},
            dedup_key=f"{event['id']}:{res.portal_user_id}",
            session=s,
        )

    assert await tx.run_in_transaction(notify) is False
    assert len(await _of_event(event["id"])) == 1


# --- koleksi baru (spec §10.8) -------------------------------------------------------------------


@pytest.mark.parametrize("spec", [NOTIFICATIONS, ACCESS_AUDIT], ids=lambda s: s.name)
async def test_validator_rejects_stray_field(spec):
    with pytest.raises(pymongo.errors.WriteError):
        await collections.raw(spec).insert_one({"x": 1})


async def test_access_audit_append_only_and_unique(monkeypatch):
    assert ACCESS_AUDIT.patchable == frozenset() and ACCESS_AUDIT.status_field is None
    assert ACCESS_AUDIT.retention == "2y" and NOTIFICATIONS.retention == "180d"
    org = f"org-audit-{secrets.token_hex(4)}"
    ctx = repo.Ctx(org_id=org, actor=ActorRef(type="staff", id="u-audit"))
    at = bizdate.now_utc()
    monkeypatch.setattr(compliance.bizdate, "now_utc", lambda: at)

    async def record(s):
        return await compliance.record_access(
            ctx,
            action="staff_login_code",
            target={"type": "household_member", "id": "m-1"},
            reason="uji kunci bisnis",
            ip_hash=None,
            session=s,
        )

    doc = await tx.run_in_transaction(record)
    assert (doc["at"], doc["purge_after"]) == (at, at + timedelta(days=730))
    with pytest.raises(errors.Duplicate):
        await tx.run_in_transaction(record)
    with pytest.raises(ValueError):
        await tx.run_in_transaction(
            lambda s: repo.scoped(ACCESS_AUDIT, ctx).patch(
                doc["id"], {"reason": "x"}, expected_version=1, session=s
            )
        )
