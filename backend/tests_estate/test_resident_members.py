"""Undangan dan anggota rumah tangga warga (Task 11): /me, undangan, anggota, kontak darurat, penyapu."""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import handover_engine as he
import httpx
import pytest
import pytest_asyncio
from db import ORG_ID as ORG
from db import db
from estate.adapters import identity
from estate.adapters.staff_auth import StaffUser
from estate.identity import (
    auth_service,
    household_service,
    member_service,
    roles,
    service,
    setup_service,
    tokens,
)
from estate.identity.household_models import (
    CONSENTS,
    HOUSEHOLDS,
    MEMBERS,
    OCCUPANCY,
    PERSONS,
    HouseholdMember,
    Invite,
    Person,
)
from estate.identity.models import Estate
from estate_world import make_bast_unit
from helpers import SYSTEM, auth, enable, key, owner_user
from platform_data import bizdate, collections, crypto, outbox, repo, specs, transitions, tx

pytestmark = pytest.mark.usefixtures("schema")

BASE = "/api/resident/v1"
STEP_REASON = "verifikasi kelola anggota rumah"
CONSENT = {"consent": {"text_version": member_service.CONSENT_TEXT_VERSION}}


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
    return f"+62838{secrets.randbelow(10**8):08d}"


def _local(e164: str) -> str:
    """`+62838xxxxxxxx` -> `0838-xxxx-xxxx` (format lokal bertanda hubung)."""
    d = "0" + e164[3:]
    return f"{d[:4]}-{d[4:8]}-{d[8:]}"


def _until(days: int) -> str:
    return (
        (datetime.fromisoformat(bizdate.local_date(bizdate.now_utc())) + timedelta(days=days))
        .date()
        .isoformat()
    )


def _today() -> str:
    return bizdate.local_date(bizdate.now_utc())


def _h(token: str) -> dict:
    return {**auth(token), "Idempotency-Key": key()}


def _problem(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == code


async def _drain() -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[ORG]) == 0:
            return


async def _login(c, staff: StaffUser, phone: str, *, as_typed: str | None = None) -> str:
    """Login rute `otp/verify` dengan kode staf; `as_typed` = format nomor yang diketik warga."""
    ref = await identity.find_login(ORG, phone)
    assert ref is not None, "penerima undangan harus sudah punya login"
    code = (await identity.issue_staff_code(ORG, ref.portal_user_id, staff, "login", None)).code
    dev = {"device_id": secrets.token_hex(16), "platform": "web", "name": "Peramban Uji"}
    r = await c.post(
        f"{BASE}/auth/otp/verify", json={"phone": as_typed or phone, "code": code, "device": dev}
    )
    assert r.status_code == 200, r.text
    c.cookies.clear()
    return r.json()["access_token"]


async def _step_up(c, staff: StaffUser, token: str) -> None:
    pu = tokens.decode_access(token).sub
    code = (await identity.issue_staff_code(ORG, pu, staff, "step_up", STEP_REASON)).code
    r = await c.post(f"{BASE}/auth/step-up/verify", json={"code": code}, headers=auth(token))
    assert r.status_code == 200, r.text


@dataclass
class Home:
    ectx: repo.Ctx
    hid: str
    owner_mid: str
    owner_phone: str
    token: str  # pemilik


async def _fresh_estate() -> tuple[repo.Ctx, str]:
    """Kawasan baru (cakupan proyek utuh) di org instance, agar uji tidak mengubah rumah tangga dunia."""
    import indexes
    from core_utils import new_id

    assert await indexes.ensure_handover_issued_unique()
    project_id, tag = new_id(), secrets.token_hex(3).upper()
    await db.projects.insert_one({"id": project_id, "org_id": ORG, "name": f"P {tag}", "code": f"M{tag}"})
    ctx = repo.Ctx(org_id=ORG, actor=SYSTEM)
    data = Estate(project_id=project_id, code=f"AG-{tag}", name="Kawasan Anggota", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, est["id"], None, session=s))
    return replace(ctx, estate_id=est["id"]), project_id


async def _bast_home(c, staff: StaffUser) -> Home:
    """BAST live: rumah tangga `pending_activation`, pemilik `invited` yang sudah login (belum menerima)."""
    ectx, project_id = await _fresh_estate()
    phone = _phone()
    unit_id = await make_bast_unit(ORG, project_id, phone=phone)
    await he.issue(ORG, unit_id, "uji", override=True, override_reason="uji anggota rumah tangga")
    await _drain()
    (hh,) = await repo.scoped(HOUSEHOLDS, ectx).find()
    (owner,) = await repo.scoped(MEMBERS, ectx).find({"household_id": hh["id"]})
    return Home(ectx, hh["id"], owner["id"], phone, await _login(c, staff, phone))


async def _home(c, staff: StaffUser, *, step_up: bool = True) -> Home:
    """Seperti `_bast_home`, lalu pemilik menerima (rumah tangga `active`) dan ber-step-up."""
    home = await _bast_home(c, staff)
    r = await _accept(c, home.owner_mid, home.token)
    assert r.status_code == 200, r.text
    if step_up:
        await _step_up(c, staff, home.token)
    return home


async def _accept(c, mid: str, token: str):
    return await c.post(f"{BASE}/invitations/{mid}/accept", json=CONSENT, headers=_h(token))


async def _invite(c, home: Home, token: str | None = None, **over):
    body = {"full_name": "Anggota Uji", "phone": _phone(), "role": "adult_member", "resides": True, **over}
    return await c.post(f"{BASE}/households/{home.hid}/members", json=body, headers=_h(token or home.token))


async def _patch(c, home: Home, mid: str, token: str | None = None, **body):
    url = f"{BASE}/households/{home.hid}/members/{mid}"
    return await c.patch(url, json=body, headers=_h(token or home.token))


async def _delete(c, home: Home, mid: str, version: int, token: str | None = None):
    url = f"{BASE}/households/{home.hid}/members/{mid}"
    return await c.delete(url, params={"version": version}, headers=_h(token or home.token))


async def _join(c, staff: StaffUser, home: Home, **over) -> tuple[str, str]:
    """Undang, login, terima: (token anggota, id anggota)."""
    phone = over.pop("phone", None) or _phone()
    r = await _invite(c, home, phone=phone, **over)
    assert r.status_code == 201, r.text
    token = await _login(c, staff, phone)
    assert (await _accept(c, r.json()["id"], token)).status_code == 200
    return token, r.json()["id"]


async def _member(home: Home, mid: str) -> dict:
    return await repo.scoped(MEMBERS, home.ectx).get(mid)


async def _person_by_phone(phone: str) -> list[dict]:
    return await repo.scoped(PERSONS, repo.Ctx(org_id=ORG, actor=SYSTEM)).find({"phone_e164": phone})


# --- kriteria keluar F2 --------------------------------------------------------------------------


async def test_exit_criterion_invite_login_see_household(rc, staff):
    home = await _home(rc, staff)
    phone = _phone()
    r = await _invite(rc, home, phone=phone, full_name="Adik Uji")
    assert r.status_code == 201, r.text
    inv = r.json()
    assert (inv["status"], inv["role"], inv["name"]) == ("invited", "adult_member", "Adik Uji")
    assert inv["phone_masked"] == crypto.mask_phone(phone) and phone not in r.text
    token = await _login(rc, staff, phone)
    r = await rc.get(f"{BASE}/me/invitations", headers=auth(token))
    assert r.status_code == 200 and [i["id"] for i in r.json()["items"]] == [inv["id"]]
    r = await _accept(rc, inv["id"], token)
    assert r.status_code == 200, r.text
    assert r.json()["member_id"] == inv["id"] and r.json()["household"]["id"] == home.hid
    me = (await rc.get(f"{BASE}/me", headers=auth(token))).json()
    assert me["capabilities"] == {"resident": True, "buyer": False, "partner": False}
    assert [(x["id"], x["role"], x["status"]) for x in me["households"]] == [
        (home.hid, "adult_member", "active")
    ]
    assert me["profile"]["phone_masked"] == crypto.mask_phone(phone)
    r = await rc.get(f"{BASE}/households/{home.hid}/members", headers=auth(token))
    assert r.status_code == 200, r.text
    rows = r.json()["items"]
    assert sorted((m["role"], m["status"]) for m in rows) == [("adult_member", "active"), ("owner", "active")]
    assert phone not in r.text and home.owner_phone not in r.text
    assert (await rc.get(f"{BASE}/me/invitations", headers=auth(token))).json()["items"] == []


async def test_invited_member_gets_login_after_dispatch(rc, staff):
    """`member.invited` berbentuk sama dengan undangan pemilik; handler P2 menautkan login penerima."""
    home = await _home(rc, staff)
    phone = _phone()
    mid = (await _invite(rc, home, phone=phone)).json()["id"]
    ev = await collections.raw(specs.OUTBOX_EVENTS).find_one(
        {"dedup_key": outbox.stored_dedup_key(ORG, f"member.invited:{mid}:1")}, {"_id": 0}
    )
    assert ev["topic"] == "member.invited"
    assert set(ev["payload"]) == {"member_id", "household_id", "estate_id", "person_id", "role"}
    assert (ev["payload"]["member_id"], ev["payload"]["role"]) == (mid, "adult_member")
    await _drain()
    (person,) = await _person_by_phone(phone)
    login = await identity.find_login(ORG, phone)
    assert login is not None and person["portal_user_id"] == login.portal_user_id
    done = await collections.raw(specs.OUTBOX_EVENTS).find_one({"id": ev["id"]}, {"_id": 0})
    assert done["status"] == "done", done.get("last_error")


async def test_invite_phone_formats_map_to_one_person(rc, staff):
    h1, h2 = await _home(rc, staff), await _home(rc, staff)
    phone = _phone()
    await identity.ensure_login_for_invite(ORG, phone, "Saudara Uji")  # login dibuat dalam E.164
    r1 = await _invite(rc, h1, phone=_local(phone))  # 0838-xxxx-xxxx
    r2 = await _invite(rc, h2, phone=phone[1:])  # 62838xxxxxxxx
    assert r1.status_code == r2.status_code == 201, (r1.text, r2.text)
    assert len(await _person_by_phone(phone)) == 1
    assert await db.portal_users.count_documents({"org_id": ORG, "phone": phone}) == 1
    spaced = f"+62 {phone[3:6]} {phone[6:10]} {phone[10:]}"
    token = await _login(rc, staff, phone, as_typed=spaced)
    items = (await rc.get(f"{BASE}/me/invitations", headers=auth(token))).json()["items"]
    assert {i["id"] for i in items} == {r1.json()["id"], r2.json()["id"]}
    for i in items:
        assert (await _accept(rc, i["id"], token)).status_code == 200
    me = (await rc.get(f"{BASE}/me", headers=auth(token))).json()
    assert {x["id"] for x in me["households"]} == {h1.hid, h2.hid}


async def test_invitation_shows_unit_only_before_accept(rc, staff):
    home = await _home(rc, staff)
    phone = _phone()
    await _invite(rc, home, phone=phone)
    token = await _login(rc, staff, phone)
    r = await rc.get(f"{BASE}/me/invitations", headers=auth(token))
    (item,) = r.json()["items"]
    assert set(item) == {"id", "estate_name", "unit_code", "role", "expires_at"}
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert (item["unit_code"], item["estate_name"], item["role"]) == (
        hh["unit_code"],
        "Kawasan Anggota",
        "adult_member",
    )
    left = datetime.fromisoformat(item["expires_at"]) - bizdate.now_utc()
    assert timedelta(hours=71) < left <= timedelta(hours=72)
    owner = (await _person_by_phone(home.owner_phone))[0]
    for secret in (owner["full_name"], home.owner_phone, crypto.mask_phone(home.owner_phone), home.owner_mid):
        assert secret not in r.text
    me = (await rc.get(f"{BASE}/me", headers=auth(token))).json()
    assert me["households"] == [] and me["capabilities"]["resident"] is False
    _problem(await rc.get(f"{BASE}/households/{home.hid}/members", headers=auth(token)), 404, "not_found")


# --- aturan undangan -----------------------------------------------------------------------------


async def test_invite_shows_typed_name_not_stored_person(rc, staff):
    """T11-b: nomor yang sudah dikenal (pemilik BAST rumah tangga lain, nama tersimpan "A") diundang dengan
    nama "B": selama belum diterima, respons POST, daftar anggota, dan respons cabut hanya memuat "B"."""
    other = await _bast_home(rc, staff)
    (stored,) = await _person_by_phone(other.owner_phone)
    name_a = stored["full_name"]
    home = await _home(rc, staff)
    r = await _invite(rc, home, phone=other.owner_phone, full_name="Nama Ketikan B")
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert (r.json()["status"], r.json()["name"]) == ("invited", "Nama Ketikan B")
    assert name_a not in r.text
    m = await _member(home, mid)
    assert (m["person_id"], m["invite"]["name"]) == (stored["id"], "Nama Ketikan B")
    assert (await _person_by_phone(other.owner_phone))[0]["full_name"] == name_a  # orang tidak diubah
    lst = await rc.get(f"{BASE}/households/{home.hid}/members", headers=auth(home.token))
    assert lst.status_code == 200, lst.text
    assert [x["name"] for x in lst.json()["items"] if x["id"] == mid] == ["Nama Ketikan B"]
    assert name_a not in lst.text
    gone = await _delete(rc, home, mid, m["version"])  # dicabut sebelum diterima: tetap nama ketikan
    assert gone.status_code == 200, gone.text
    assert gone.json()["name"] == "Nama Ketikan B" and name_a not in gone.text


async def _special_person(home: Home, phone: str, *, minor: bool) -> dict:
    """Orang bernomor HP yang tidak boleh diundang: anak (wali = pemilik `home`) atau orang tergabung."""
    persons = repo.scoped(PERSONS, repo.Ctx(org_id=ORG, actor=SYSTEM))
    owner = (await _person_by_phone(home.owner_phone))[0]["id"]
    if minor:
        doc = Person(
            full_name="Anak Uji Rahasia", phone_e164=phone, is_minor=True, guardian_person_ids=[owner]
        )
    else:
        doc = Person(full_name="Orang Gabung Rahasia", phone_e164=phone, merged_into=owner)
    return await tx.run_in_transaction(lambda s: persons.insert(doc, session=s))


async def test_invite_minor_phone_refused_like_invalid_phone(rc, staff):
    """T11-b: nomor milik anak ditolak dengan galat yang sama persis dengan nomor tidak sah."""
    home = await _home(rc, staff)
    phone = _phone()
    await _special_person(home, phone, minor=True)
    minor = await _invite(rc, home, phone=phone)
    invalid = await _invite(rc, home, phone="12")
    _problem(minor, 422, "invalid_request")
    _problem(invalid, 422, "invalid_request")
    assert minor.json() == invalid.json()
    assert "anak" not in minor.text.lower() and "Rahasia" not in minor.text


async def test_refused_invite_creates_no_login(rc, staff):
    """T11-g: nomor anak/orang tergabung ditolak sebelum login legacy dibuat (R6): tanpa `portal_users`."""
    home = await _home(rc, staff)
    for minor in (True, False):
        phone = _phone()
        await _special_person(home, phone, minor=minor)
        _problem(await _invite(rc, home, phone=_local(phone)), 422, "invalid_request")
        assert await identity.find_login(ORG, phone) is None
        assert await db.portal_users.count_documents({"org_id": ORG, "phone": phone}) == 0
    assert await db.portal_users.count_documents({"org_id": ORG, "phone": "12"}) == 0


async def _minor_member(home: Home, person_id: str, *, active: bool) -> str:
    members = repo.scoped(MEMBERS, home.ectx)
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)

    async def fn(s):
        m = await members.insert(
            HouseholdMember(
                household_id=hh["id"],
                unit_id=hh["unit_id"],
                person_id=person_id,
                role="minor",
                resides=True,
                status="invited",
                invite=Invite(
                    status="pending",
                    name="Anak Uji",
                    expires_at=bizdate.now_utc() + timedelta(hours=72),
                    invited_by=SYSTEM,
                ),
            ),
            session=s,
        )
        if active:
            await transitions.transition(
                members,
                m["id"],
                field="status",
                from_states=["invited"],
                to_state="active",
                expected_version=m["version"],
                session=s,
            )
        return m["id"]

    return await tx.run_in_transaction(fn)


async def test_minor_login_resolves_no_memberships(rc, staff):
    """T11-g (I-04): login yang nomornya milik anak tidak pernah terhubung ke orang anak itu."""
    h1, h2 = await _home(rc, staff), await _home(rc, staff)
    phone = _phone()
    child = await _special_person(h1, phone, minor=True)
    active_mid = await _minor_member(h1, child["id"], active=True)
    invited_mid = await _minor_member(h2, child["id"], active=False)
    await identity.ensure_login_for_invite(ORG, phone, "Anak Uji")  # login legacy sudah ada untuk nomor itu
    token = await _login(rc, staff, phone)
    me = (await rc.get(f"{BASE}/me", headers=auth(token))).json()
    assert me["households"] == [] and me["capabilities"]["resident"] is False
    assert (await rc.get(f"{BASE}/me/invitations", headers=auth(token))).json()["items"] == []
    for hid in (h1.hid, h2.hid):
        _problem(await rc.get(f"{BASE}/households/{hid}/members", headers=auth(token)), 404, "not_found")
    _problem(await _accept(rc, invited_mid, token), 404, "not_found")
    _problem(await _accept(rc, active_mid, token), 404, "not_found")
    assert (await _member(h2, invited_mid))["status"] == "invited"
    ev = {"org_id": ORG, "payload": {"member_id": invited_mid, "estate_id": h2.ectx.estate_id}}
    await tx.run_in_transaction(lambda s: auth_service.ensure_invitee_login(ev, s))  # handler P2
    assert (await _person_by_phone(phone))[0]["portal_user_id"] is None


async def test_invite_requires_step_up(rc, staff):
    home = await _home(rc, staff, step_up=False)
    _problem(await _invite(rc, home), 403, "step_up_required")
    owner = await _member(home, home.owner_mid)
    _problem(await _delete(rc, home, home.owner_mid, owner["version"]), 403, "step_up_required")
    await _step_up(rc, staff, home.token)
    assert (await _invite(rc, home)).status_code == 201


async def test_pending_invite_limit(rc, staff):
    home = await _home(rc, staff)
    for _ in range(member_service.PENDING_LIMIT):
        r = await _invite(rc, home)
        assert r.status_code == 201, r.text
    _problem(await _invite(rc, home), 409, "limit_reached")


async def test_tenant_needs_valid_until_and_minor_refused(rc, staff):
    home = await _home(rc, staff)
    phone = _phone()
    for over in (
        {"role": "tenant_member"},
        {"role": "helper"},
        {"role": "minor"},
        {"role": "owner"},
        {"role": "tenant_lead", "valid_until": "2020-01-01"},  # sudah lewat
        {"role": "tenant_lead", "valid_until": "2027-02-30"},  # tanggal tidak ada
    ):
        _problem(await _invite(rc, home, phone=phone, **over), 422, "invalid_request")
    assert await db.portal_users.count_documents({"org_id": ORG, "phone": phone}) == 0  # tanpa tulis legacy
    r = await _invite(rc, home, role="tenant_member", valid_until=_until(30))
    assert r.status_code == 201 and r.json()["valid_until"] == _until(30)
    m = r.json()
    # update hanya memajukan (lebih awal) atau mempertahankan valid_until, tidak memperpanjang
    _problem(
        await _patch(rc, home, m["id"], valid_until=_until(31), version=m["version"]), 422, "invalid_request"
    )
    _problem(
        await _patch(rc, home, m["id"], valid_until=_until(-1), version=m["version"]), 422, "invalid_request"
    )
    r = await _patch(rc, home, m["id"], valid_until=_until(10), version=m["version"])
    assert r.status_code == 200 and r.json()["valid_until"] == _until(10)
    r = await _patch(rc, home, m["id"], valid_until=None, version=r.json()["version"])  # null = tidak diubah
    _problem(r, 422, "invalid_request")
    assert (await _member(home, m["id"]))["valid_until"] == _until(10)


async def test_permissions_cannot_exceed_bounds(rc, staff):
    home = await _home(rc, staff)
    for perms in (["members.manage"], ["bills.view", "bills.view"], ["akses.root"]):
        _problem(await _invite(rc, home, permissions=perms), 422, "invalid_request")
    narrow = (await _invite(rc, home, permissions=["sos.send"])).json()
    assert narrow["permissions"] == ["sos.send"]
    full = (await _invite(rc, home)).json()  # tanpa permissions = batas peran
    assert set(full["permissions"]) == roles.role_bounds("adult_member", resides=True, bill_to_type="owner")
    _problem(
        await _patch(
            rc, home, narrow["id"], permissions=["sos.send", "bills.view"], version=narrow["version"]
        ),
        422,
        "invalid_request",
    )
    r = await _patch(rc, home, full["id"], permissions=["sos.send"], version=full["version"])
    assert r.status_code == 200 and r.json()["permissions"] == ["sos.send"]
    _problem(
        await _patch(rc, home, full["id"], permissions=[], version=full["version"]), 409, "state_conflict"
    )


async def test_revoke_last_owner_refused(rc, staff):
    home = await _home(rc, staff)
    owner = await _member(home, home.owner_mid)
    _problem(await _delete(rc, home, home.owner_mid, owner["version"]), 422, "invalid_request")
    assert (await _member(home, home.owner_mid))["status"] == "active"
    tok, mid = await _join(rc, staff, home, role="tenant_member", valid_until=_until(30))
    r = await _delete(rc, home, mid, (await _member(home, mid))["version"])
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    doc = await _member(home, mid)
    assert doc["purge_after"] - doc["revoked_at"] == timedelta(days=365)
    _problem(await rc.get(f"{BASE}/households/{home.hid}/members", headers=auth(tok)), 404, "not_found")
    adult_tok, adult = await _join(rc, staff, home)
    await _delete(rc, home, adult, (await _member(home, adult))["version"])
    assert (await _member(home, adult)).get("purge_after") is None  # bukan penyewa/ART


async def test_one_person_two_households_permissions_isolated(rc, staff):
    h1, h2 = await _home(rc, staff), await _home(rc, staff)
    r = await _invite(rc, h2, phone=_local(h1.owner_phone), role="tenant_member", valid_until=_until(30))
    assert r.status_code == 201, r.text
    assert (await _accept(rc, r.json()["id"], h1.token)).status_code == 200
    me = (await rc.get(f"{BASE}/me", headers=auth(h1.token))).json()
    assert {(x["id"], x["role"]) for x in me["households"]} == {(h1.hid, "owner"), (h2.hid, "tenant_member")}
    _problem(await _invite(rc, h2, token=h1.token), 403, "forbidden")
    url2 = f"{BASE}/households/{h2.hid}/emergency-contacts"
    _problem(await rc.put(url2, json={"contacts": [], "version": 1}, headers=_h(h1.token)), 403, "forbidden")
    assert (await rc.get(f"{BASE}/households/{h2.hid}/members", headers=auth(h1.token))).status_code == 200
    assert (await _invite(rc, h1, token=h1.token)).status_code == 201
    _problem(await rc.get(f"{BASE}/households/{h1.hid}/members", headers=auth(h2.token)), 404, "not_found")


# --- penerimaan ----------------------------------------------------------------------------------


@pytest.mark.concurrency("resident.v1.invitations.accept")
async def test_concurrent_accept_single_activation(rc, staff):
    home = await _bast_home(rc, staff)
    rs = await asyncio.gather(*(_accept(rc, home.owner_mid, home.token) for _ in range(5)))
    assert sorted(r.status_code for r in rs) == [200, 409, 409, 409, 409], [r.text for r in rs]
    assert {r.json()["code"] for r in rs if r.status_code == 409} <= {"state_conflict", "illegal_transition"}
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert hh["status"] == "active" and [x["to_state"] for x in hh["history"]] == ["active"]
    assert await repo.scoped(OCCUPANCY, home.ectx).count({"household_id": home.hid, "status": "open"}) == 1
    owner = await _member(home, home.owner_mid)
    assert (
        await repo.scoped(CONSENTS, repo.Ctx(org_id=ORG, actor=SYSTEM)).count(
            {"person_id": owner["person_id"]}
        )
        == 1
    )


async def test_owner_accept_activates_household_and_occupancy(rc, staff):
    home = await _bast_home(rc, staff)
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert (hh["status"], hh["occupancy"]) == ("pending_activation", "unknown")
    headers = _h(home.token)
    r = await rc.post(f"{BASE}/invitations/{home.owner_mid}/accept", json=CONSENT, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "member_id": home.owner_mid,
        "household": {
            "id": home.hid,
            "unit_code": hh["unit_code"],
            "estate_name": "Kawasan Anggota",
            "role": "owner",
            "status": "active",
        },
    }
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert (hh["status"], hh["occupancy"]) == ("active", "owner_occupied")
    (occ,) = await repo.scoped(OCCUPANCY, home.ectx).find({"household_id": home.hid})
    assert (occ["occupant_type"], occ["status"], occ["starts_on"]) == ("owner", "open", _today())
    m = await _member(home, home.owner_mid)
    assert (m["status"], m["invite"]["status"], m["valid_from"]) == ("active", "accepted", _today())
    assert m["invite"]["accepted_at"] is not None
    (person,) = await _person_by_phone(home.owner_phone)
    claims = tokens.decode_access(home.token)
    assert person["portal_user_id"] == claims.sub
    consents = await repo.scoped(CONSENTS, repo.Ctx(org_id=ORG, actor=SYSTEM)).find(
        {"person_id": person["id"]}
    )
    assert [(c["purpose"], c["channel"], c["action"], c["text_version"]) for c in consents] == [
        ("pdp_resident_app", "app", "given", member_service.CONSENT_TEXT_VERSION)
    ]
    assert consents[0]["evidence"]["device_id"] == claims.did
    again = await rc.post(f"{BASE}/invitations/{home.owner_mid}/accept", json=CONSENT, headers=headers)
    assert again.status_code == 200 and again.json() == r.json()  # putar ulang kunci yang sama
    _problem(await _accept(rc, home.owner_mid, home.token), 409, "illegal_transition")
    bad = {"consent": {"text_version": "pdp-lama"}}
    phone = _phone()
    mid = (await _invite(rc, await _home(rc, staff), phone=phone)).json()["id"]
    tok = await _login(rc, staff, phone)
    r = await rc.post(f"{BASE}/invitations/{mid}/accept", json=bad, headers=_h(tok))
    _problem(r, 422, "invalid_request")


async def test_suspended_household_read_only_and_accept_refused(rc, staff):
    """T11-a: undangan di rumah tangga `suspended` tidak bisa diterima; anggota hanya bisa membaca.
    Rumah tangga yang belum aktif hanya ditangguhkan lewat pembatalan BAST (transisi langsung di sini);
    pengelola hanya menangguhkan rumah tangga `active` (I-2)."""
    pending = await _bast_home(rc, staff)
    home = await _home(rc, staff)
    hh = await repo.scoped(HOUSEHOLDS, pending.ectx).get(pending.hid)
    await tx.run_in_transaction(
        lambda s: transitions.transition(
            repo.scoped(HOUSEHOLDS, pending.ectx),
            pending.hid,
            field="status",
            from_states=["pending_activation"],
            to_state="suspended",
            expected_version=hh["version"],
            reason="handover_cancelled",
            session=s,
        )
    )
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    await tx.run_in_transaction(
        lambda s: household_service.suspend_household(
            home.ectx, home.hid, "ditangguhkan untuk uji", hh["version"], session=s
        )
    )
    _problem(await _accept(rc, pending.owner_mid, pending.token), 422, "invalid_request")
    r = await rc.get(f"{BASE}/households/{home.hid}/members", headers=auth(home.token))
    assert r.status_code == 200, r.text
    me = (await rc.get(f"{BASE}/me", headers=auth(home.token))).json()
    assert [x["status"] for x in me["households"]] == ["suspended"]
    _problem(await _invite(rc, home), 422, "invalid_request")


# --- kontak darurat ------------------------------------------------------------------------------


async def test_emergency_contacts_put_and_get(rc, staff):
    home = await _home(rc, staff)
    url = f"{BASE}/households/{home.hid}/emergency-contacts"
    r = await rc.get(url, headers=auth(home.token))
    assert r.status_code == 200 and r.json()["contacts"] == []
    v = r.json()["version"]
    one = {"name": "Ibu", "phone": "0812-3456-7890", "relation": "orang tua"}
    r = await rc.put(url, json={"contacts": [one], "version": v}, headers=_h(home.token))
    assert r.status_code == 200, r.text
    assert r.json()["contacts"] == [{"name": "Ibu", "phone_e164": "+6281234567890", "relation": "orang tua"}]
    assert (await rc.get(url, headers=auth(home.token))).json() == r.json()
    _problem(
        await rc.put(url, json={"contacts": [], "version": v}, headers=_h(home.token)), 409, "state_conflict"
    )
    v = r.json()["version"]
    bad = {**one, "phone": "abc"}
    _problem(
        await rc.put(url, json={"contacts": [bad], "version": v}, headers=_h(home.token)),
        422,
        "invalid_request",
    )
    many = {"contacts": [one] * 11, "version": v}
    assert (await rc.put(url, json=many, headers=_h(home.token))).status_code == 400
    adult, _ = await _join(rc, staff, home)
    assert (await rc.get(url, headers=auth(adult))).json()["contacts"][0]["name"] == "Ibu"
    _problem(await rc.put(url, json={"contacts": [], "version": v}, headers=_h(adult)), 403, "forbidden")


# --- penyapu -------------------------------------------------------------------------------------


async def test_sweep_expires_invites_and_tenants_at_estate_midnight(world):
    """Org terpisah: penyapu tidak menyentuh anggota dunia uji. Batas hari = tengah malam WIB."""
    from core_utils import new_id

    org, project_id = f"org-sapu-{secrets.token_hex(3)}", new_id()
    await db.projects.insert_one({"id": project_id, "org_id": org, "name": "P Sapu", "code": "SAPU"})
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    data = Estate(project_id=project_id, code="SAPU-1", name="Kawasan Sapu", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    members = repo.scoped(MEMBERS, replace(ctx, estate_id=est["id"]))
    at = datetime(2026, 3, 31, 16, 59, tzinfo=UTC)  # 23:59 WIB

    async def add(
        role: str, expires_at: datetime, valid_until: str | None = None, active: bool = False
    ) -> str:
        async def fn(s):
            m = await members.insert(
                HouseholdMember(
                    household_id="hh-sapu",
                    unit_id="u-sapu",
                    person_id=new_id(),
                    role=role,
                    resides=True,
                    valid_until=valid_until,
                    status="invited",
                    invite=Invite(
                        status="pending", name="Anggota Sapu", expires_at=expires_at, invited_by=SYSTEM
                    ),
                ),
                session=s,
            )
            if active:
                await transitions.transition(
                    members,
                    m["id"],
                    field="status",
                    from_states=["invited"],
                    to_state="active",
                    expected_version=1,
                    session=s,
                )
            return m["id"]

        return await tx.run_in_transaction(fn)

    stale = await add("helper", at - timedelta(hours=1))  # undangan lewat 72 jam
    fresh = await add("adult_member", at + timedelta(hours=1))
    tenant = await add("tenant_member", at + timedelta(hours=1), "2026-03-31", active=True)
    out = await member_service.sweep_validity(org, at)
    assert out == {"invites_expired": 1, "members_expired": 0}
    s, f, t = [await members.get(i) for i in (stale, fresh, tenant)]
    assert (s["status"], s["invite"]["status"], s["purge_after"]) == (
        "expired",
        "expired",
        at + timedelta(days=365),
    )
    assert (f["status"], t["status"]) == ("invited", "active")
    later = at + timedelta(minutes=2)  # 00:01 WIB 1 April
    assert await member_service.sweep_validity(org, later) == {"invites_expired": 0, "members_expired": 1}
    t = await members.get(tenant)
    assert (t["status"], t["purge_after"]) == ("expired", later + timedelta(days=365))
    assert (await members.get(fresh))["status"] == "invited"


# --- BOLA dan dunia uji --------------------------------------------------------------------------


async def test_bola_other_household_404(rc, staff, world):
    a1, a2 = world.a.residents
    h1 = world.a.household_ids[0]
    for path in (f"/households/{h1}/members", f"/households/{h1}/emergency-contacts"):
        _problem(await rc.get(f"{BASE}{path}", headers=auth(a2.token)), 404, "not_found")
        _problem(await rc.get(f"{BASE}{path}", headers=auth(world.b.residents[0].token)), 404, "not_found")
        assert (await rc.get(f"{BASE}{path}")).status_code == 401
    await _step_up(rc, staff, a1.token)
    url = f"{BASE}/households/{h1}/members/{a2.member_id}"  # anggota rumah tangga 2 lewat hid rumah tangga 1
    _problem(
        await rc.patch(url, json={"permissions": [], "version": 999}, headers=_h(a1.token)), 404, "not_found"
    )
    _problem(await rc.delete(url, params={"version": 999}, headers=_h(a1.token)), 404, "not_found")
    _problem(await _accept(rc, a2.member_id, a1.token), 404, "not_found")
    ectx = repo.Ctx(org_id=world.a.org_id, actor=SYSTEM, estate_id=world.a.estate_id)
    assert (await repo.scoped(MEMBERS, ectx).get(a2.member_id))["status"] == "active"


async def test_world_owners_are_active_members(world):
    for org in (world.a, world.b):
        ectx = repo.Ctx(org_id=org.org_id, actor=SYSTEM, estate_id=org.estate_id)
        for res in org.residents:
            m = await repo.scoped(MEMBERS, ectx).get(res.member_id)
            hh = await repo.scoped(HOUSEHOLDS, ectx).get(res.household_id)
            assert (m["status"], m["role"], hh["status"]) == ("active", "owner", "active")
