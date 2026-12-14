"""Batch undangan backfill dan rute rumah tangga pengelola (Task 9)."""

from __future__ import annotations

import asyncio
import itertools
import secrets
from dataclasses import dataclass, replace

import handover_engine as he
import pytest
import pytest_asyncio
from estate.adapters import staff_auth
from estate.api import deps
from estate.identity import household_service, service, setup_service
from estate.identity.household_models import HOUSEHOLDS, INVITE_BATCHES, MEMBERS
from estate.identity.models import Estate
from estate_world import make_bast_unit
from helpers import SYSTEM, auth, enable, key
from platform_data import bizdate, errors, flags, outbox, repo, specs, transitions, tx
from platform_data.testing.failpoint import failpoint

pytestmark = pytest.mark.usefixtures("schema")

BASE = "/api/manager/v1"
REASON = "uji otomatis F2"
LONG_REASON = "penangguhan uji otomatis"
SEND = "manager.v1.invite-batches.send"


def _h(token: str, *, idem: bool = True) -> dict:
    return {**auth(token), **({"Idempotency-Key": key()} if idem else {})}


_PHONES = itertools.count(secrets.randbelow(5000))


def _phone() -> str:
    """Unik per sesi uji; selalu bertopeng `+62812****7890`."""
    return f"+62812{next(_PHONES):04d}7890"


@dataclass
class BF:
    org: str
    ctx: repo.Ctx
    project_id: str
    estate_id: str
    backfill: list[str]  # rumah tangga backfill (pending_activation, tanpa anggota), urut id
    live: str | None = None  # rumah tangga bast_live (pemilik sudah diundang)

    @property
    def ectx(self) -> repo.Ctx:
        return replace(self.ctx, estate_id=self.estate_id)


async def _estate(org: str, *, with_scope: bool = True) -> tuple[repo.Ctx, str, str]:
    from core_utils import new_id
    from db import db

    project_id, tag = new_id(), secrets.token_hex(3).upper()
    await db.projects.insert_one({"id": project_id, "org_id": org, "name": f"P {tag}", "code": f"B{tag}"})
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    data = Estate(project_id=project_id, code=f"BF-{tag}", name="Kawasan BF", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    if with_scope:
        await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, est["id"], None, session=s))
    return ctx, project_id, est["id"]


async def _drain(org: str) -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[org]) == 0:
            return


async def _issue(org: str, project_id: str, n: int) -> None:
    for _ in range(n):
        unit_id = await make_bast_unit(org, project_id, phone=_phone())
        await he.issue(org, unit_id, "uji", override=True, override_reason=REASON)


async def _households(ectx: repo.Ctx) -> list[dict]:
    return await repo.scoped(HOUSEHOLDS, ectx).find(sort=[("id", 1)])


@pytest_asyncio.fixture
async def world_bf(world, monkeypatch):
    """Kawasan baru di org A: 3 rumah tangga `bast_backfill` (instan terbit < `enabled_at`) dan 1 live."""
    import indexes

    await enable(world.a)
    assert await indexes.ensure_handover_issued_unique()
    org = world.a.org_id
    ctx, project_id, estate_id = await _estate(org)
    orig = flags.get

    async def future_enabled(org_id: str) -> dict:
        return {**await orig(org_id), "enabled_at": bizdate.now_utc().replace(year=2099)}

    with monkeypatch.context() as m:
        m.setattr(flags, "get", future_enabled)
        await _issue(org, project_id, 3)
        await _drain(org)
    await _issue(org, project_id, 1)
    await _drain(org)
    bf = BF(org, ctx, project_id, estate_id, [])
    for h in await _households(bf.ectx):
        if h["onboarding"]["source"] == "bast_backfill":
            bf.backfill.append(h["id"])
        else:
            bf.live = h["id"]
    assert len(bf.backfill) == 3 and bf.live
    return bf


async def _create_batch(client, world, bf: BF, ids: list[str]):
    return await client.post(
        f"{BASE}/estates/{bf.estate_id}/invite-batches",
        json={"household_ids": ids},
        headers=_h(world.a.owner_token),
    )


async def _send(client, world, bf: BF, batch_id: str, token: str | None = None):
    return await client.post(
        f"{BASE}/estates/{bf.estate_id}/invite-batches/{batch_id}/send",
        json={},
        headers=_h(token or world.a.owner_token),
    )


async def _owner_members(bf: BF, ids: list[str] | None = None) -> list[dict]:
    flt = {"role": "owner", "status": {"$in": ["invited", "active"]}}
    if ids is not None:
        flt["household_id"] = {"$in": ids}
    return await repo.scoped(MEMBERS, bf.ectx).find(flt, sort=[("id", 1)])


async def _invited_events(org: str, member_ids: list[str]) -> int:
    from platform_data import collections

    keys = [outbox.stored_dedup_key(org, f"member.invited:{m}:1") for m in member_ids]
    return await collections.raw(specs.OUTBOX_EVENTS).count_documents({"dedup_key": {"$in": keys}})


async def _activate_member(bf: BF, member: dict) -> dict:
    r = repo.scoped(MEMBERS, bf.ectx)
    return await tx.run_in_transaction(
        lambda s: transitions.transition(
            r,
            member["id"],
            field="status",
            from_states=["invited"],
            to_state="active",
            expected_version=member["version"],
            session=s,
        )
    )


# --- batch ---------------------------------------------------------------------------------------


async def test_batch_flow_invites_owners(client, world_bf, world):
    bf = world_bf
    r = await _create_batch(client, world, bf, bf.backfill)
    assert r.status_code == 201, r.text
    batch = r.json()
    assert batch["status"] == "draft" and batch["sent_count"] == 0
    assert batch["household_ids"] == bf.backfill and batch["estate_id"] == bf.estate_id
    assert await _owner_members(bf, bf.backfill) == []  # draft belum mengundang

    s = await _send(client, world, bf, batch["id"])
    assert s.status_code == 200, s.text
    sent = s.json()
    assert sent["id"] == batch["id"] and sent["status"] == "sent" and sent["sent_count"] == 3

    owners = await _owner_members(bf, bf.backfill)
    assert len(owners) == 3 and {m["household_id"] for m in owners} == set(bf.backfill)
    assert all(m["status"] == "invited" and m["invite"]["status"] == "pending" for m in owners)
    assert all(m["invite"]["invited_by"]["type"] == "staff" for m in owners)
    assert await _invited_events(bf.org, [m["id"] for m in owners]) == 3
    for h in await _households(bf.ectx):
        if h["id"] in bf.backfill:
            assert h["onboarding"] == {"source": "bast_backfill", "invite_batch_id": batch["id"]}

    again = await _send(client, world, bf, batch["id"])  # kirim ulang batch `sent`: tanpa efek
    assert again.status_code == 200 and again.json()["status"] == "sent" and again.json()["sent_count"] == 3
    assert len(await _owner_members(bf, bf.backfill)) == 3


async def test_batch_idempotency_key_replays_send(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill[:1])).json()
    h = _h(world.a.owner_token)
    url = f"{BASE}/estates/{bf.estate_id}/invite-batches/{batch['id']}/send"
    r1 = await client.post(url, json={}, headers=h)
    r2 = await client.post(url, json={}, headers=h)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    no_key = await client.post(url, json={}, headers=auth(world.a.owner_token))
    assert no_key.status_code == 428


async def test_batch_rejects_live_or_foreign_household(client, world_bf, world):
    bf = world_bf
    foreign = world.b.household_ids[0]
    other_estate = world.a.household_ids[0]  # org A, kawasan lain
    unknown = "tidak-ada-" + secrets.token_hex(4)
    ids = [bf.backfill[0], bf.live, foreign, other_estate, unknown]  # `live`: undangan pemilik terbuka
    r = await _create_batch(client, world, bf, ids)
    assert r.status_code == 422, r.text
    body = r.json()
    assert r.headers["content-type"].startswith("application/problem+json")
    assert body["code"] == "invalid_request" and body["invalid_ids"] == ids[1:]
    assert "context" not in body and "estate_id" not in str(body["invalid_ids"])

    assert (
        await client.post(  # daftar kosong, ganda tidak diterima diam-diam
            f"{BASE}/estates/{bf.estate_id}/invite-batches",
            json={"household_ids": []},
            headers=_h(world.a.owner_token),
        )
    ).status_code == 400
    assert not await repo.scoped(INVITE_BATCHES, bf.ectx).find()  # tidak ada batch yang tersimpan

    # sudah punya undangan pemilik terbuka -> ditolak; bukan `pending_activation` -> ditolak
    first = (await _create_batch(client, world, bf, [bf.backfill[0]])).json()
    assert (await _send(client, world, bf, first["id"])).status_code == 200
    again = await _create_batch(client, world, bf, [bf.backfill[0], bf.backfill[1]])
    assert again.status_code == 422 and again.json()["invalid_ids"] == [bf.backfill[0]]

    ectx = bf.ectx
    hh = await repo.scoped(HOUSEHOLDS, ectx).get(bf.backfill[1])
    await tx.run_in_transaction(
        lambda s: transitions.transition(
            repo.scoped(HOUSEHOLDS, ectx),
            hh["id"],
            field="status",
            from_states=["pending_activation"],
            to_state="suspended",
            expected_version=hh["version"],
            session=s,
        )
    )
    susp = await _create_batch(client, world, bf, [bf.backfill[1], bf.backfill[2]])
    assert susp.status_code == 422 and susp.json()["invalid_ids"] == [bf.backfill[1]]


async def test_batch_resume_after_crash(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill)).json()
    with failpoint("invite_batch.after_household"):
        crashed = await _send(client, world, bf, batch["id"])
    assert crashed.status_code == 500
    stored = await repo.scoped(INVITE_BATCHES, bf.ectx).get(batch["id"])
    assert stored["status"] == "sending"
    assert len(await _owner_members(bf, bf.backfill)) == 1  # household ke-1 sudah diundang

    resumed = await _send(client, world, bf, batch["id"])
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "sent" and resumed.json()["sent_count"] == 3
    owners = await _owner_members(bf, bf.backfill)
    assert len(owners) == 3 and len({m["household_id"] for m in owners}) == 3  # tanpa undangan ganda
    assert await _invited_events(bf.org, [m["id"] for m in owners]) == 3


@pytest.mark.concurrency("manager.v1.invite-batches.send")
async def test_concurrent_send_no_duplicate_invites(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill)).json()
    rs = await asyncio.gather(*[_send(client, world, bf, batch["id"]) for _ in range(5)])
    assert [r.status_code for r in rs] == [200] * 5, [r.text for r in rs]
    assert {r.json()["status"] for r in rs} == {"sent"}
    assert {r.json()["sent_count"] for r in rs} == {3}
    owners = await _owner_members(bf, bf.backfill)
    assert len(owners) == 3 and len({m["household_id"] for m in owners}) == 3
    assert await _invited_events(bf.org, [m["id"] for m in owners]) == 3


async def test_send_batch_of_other_estate_or_unknown_is_404(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill[:1])).json()
    ctx2, _, estate2 = await _estate(bf.org)
    r = await client.post(
        f"{BASE}/estates/{estate2}/invite-batches/{batch['id']}/send",
        json={},
        headers=_h(world.a.owner_token),
    )
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert (await _send(client, world, bf, "tidak-ada")).status_code == 404
    assert await _owner_members(bf, bf.backfill[:1]) == []


async def test_invite_batch_list_scoped_filtered_newest_first(client, world_bf, world):
    """T15-I1: layar pengelola memuat ulang batch `draft`/`sending` agar kirim bisa dilanjutkan."""
    bf = world_bf
    url = f"{BASE}/estates/{bf.estate_id}/invite-batches"
    ro = _h(world.a.owner_token, idem=False)
    sent = (await _create_batch(client, world, bf, bf.backfill[:1])).json()
    assert (await _send(client, world, bf, sent["id"])).status_code == 200
    sending = (await _create_batch(client, world, bf, bf.backfill[1:2])).json()
    with failpoint("invite_batch.after_household"):
        assert (await _send(client, world, bf, sending["id"])).status_code == 500
    draft = (await _create_batch(client, world, bf, bf.backfill[2:])).json()

    everything = await client.get(url, headers=ro)
    assert everything.status_code == 200, everything.text
    items = everything.json()["items"]
    assert [b["id"] for b in items] == [draft["id"], sending["id"], sent["id"]]  # terbaru dulu
    assert [b["status"] for b in items] == ["draft", "sending", "sent"]
    assert set(items[0]) == {"id", "estate_id", "household_ids", "status", "sent_count", "version"}
    for status, want in (("draft", draft), ("sending", sending), ("sent", sent)):
        r = await client.get(url, params={"status": status}, headers=ro)
        assert r.status_code == 200 and [b["id"] for b in r.json()["items"]] == [want["id"]], status
    assert (await client.get(url, params={"status": "batal"}, headers=ro)).status_code == 400

    _, _, estate2 = await _estate(bf.org)  # kawasan lain di org yang sama: batch tidak ikut
    other = await client.get(f"{BASE}/estates/{estate2}/invite-batches", headers=ro)
    assert other.status_code == 200 and other.json()["items"] == []


# --- daftar dan detail ---------------------------------------------------------------------------


async def test_households_list_pagination(client, world_bf, world):
    bf = world_bf
    url = f"{BASE}/estates/{bf.estate_id}/households"
    h = _h(world.a.owner_token, idem=False)
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        q = {"limit": 3, **({"cursor": cursor} if cursor else {})}
        r = await client.get(url, params=q, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"items", "next_cursor"} and len(body["items"]) <= 3
        seen += [i["id"] for i in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert pages == 2 and seen == sorted(seen) and set(seen) == {*bf.backfill, bf.live}
    full = (await client.get(url, headers=h)).json()  # bawaan 50, tanpa halaman lanjutan
    assert [i["id"] for i in full["items"]] == seen and full["next_cursor"] is None

    item = full["items"][0]
    assert {"id", "unit_id", "unit_code", "status", "occupancy", "ipl_start_period", "onboarding"} <= set(
        item
    )
    assert "members" not in item

    r = await client.get(url, params={"status": "pending_activation"}, headers=h)
    assert {i["id"] for i in r.json()["items"]} == {*bf.backfill, bf.live}
    r = await client.get(url, params={"status": "suspended"}, headers=h)
    assert r.json() == {"items": [], "next_cursor": None}
    for bad in ({"limit": 0}, {"limit": 101}, {"status": "aneh"}):
        r = await client.get(url, params=bad, headers=h)
        assert r.status_code == 400, bad
    assert (await client.get(url, params={"limit": 100}, headers=h)).status_code == 200


async def test_household_detail_masks_phone(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill[:1])).json()
    assert (await _send(client, world, bf, batch["id"])).status_code == 200
    r = await client.get(f"{BASE}/households/{bf.backfill[0]}", headers=_h(world.a.owner_token, idem=False))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == bf.backfill[0] and body["estate_id"] == bf.estate_id
    (member,) = body["members"]
    assert member["phone_masked"] == "+62812****7890"
    assert member["role"] == "owner" and member["status"] == "invited" and member["full_name"]
    assert "phone_e164" not in r.text and not _has_raw_phone(body)
    assert not _walk_keys(body) & {"_id", "history", "created_by"}

    empty = (
        await client.get(f"{BASE}/households/{bf.backfill[1]}", headers=_h(world.a.owner_token, idem=False))
    ).json()
    assert empty["members"] == []


def _walk_keys(node) -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            out.add(k)
            out |= _walk_keys(v)
    elif isinstance(node, list):
        for v in node:
            out |= _walk_keys(v)
    return out


def _has_raw_phone(node) -> bool:
    import re

    return re.search(r"\+62\d{8,}", str(node)) is not None


async def test_no_response_leaks_raw_phone(client, world_bf, world):
    bf = world_bf
    batch = (await _create_batch(client, world, bf, bf.backfill)).json()
    assert (await _send(client, world, bf, batch["id"])).status_code == 200
    h = _h(world.a.owner_token, idem=False)
    texts = [(await client.get(f"{BASE}/estates/{bf.estate_id}/households", headers=h)).text]
    for hid in bf.backfill:
        texts.append((await client.get(f"{BASE}/households/{hid}", headers=h)).text)
    texts.append((await client.get(f"{BASE}/estates/{bf.estate_id}/pending-links", headers=h)).text)
    for t in texts:
        assert "phone_e164" not in t and not _has_raw_phone(t), t[:200]
    assert any("+62812****7890" in t for t in texts)


# --- suspend dan reinstate -----------------------------------------------------------------------


async def _set_status(bf: BF, hid: str, frm: str, to: str) -> dict:
    """Transisi langsung di luar rute pengelola (penerimaan pemilik, pembatalan BAST)."""
    hh = await repo.scoped(HOUSEHOLDS, bf.ectx).get(hid)
    return await tx.run_in_transaction(
        lambda s: transitions.transition(
            repo.scoped(HOUSEHOLDS, bf.ectx),
            hid,
            field="status",
            from_states=[frm],
            to_state=to,
            expected_version=hh["version"],
            session=s,
        )
    )


async def test_suspend_reinstate_rules(client, world_bf, world):
    bf = world_bf
    h = world.a.owner_token
    hid = bf.backfill[0]
    url = f"{BASE}/households/{hid}"
    pending = (await client.get(url, headers=_h(h, idem=False))).json()
    refused = await client.post(
        f"{url}/suspend", json={"reason": LONG_REASON, "version": pending["version"]}, headers=_h(h)
    )
    assert refused.status_code == 409 and refused.json()["code"] == "illegal_transition"  # I-2: belum aktif
    assert (await repo.scoped(HOUSEHOLDS, bf.ectx).get(hid))["version"] == pending["version"]

    batch = (await _create_batch(client, world, bf, [hid])).json()
    assert (await _send(client, world, bf, batch["id"])).status_code == 200
    (owner,) = await _owner_members(bf, [hid])
    await _activate_member(bf, owner)
    cur = await _set_status(bf, hid, "pending_activation", "active")  # pemilik menerima

    short = await client.post(
        f"{url}/suspend", json={"reason": "pendek", "version": cur["version"]}, headers=_h(h)
    )
    assert short.status_code == 400
    stale = await client.post(
        f"{url}/suspend", json={"reason": LONG_REASON, "version": cur["version"] + 5}, headers=_h(h)
    )
    assert stale.status_code == 409 and stale.json()["code"] == "state_conflict"
    s = await client.post(
        f"{url}/suspend", json={"reason": LONG_REASON, "version": cur["version"]}, headers=_h(h)
    )
    assert s.status_code == 200, s.text
    sus = s.json()
    assert (
        sus["status"] == "suspended"
        and sus["status_reason"] == LONG_REASON
        and sus["version"] == cur["version"] + 1
        and sus["owner_invite_open"] is True
    )

    again = await client.post(
        f"{url}/suspend", json={"reason": LONG_REASON, "version": sus["version"]}, headers=_h(h)
    )
    assert again.status_code == 409 and again.json()["code"] == "illegal_transition"

    # BAST batal saat belum aktif (`pending_activation -> suspended`), tanpa anggota pemilik -> 422, tetap
    hid3 = bf.backfill[2]
    s3 = await _set_status(bf, hid3, "pending_activation", "suspended")
    no_owner = await client.post(
        f"{BASE}/households/{hid3}/reinstate",
        json={"reason": LONG_REASON, "version": s3["version"]},
        headers=_h(h),
    )
    assert no_owner.status_code == 422 and no_owner.json()["code"] == "invalid_request"
    stored = await repo.scoped(HOUSEHOLDS, bf.ectx).get(hid3)
    assert stored["status"] == "suspended" and stored["version"] == s3["version"]

    # pemilik masih `invited` -> belum cukup
    hid2 = bf.backfill[1]
    batch = (await _create_batch(client, world, bf, [hid2])).json()
    assert (await _send(client, world, bf, batch["id"])).status_code == 200
    s2 = await _set_status(bf, hid2, "pending_activation", "suspended")
    r = await client.post(
        f"{BASE}/households/{hid2}/reinstate",
        json={"reason": LONG_REASON, "version": s2["version"]},
        headers=_h(h),
    )
    assert r.status_code == 422, r.text

    (owner,) = await _owner_members(bf, [hid2])
    await _activate_member(bf, owner)
    ok = await client.post(
        f"{BASE}/households/{hid2}/reinstate",
        json={"reason": LONG_REASON, "version": s2["version"]},
        headers=_h(h),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "active" and ok.json()["status_reason"] == LONG_REASON
    assert ok.json()["owner_invite_open"] is True

    not_suspended = await client.post(
        f"{BASE}/households/{hid2}/reinstate",
        json={"reason": LONG_REASON, "version": ok.json()["version"]},
        headers=_h(h),
    )
    assert not_suspended.status_code == 409 and not_suspended.json()["code"] == "illegal_transition"


async def test_reinstate_refused_when_ownership_ended(client, world_bf, world):
    """Rumah tangga yang ditangguhkan karena BAST batal tidak boleh dihidupkan lagi lewat pengelola."""
    from estate.identity.household_models import OWNERSHIPS

    bf = world_bf
    hid = bf.backfill[2]
    batch = (await _create_batch(client, world, bf, [hid])).json()
    await _send(client, world, bf, batch["id"])
    (owner,) = await _owner_members(bf, [hid])
    await _activate_member(bf, owner)
    hh = await repo.scoped(HOUSEHOLDS, bf.ectx).get(hid)
    own = await repo.scoped(OWNERSHIPS, bf.ectx).get(hh["ownership_id"])

    async def end(s):
        await transitions.transition(
            repo.scoped(OWNERSHIPS, bf.ectx),
            own["id"],
            field="status",
            from_states=["active"],
            to_state="ended",
            expected_version=own["version"],
            session=s,
        )
        await transitions.transition(
            repo.scoped(HOUSEHOLDS, bf.ectx),
            hid,
            field="status",
            from_states=["pending_activation"],
            to_state="suspended",
            expected_version=hh["version"],
            session=s,
        )

    await tx.run_in_transaction(end)
    cur = await repo.scoped(HOUSEHOLDS, bf.ectx).get(hid)
    r = await client.post(
        f"{BASE}/households/{hid}/reinstate",
        json={"reason": LONG_REASON, "version": cur["version"]},
        headers=_h(world.a.owner_token),
    )
    assert r.status_code == 422


# --- tautan tertunda -----------------------------------------------------------------------------


async def test_pending_links_listed_by_estate_project(client, world, world_bf):
    import indexes

    assert await indexes.ensure_handover_issued_unique()
    org = world.a.org_id
    ctx, project_id, estate_id = await _estate(org, with_scope=False)
    unit_id = await make_bast_unit(org, project_id, phone=_phone())
    h = await he.issue(org, unit_id, "uji", override=True, override_reason=REASON)
    await _drain(org)
    token = world.a.owner_token
    r = await client.get(f"{BASE}/estates/{estate_id}/pending-links", headers=_h(token, idem=False))
    assert r.status_code == 200, r.text
    (link,) = r.json()["items"]
    assert link["handover_id"] == h["id"] and link["reason"] == "no_scope"
    assert link["unit_code"].startswith("BAST-") and link["created_at"] and link["id"]
    assert set(link) == {"id", "handover_id", "unit_code", "reason", "detail", "created_at"}

    other = await client.get(  # kawasan lain di org yang sama tidak melihatnya
        f"{BASE}/estates/{world_bf.estate_id}/pending-links", headers=_h(token, idem=False)
    )
    assert other.status_code == 200 and other.json() == {"items": []}

    # cakupan baru memproses ulang tautan -> `resolved`, tidak lagi tampil
    await tx.run_in_transaction(lambda s: setup_service.create_scope(ctx, estate_id, None, session=s))
    await _drain(org)
    r = await client.get(f"{BASE}/estates/{estate_id}/pending-links", headers=_h(token, idem=False))
    assert r.json() == {"items": []}


# --- otorisasi -----------------------------------------------------------------------------------


async def _users(org_id: str) -> dict:
    from db import db

    out = {}
    async for u in db.users.find({"org_id": org_id}, {"_id": 0}):
        out.setdefault(u["role"], u)
    return out


def _su(u: dict) -> staff_auth.StaffUser:
    return staff_auth.StaffUser(user_id=u["id"], org_id=u["org_id"], roles=frozenset({u["role"]}), raw=u)


async def test_require_household_staff_unit(world_bf, world):
    bf = world_bf
    users = await _users(world.a.org_id)
    owner, sales = _su(users["owner"]), _su(users["sales"])
    hid = bf.backfill[0]
    dep = deps.require_household_staff("pengelola_admin", write=False)

    got = await dep(hid=hid, user=owner)
    assert got.user is owner and got.estate_id == bf.estate_id
    with pytest.raises(errors.Forbidden):
        await dep(hid=hid, user=sales)

    ctx = repo.Ctx(org_id=bf.org, actor=SYSTEM)
    item = setup_service.AssignmentIn(user_id=sales.user_id, roles=["pengelola_admin"])
    await tx.run_in_transaction(lambda s: setup_service.put_staff(ctx, bf.estate_id, [item], session=s))
    assert (await dep(hid=hid, user=sales)).estate_id == bf.estate_id
    with pytest.raises(errors.Forbidden):
        await deps.require_household_staff("satpam", write=False)(hid=hid, user=sales)
    with pytest.raises(errors.NotFound):
        await dep(hid="tidak-ada", user=sales)
    with pytest.raises(errors.NotFound):
        await dep(hid=world.b.household_ids[0], user=owner)  # rumah tangga org lain
    other_org_owner = _su((await _users(world.b.org_id))["owner"])
    with pytest.raises(errors.NotFound):
        await dep(hid=hid, user=other_org_owner)


async def test_assigned_staff_can_use_household_routes(client, world_bf, world):
    bf = world_bf
    users = await _users(world.a.org_id)
    ctx = repo.Ctx(org_id=bf.org, actor=SYSTEM)
    item = setup_service.AssignmentIn(user_id=users["sales"]["id"], roles=["pengelola_admin"])
    await tx.run_in_transaction(lambda s: setup_service.put_staff(ctx, bf.estate_id, [item], session=s))
    tok = world.a.staff_token
    r = await client.get(f"{BASE}/estates/{bf.estate_id}/households", headers=_h(tok, idem=False))
    assert r.status_code == 200
    batch = await _create_batch(client, world, bf, bf.backfill[:1])
    assert batch.status_code == 201
    sent = await _send(client, world, bf, batch.json()["id"], token=tok)
    assert sent.status_code == 200 and sent.json()["sent_count"] == 1
    d = await client.get(f"{BASE}/households/{bf.backfill[0]}", headers=_h(tok, idem=False))
    assert d.status_code == 200
    await tx.run_in_transaction(lambda s: setup_service.put_staff(ctx, bf.estate_id, [], session=s))


async def test_disabled_estate_gives_503_before_household_lookup(client, world_bf, world):
    bf = world_bf
    await flags.disable(world.a.org_id, SYSTEM)
    try:
        tok = world.a.owner_token
        foreign = world.b.household_ids[0]
        for method, path, body in (
            ("GET", f"/households/{foreign}", None),
            ("GET", "/households/tidak-ada", None),
            ("POST", f"/households/{foreign}/suspend", {"reason": LONG_REASON, "version": 1}),
            ("POST", "/households/tidak-ada/reinstate", {"reason": LONG_REASON, "version": 1}),
            ("GET", f"/estates/{world.b.estate_id}/households", None),
            ("GET", "/estates/tidak-ada/pending-links", None),
            ("GET", "/estates/tidak-ada/invite-batches", None),
            ("POST", "/estates/tidak-ada/invite-batches", {"household_ids": ["x"]}),
            ("POST", f"/estates/{bf.estate_id}/invite-batches/tidak-ada/send", {}),
        ):
            r = await client.request(method, BASE + path, json=body, headers=_h(tok, idem=method == "POST"))
            assert r.status_code == 503 and r.json()["code"] == "estate_disabled", f"{method} {path}"
    finally:
        await enable(world.a)


async def test_cross_org_household_routes_are_404(client, world_bf, world):
    await enable(world.b)
    hb = world.b.owner_token
    hid = world_bf.backfill[0]
    for method, path, body in (
        ("GET", f"/households/{hid}", None),
        ("POST", f"/households/{hid}/suspend", {"reason": LONG_REASON, "version": 1}),
        ("POST", f"/households/{hid}/reinstate", {"reason": LONG_REASON, "version": 1}),
        ("GET", f"/estates/{world_bf.estate_id}/households", None),
        ("GET", f"/estates/{world_bf.estate_id}/pending-links", None),
        ("GET", f"/estates/{world_bf.estate_id}/invite-batches", None),
        ("POST", f"/estates/{world_bf.estate_id}/invite-batches", {"household_ids": [hid]}),
    ):
        r = await client.request(method, BASE + path, json=body, headers=_h(hb, idem=method == "POST"))
        assert r.status_code == 404, f"{method} {path}: {r.status_code}"
    assert await _owner_members(world_bf, world_bf.backfill) == []


def test_service_module_exports():
    assert callable(household_service.create_invite_batch) and callable(household_service.send_invite_batch)
    assert callable(household_service.suspend_household) and callable(household_service.reinstate_household)


async def test_reused_idempotency_key_on_other_batch_is_422(client, world_bf, world):
    bf = world_bf
    one = (await _create_batch(client, world, bf, bf.backfill[:1])).json()
    two = (await _create_batch(client, world, bf, bf.backfill[1:2])).json()
    h = _h(world.a.owner_token)
    r1 = await client.post(
        f"{BASE}/estates/{bf.estate_id}/invite-batches/{one['id']}/send", json={}, headers=h
    )
    assert r1.status_code == 200
    r2 = await client.post(
        f"{BASE}/estates/{bf.estate_id}/invite-batches/{two['id']}/send", json={}, headers=h
    )
    assert r2.status_code == 422 and r2.json()["code"] == "idempotency_key_reused"
    assert await _owner_members(bf, bf.backfill[1:2]) == []
    # suspend: kunci sama untuk rumah tangga lain (hanya rumah tangga `active` yang bisa ditangguhkan)
    cur = await _set_status(bf, bf.backfill[2], "pending_activation", "active")
    hk = _h(world.a.owner_token)
    body = {"reason": LONG_REASON, "version": cur["version"]}
    assert (
        await client.post(f"{BASE}/households/{bf.backfill[2]}/suspend", json=body, headers=hk)
    ).status_code == 200
    other = await client.post(f"{BASE}/households/{bf.backfill[0]}/suspend", json=body, headers=hk)
    assert other.status_code == 422 and other.json()["code"] == "idempotency_key_reused"
