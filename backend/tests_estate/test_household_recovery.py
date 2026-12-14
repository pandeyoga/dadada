"""Rumah tangga yang belum aktif tidak boleh buntu (tinjauan akhir F2): undangan pemilik yang kedaluwarsa
diulang lewat batch baru (I-1), dan pengelola hanya menangguhkan rumah tangga `active` (I-2)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, replace
from datetime import timedelta

import handover_engine as he
import httpx
import pytest
import pytest_asyncio
from db import ORG_ID as ORG
from db import db
from estate.adapters import identity
from estate.adapters.staff_auth import StaffUser
from estate.identity import member_service, service, setup_service
from estate.identity.household_models import HOUSEHOLDS, MEMBERS
from estate.identity.models import Estate
from estate_world import make_bast_unit
from helpers import SYSTEM, auth, enable, key, owner_user
from platform_data import bizdate, outbox, repo, tx

pytestmark = pytest.mark.usefixtures("schema")

MGR = "/api/manager/v1"
RES = "/api/resident/v1"
REASON = "uji pemulihan rumah tangga"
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


@dataclass
class Pending:
    ectx: repo.Ctx
    estate_id: str
    hid: str
    owner_mid: str
    phone: str


def _mh(world) -> dict:
    return {**auth(world.a.owner_token), "Idempotency-Key": key()}


def _mh_res(token: str) -> dict:
    return {**auth(token), "Idempotency-Key": key()}


def _problem(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == code


async def _drain() -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[ORG]) == 0:
            return


async def _pending_home() -> Pending:
    """BAST live di kawasan baru: rumah tangga `pending_activation` dengan pemilik `invited`."""
    import indexes
    from core_utils import new_id

    assert await indexes.ensure_handover_issued_unique()
    project_id, tag = new_id(), secrets.token_hex(3).upper()
    await db.projects.insert_one({"id": project_id, "org_id": ORG, "name": f"P {tag}", "code": f"R{tag}"})
    ctx = repo.Ctx(org_id=ORG, actor=SYSTEM)
    data = Estate(project_id=project_id, code=f"RC-{tag}", name="Kawasan Pulih", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, est["id"], None, session=s))
    ectx = replace(ctx, estate_id=est["id"])
    phone = f"+62839{secrets.randbelow(10**8):08d}"
    unit_id = await make_bast_unit(ORG, project_id, phone=phone)
    await he.issue(ORG, unit_id, "uji", override=True, override_reason=REASON)
    await _drain()
    (hh,) = await repo.scoped(HOUSEHOLDS, ectx).find()
    (owner,) = await repo.scoped(MEMBERS, ectx).find({"household_id": hh["id"]})
    assert (hh["status"], hh["onboarding"]["source"]) == ("pending_activation", "bast_live")
    assert (owner["role"], owner["status"]) == ("owner", "invited")
    return Pending(ectx, est["id"], hh["id"], owner["id"], phone)


async def _expire_owner_invite(home: Pending) -> None:
    """72 jam berlalu: `expires_at` dimundurkan, lalu penyapu sungguhan mengubahnya `invited -> expired`."""
    members = repo.scoped(MEMBERS, home.ectx)
    m = await members.get(home.owner_mid)
    invite = {**m["invite"], "expires_at": bizdate.now_utc() - timedelta(minutes=1)}
    await tx.run_in_transaction(
        lambda s: members.patch(m["id"], {"invite": invite}, expected_version=m["version"], session=s)
    )
    assert (await member_service.sweep_validity(ORG, bizdate.now_utc()))["invites_expired"] >= 1
    stale = await members.get(home.owner_mid)
    assert (stale["status"], stale["invite"]["status"]) == ("expired", "expired")


async def _login(c, staff: StaffUser, phone: str) -> str:
    ref = await identity.find_login(ORG, phone)
    assert ref is not None, "penerima undangan harus sudah punya login"
    code = (await identity.issue_staff_code(ORG, ref.portal_user_id, staff, "login", None)).code
    dev = {"device_id": secrets.token_hex(16), "platform": "web", "name": "Peramban Uji"}
    r = await c.post(f"{RES}/auth/otp/verify", json={"phone": phone, "code": code, "device": dev})
    assert r.status_code == 200, r.text
    c.cookies.clear()
    return r.json()["access_token"]


async def _listed(c, world, home: Pending) -> dict:
    r = await c.get(f"{MGR}/estates/{home.estate_id}/households", headers=auth(world.a.owner_token))
    assert r.status_code == 200, r.text
    (item,) = [i for i in r.json()["items"] if i["id"] == home.hid]
    return item


# --- I-1: undangan pemilik kedaluwarsa -> batch baru --------------------------------------------------


async def test_expired_live_owner_invite_recovers_through_new_batch(rc, staff, world):
    home = await _pending_home()
    assert (await _listed(rc, world, home))["owner_invite_open"] is True
    detail = await rc.get(f"{MGR}/households/{home.hid}", headers=auth(world.a.owner_token))
    assert detail.status_code == 200 and detail.json()["owner_invite_open"] is True
    url = f"{MGR}/estates/{home.estate_id}/invite-batches"
    early = await rc.post(url, json={"household_ids": [home.hid]}, headers=_mh(world))
    _problem(early, 422, "invalid_request")  # undangan pemilik masih terbuka
    assert early.json()["invalid_ids"] == [home.hid]

    await _expire_owner_invite(home)
    item = await _listed(rc, world, home)
    assert (item["status"], item["owner_invite_open"]) == ("pending_activation", False)

    made = await rc.post(url, json={"household_ids": [home.hid]}, headers=_mh(world))
    assert made.status_code == 201, made.text
    sent = await rc.post(f"{url}/{made.json()['id']}/send", json={}, headers=_mh(world))
    assert sent.status_code == 200, sent.text
    assert (sent.json()["status"], sent.json()["sent_count"]) == ("sent", 1)
    await _drain()

    rows = await repo.scoped(MEMBERS, home.ectx).find({"household_id": home.hid, "status": "invited"})
    (fresh,) = rows
    assert fresh["id"] != home.owner_mid and fresh["role"] == "owner"
    assert fresh["invite"]["invited_by"]["type"] == "staff"
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert hh["onboarding"] == {"source": "bast_live", "invite_batch_id": made.json()["id"]}
    assert (await _listed(rc, world, home))["owner_invite_open"] is True

    token = await _login(rc, staff, home.phone)
    acc = await rc.post(f"{RES}/invitations/{fresh['id']}/accept", json=CONSENT, headers=_mh_res(token))
    assert acc.status_code == 200, acc.text
    assert (await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid))["status"] == "active"
    again = await rc.post(url, json={"household_ids": [home.hid]}, headers=_mh(world))
    _problem(again, 422, "invalid_request")  # sudah aktif: bukan `pending_activation`


# --- I-2: tangguhkan hanya dari `active` -----------------------------------------------------------


async def test_suspend_refused_while_pending_activation(rc, staff, world):
    home = await _pending_home()
    hh = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    body = {"reason": REASON, "version": hh["version"]}
    r = await rc.post(f"{MGR}/households/{home.hid}/suspend", json=body, headers=_mh(world))
    _problem(r, 409, "illegal_transition")
    stored = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert (stored["status"], stored["version"]) == ("pending_activation", hh["version"])

    # Penolakan tidak menutup jalan: pemilik tetap bisa menerima; rumah tangga `active` bisa ditangguhkan.
    token = await _login(rc, staff, home.phone)
    acc = await rc.post(f"{RES}/invitations/{home.owner_mid}/accept", json=CONSENT, headers=_mh_res(token))
    assert acc.status_code == 200, acc.text
    active = await repo.scoped(HOUSEHOLDS, home.ectx).get(home.hid)
    assert active["status"] == "active"
    ok = await rc.post(
        f"{MGR}/households/{home.hid}/suspend",
        json={"reason": REASON, "version": active["version"]},
        headers=_mh(world),
    )
    assert ok.status_code == 200, ok.text
    assert (ok.json()["status"], ok.json()["owner_invite_open"]) == ("suspended", True)
