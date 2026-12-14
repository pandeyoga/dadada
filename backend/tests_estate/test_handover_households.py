"""BAST -> rumah tangga lewat cakupan, tautan tertunda, rekonsiliasi BAST lama (Task 8)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import handover_engine as he
import pytest
import pytest_asyncio
from estate import jobs
from estate.identity import auth_service, household_service, member_service, roles, service, setup_service
from estate.identity.household_models import (
    HOUSEHOLDS,
    MEMBERS,
    OCCUPANCY,
    OWNERSHIPS,
    PENDING_LINKS,
    PERSONS,
    HouseholdMember,
    Person,
)
from estate.identity.models import ESTATES, Estate, EstatePatch
from estate_world import make_bast_unit
from helpers import STAFF, auth, key
from platform_data import bizdate, collections, flags, outbox, repo, specs, transitions, tx
from platform_data.repo import Ctx
from platform_data.schema import ActorRef

pytestmark = pytest.mark.usefixtures("schema")

SYS = ActorRef(type="system", id="uji")
REASON = "uji otomatis F2"
CANCEL_REASON = "batal uji otomatis F2"


@dataclass
class HH:
    org: str
    ctx: Ctx
    project_id: str
    estate_id: str
    scope_id: str | None

    @property
    def ectx(self) -> Ctx:
        return replace(self.ctx, estate_id=self.estate_id)


async def _make_estate(org: str, *, with_scope: bool = True) -> HH:
    """Proyek legacy baru + kawasan `setup` (+ cakupan proyek utuh) di `org`."""
    from core_utils import new_id
    from db import db

    project_id, tag = new_id(), secrets.token_hex(3).upper()
    project = {"id": project_id, "org_id": org, "name": f"Proyek {tag}", "code": f"H{tag}"}
    await db.projects.insert_one(project)
    ctx = Ctx(org_id=org, actor=SYS)
    data = Estate(project_id=project_id, code=f"HH-{tag}", name="Kawasan HH", kind="perumahan")
    est = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))
    scope_id = None
    if with_scope:
        scope = await tx.run_in_transaction(
            lambda s: setup_service.create_scope(ctx, est["id"], None, session=s)
        )
        scope_id = scope["id"]
    return HH(org, ctx, project_id, est["id"], scope_id)


@pytest_asyncio.fixture
async def hh_world(world):
    """Kawasan baru di org A (estate menyala) dengan cakupan proyek utuh."""
    import indexes

    assert await indexes.ensure_handover_issued_unique()
    return await _make_estate(world.a.org_id)


async def _issue(org: str, unit_id: str, **kw) -> dict:
    return await he.issue(org, unit_id, "uji", override=True, override_reason=REASON, **kw)


async def _drain(org: str) -> None:
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[org]) == 0:
            return


async def _event(org: str, dedup: str) -> dict | None:
    return await collections.raw(specs.OUTBOX_EVENTS).find_one(
        {"dedup_key": outbox.stored_dedup_key(org, dedup)}, {"_id": 0}
    )


async def _events_for(org: str, agg_id: str) -> list[dict]:
    coll = collections.raw(specs.OUTBOX_EVENTS)
    return await coll.find({"org_id": org, "aggregate.id": agg_id}, {"_id": 0}).to_list(None)


async def _assert_done(org: str, agg_id: str) -> None:
    evs = await _events_for(org, agg_id)
    assert evs and all(e["status"] == "done" for e in evs), [(e["topic"], e.get("last_error")) for e in evs]


async def _find(spec, ctx: Ctx, flt: dict) -> list[dict]:
    return await repo.scoped(spec, ctx).find(flt)


async def _households(hh: HH, unit_id: str) -> list[dict]:
    return await repo.scoped(HOUSEHOLDS, hh.ectx).find({"unit_id": unit_id}, sort=[("created_at", 1)])


async def _open_households(hh: HH, unit_id: str) -> list[dict]:
    flt = {"unit_id": unit_id, "status": {"$in": ["pending_activation", "active", "suspended"]}}
    return await _find(HOUSEHOLDS, hh.ectx, flt)


async def _buyer(org: str, unit_id: str) -> dict:
    from db import db

    unit = await db.units.find_one({"id": unit_id, "org_id": org})
    return await db.customers.find_one({"org_id": org, "deal_id": unit["deal_id"]}, {"_id": 0})


async def _rebuy(org: str, unit_id: str, project_id: str) -> dict:
    """Unit dijual ulang ke pembeli lain (deal + lead + pelanggan baru bernomor HP lain)."""
    from core_utils import new_id
    from db import db

    tag = secrets.token_hex(3).upper()
    phone = f"+6287{secrets.randbelow(10**9):09d}"
    lead_id, deal_id = new_id(), new_id()
    await db.leads.insert_one({"id": lead_id, "org_id": org, "name": f"Pembeli Lain {tag}", "phone": phone})
    await db.deals.insert_one(
        {"id": deal_id, "org_id": org, "lead_id": lead_id, "unit_id": unit_id, "project_id": project_id}
    )
    cust = {"id": new_id(), "org_id": org, "name": f"Pembeli Lain {tag}", "phone": phone,
            "lead_id": lead_id, "deal_id": deal_id}
    await db.customers.insert_one(dict(cust))
    await db.units.update_one({"id": unit_id, "org_id": org}, {"$set": {"deal_id": deal_id}})
    return cust


async def _activate(ctx: Ctx, spec, doc: dict, frm: str = "invited") -> dict:
    r = repo.scoped(spec, ctx)
    return await tx.run_in_transaction(
        lambda s: transitions.transition(
            r,
            doc["id"],
            field="status",
            from_states=[frm],
            to_state="active",
            expected_version=doc["version"],
            session=s,
        )
    )


async def _active_member(hh: HH, household: dict, role: str = "adult_member") -> dict:
    """Anggota non-pemilik `active` (lewat repo + transisi, seperti penulis anggota)."""

    async def fn(s):
        p = await repo.scoped(PERSONS, hh.ctx).insert(
            Person(full_name="Anggota Dewasa", phone_e164=f"+6285{secrets.randbelow(10**9):09d}"), session=s
        )
        members = repo.scoped(MEMBERS, hh.ectx)
        m = await members.insert(
            HouseholdMember(
                household_id=household["id"],
                unit_id=household["unit_id"],
                person_id=p["id"],
                role=role,
                resides=True,
                permissions=["sos.send"],
                status="invited",
            ),
            session=s,
        )
        return await transitions.transition(
            members,
            m["id"],
            field="status",
            from_states=["invited"],
            to_state="active",
            expected_version=m["version"],
            session=s,
        )

    return await tx.run_in_transaction(fn)


async def _enable(org: str) -> None:
    await tx.run_in_transaction(lambda s: flags.enable(org, STAFF, session=s))


async def _bast_household(hh: HH, **issue_kw) -> tuple[str, dict, dict]:
    """Unit + BAST live yang sudah diproses: (unit_id, handover, rumah tangga)."""
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    h = await _issue(hh.org, unit_id, **issue_kw)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (household,) = await _households(hh, unit_id)
    return unit_id, h, household


# --- uji wajib (brief Task 8) ----------------------------------------------------------------


async def test_live_bast_creates_household_and_owner_invite(hh_world):
    hh = hh_world
    unit_id, h, household = await _bast_household(hh)
    cust = await _buyer(hh.org, unit_id)

    (person,) = await _find(PERSONS, hh.ctx, {"phone_e164": cust["phone"]})
    assert person["customer_id"] == cust["id"] and person["full_name"] == cust["name"]
    assert person["is_minor"] is False and person["guardian_person_ids"] == []

    (own,) = await _find(OWNERSHIPS, hh.ectx, {"unit_id": unit_id})
    assert own["status"] == "active" and own["basis"] == "bast_developer"
    assert own["handover_id"] == h["id"] and own["valid_from"] == h["handed_over_at"]
    assert own["parties"] == [{"person_id": person["id"], "role": "owner", "share_bp": None}]
    assert own["created_by"] == {"type": "system", "id": "handover"}

    assert household["status"] == "pending_activation" and household["ownership_id"] == own["id"]
    assert household["onboarding"] == {"source": "bast_live", "invite_batch_id": None}
    assert household["bill_to"] == {"type": "owner", "person_id": person["id"], "name_snapshot": cust["name"]}
    assert household["occupancy"] == "unknown" and household["started_on"] == h["handed_over_at"]
    assert household["unit_code"] and household["estate_id"] == hh.estate_id
    nxt = bizdate.next_period(bizdate.period_of(h["handed_over_at"]))
    assert household["ipl_start_period"] == nxt

    (member,) = await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})
    assert member["role"] == "owner" and member["status"] == "invited" and member["resides"] is True
    assert member["person_id"] == person["id"] and member["unit_id"] == unit_id
    bounds = roles.role_bounds("owner", resides=True, bill_to_type="owner")
    assert set(member["permissions"]) == bounds and len(member["permissions"]) == len(bounds)
    inv = member["invite"]
    assert inv["status"] == "pending" and inv["invited_by"] == {"type": "system", "id": "handover"}
    left = inv["expires_at"] - bizdate.now_utc()
    assert timedelta(hours=71) < left <= timedelta(hours=72)

    ev = await _event(hh.org, f"member.invited:{member['id']}:1")
    assert ev is not None and ev["topic"] == "member.invited"
    assert ev["payload"]["member_id"] == member["id"] and ev["payload"]["household_id"] == household["id"]
    assert await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]}) == []


async def test_ipl_start_period_month_after_local_bast(hh_world):
    # BAST 23:30 WIB 31 Januari dicatat 31 Januari (Task 7, R17) -> IPL mulai Februari.
    assert he.today_str(datetime(2026, 1, 31, 16, 30, tzinfo=UTC)) == "2026-01-31"
    assert household_service.ipl_start_period("2026-01-31", None) == "2026-02"
    assert household_service.ipl_start_period("2026-12-31", None) == "2027-01"
    _, _, household = await _bast_household(hh_world, handed_over_at="2026-01-31")
    assert household["ipl_start_period"] == "2026-02" and household["started_on"] == "2026-01-31"


async def test_go_live_period_later_wins(hh_world):
    hh = hh_world
    est = await repo.scoped(ESTATES, hh.ctx).get(hh.estate_id)
    await tx.run_in_transaction(
        lambda s: service.patch_estate(
            hh.ctx, hh.estate_id, EstatePatch(go_live_period="2026-06"), est["version"], session=s
        )
    )
    assert household_service.ipl_start_period("2026-01-31", "2026-06") == "2026-06"
    assert household_service.ipl_start_period("2026-07-01", "2026-06") == "2026-08"
    _, _, household = await _bast_household(hh, handed_over_at="2026-01-31")
    assert household["ipl_start_period"] == "2026-06"


async def test_unscoped_bast_pending_then_relinked_as_backfill(world):
    import indexes

    assert await indexes.ensure_handover_issued_unique()
    hh = await _make_estate(world.a.org_id, with_scope=False)
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    h = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "open" and link["reason"] == "no_scope"
    assert (link["unit_id"], link["project_id"], link["cluster_id"]) == (unit_id, hh.project_id, None)
    assert await _households(hh, unit_id) == []

    await tx.run_in_transaction(lambda s: setup_service.create_scope(hh.ctx, hh.estate_id, None, session=s))
    await _drain(hh.org)
    # relink menyentuh tautan dulu (versi + 1), lalu memakai versi itu di kuncinya
    relink = await _event(hh.org, f"handover:{h['id']}:issued:relink:{link['version'] + 1}")
    assert relink is not None and relink["status"] == "done" and relink["payload"]["source"] == "relink"
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "resolved"
    (household,) = await _households(hh, unit_id)
    assert household["onboarding"]["source"] == "bast_backfill"
    assert household["status"] == "pending_activation"
    assert await _find(MEMBERS, hh.ectx, {"household_id": household["id"]}) == []


async def test_old_bast_via_reconcile_is_backfill_no_invite(world):
    import indexes

    assert await indexes.ensure_handover_issued_unique()
    org = f"org-hh-old-{secrets.token_hex(4)}"
    hh = await _make_estate(org)
    unit_id = await make_bast_unit(org, hh.project_id)
    h = await _issue(org, unit_id)  # estate mati: hook tidak mencatat event
    assert await _events_for(org, h["id"]) == []
    await _enable(org)
    assert await jobs.reconcile_handovers_once(org) == 1
    ev = await _event(org, f"handover:{h['id']}:issued")
    assert ev["topic"] == "handover.issued" and ev["payload"]["source"] == "reconcile"
    await _drain(org)
    await _assert_done(org, h["id"])
    (household,) = await _households(hh, unit_id)
    assert household["onboarding"]["source"] == "bast_backfill"
    assert await _find(MEMBERS, hh.ectx, {"household_id": household["id"]}) == []
    assert await jobs.reconcile_handovers_once(org) == 0  # idempoten
    assert await jobs.reconcile_handovers_once(world.b.org_id) == 0  # org lain tidak tersentuh


async def test_missing_phone_pending_link(hh_world):
    from db import db

    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    unit = await db.units.find_one({"id": unit_id})
    deal = await db.deals.find_one({"id": unit["deal_id"]})
    await db.customers.update_one({"deal_id": deal["id"], "org_id": hh.org}, {"$set": {"phone": None}})
    await db.leads.update_one({"id": deal["lead_id"], "org_id": hh.org}, {"$set": {"phone": ""}})
    h = await _issue(hh.org, unit_id)
    assert not h["buyer_phone"]
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "open" and link["reason"] == "no_party_phone"
    assert await _households(hh, unit_id) == []
    assert await _find(OWNERSHIPS, hh.ectx, {"unit_id": unit_id}) == []


async def test_cancel_suspends_and_revokes_non_owner(hh_world):
    hh = hh_world
    unit_id, h, household = await _bast_household(hh)
    adult = await _active_member(hh, household)
    await he.cancel(hh.org, h["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    cancel_ev = await _event(hh.org, f"handover:{h['id']}:cancelled")

    (household,) = await _households(hh, unit_id)
    assert household["status"] == "suspended" and household["status_reason"] == "handover_cancelled"
    assert household["status_event_id"] == cancel_ev["id"]
    (own,) = await _find(OWNERSHIPS, hh.ectx, {"unit_id": unit_id})
    assert own["status"] == "ended" and own["valid_to"] == he.today_str()

    members = {m["role"]: m for m in await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})}
    assert members["adult_member"]["id"] == adult["id"]
    assert members["adult_member"]["status"] == "revoked"
    assert members["adult_member"]["revoked_reason"] == "handover_cancelled"
    assert members["adult_member"]["revoked_by"] == {"type": "system", "id": "handover"}
    assert members["owner"]["status"] == "invited"  # pemilik tetap


async def test_reissue_same_owner_reactivates(hh_world):
    hh = hh_world
    unit_id, h1, household = await _bast_household(hh)
    (owner,) = await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})
    await _activate(hh.ectx, MEMBERS, owner)
    household = await _activate(hh.ectx, HOUSEHOLDS, household, frm="pending_activation")
    await he.cancel(hh.org, h1["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)
    assert (await _open_households(hh, unit_id))[0]["status"] == "suspended"

    h2 = await _issue(hh.org, unit_id)
    assert h2["id"] != h1["id"]
    await _drain(hh.org)
    await _assert_done(hh.org, h2["id"])
    (again,) = await _open_households(hh, unit_id)
    assert again["id"] == household["id"] and again["status"] == "active"
    (own2,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h2["id"]})
    assert own2["status"] == "active" and again["ownership_id"] == own2["id"] != household["ownership_id"]
    (own1,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h1["id"]})
    assert own1["status"] == "ended"
    assert len(await _households(hh, unit_id)) == 1
    members = await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})
    assert [(m["role"], m["status"]) for m in members] == [("owner", "active")]


async def test_reissue_other_buyer_ends_old_household(hh_world):
    hh = hh_world
    unit_id, h1, old = await _bast_household(hh)
    (owner,) = await _find(MEMBERS, hh.ectx, {"household_id": old["id"]})
    await _activate(hh.ectx, MEMBERS, owner)
    await he.cancel(hh.org, h1["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)

    cust2 = await _rebuy(hh.org, unit_id, hh.project_id)
    h2 = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h2["id"])

    rows = {r["id"]: r for r in await _households(hh, unit_id)}
    assert rows[old["id"]]["status"] == "ended" and rows[old["id"]]["ended_on"] == he.today_str()
    (new,) = await _open_households(hh, unit_id)
    assert new["id"] != old["id"] and new["status"] == "pending_activation"
    (person2,) = await _find(PERSONS, hh.ctx, {"phone_e164": cust2["phone"]})
    assert new["bill_to"]["person_id"] == person2["id"]
    (own2,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h2["id"]})
    assert new["ownership_id"] == own2["id"]
    (m2,) = await _find(MEMBERS, hh.ectx, {"household_id": new["id"]})
    assert (m2["role"], m2["status"], m2["person_id"]) == ("owner", "invited", person2["id"])
    (m1,) = await _find(MEMBERS, hh.ectx, {"household_id": old["id"]})
    assert m1["status"] == "revoked" and m1["revoked_reason"] == "household_ended"


async def _accept_owner(hh: HH, household: dict) -> None:
    """Pemilik menerima undangannya lewat `accept_invitation` (login dibuat handler P2 `member.invited`)."""
    (owner,) = await _find(MEMBERS, hh.ectx, {"household_id": household["id"], "role": "owner"})
    person = await repo.scoped(PERSONS, hh.ctx).get(owner["person_id"])
    assert person["portal_user_id"], "login pemilik dibuat handler `member.invited`"
    ctx = auth_service.resident_ctx(hh.org, person["portal_user_id"])
    await tx.run_in_transaction(
        lambda s: member_service.accept_invitation(
            ctx,
            portal_user_id=person["portal_user_id"],
            phone_e164=person["phone_e164"],
            device_id="perangkat-uji",
            member_id=owner["id"],
            consent_text_version=member_service.CONSENT_TEXT_VERSION,
            session=s,
        )
    )


async def _open_occupancy(hh: HH, unit_id: str) -> list[dict]:
    return await _find(OCCUPANCY, hh.ectx, {"unit_id": unit_id, "status": "open"})


async def test_reissue_other_buyer_closes_old_occupancy(hh_world):
    """T11-c: hunian pemilik lama ditutup saat rumah tangganya berakhir (`ends_on = ended_on`), bukan saat
    pemilik baru menerima; setelah pemilik baru menerima, tepat satu hunian terbuka di unit: milik H2."""
    hh = hh_world
    unit_id, h1, old = await _bast_household(hh)
    await _accept_owner(hh, old)
    (occ,) = await _open_occupancy(hh, unit_id)
    assert (occ["household_id"], occ["occupant_type"]) == (old["id"], "owner")
    await he.cancel(hh.org, h1["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)
    assert [o["id"] for o in await _open_occupancy(hh, unit_id)] == [occ["id"]]  # ditangguhkan: tetap

    await _rebuy(hh.org, unit_id, hh.project_id)
    h2 = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h2["id"])
    ended = await repo.scoped(HOUSEHOLDS, hh.ectx).get(old["id"])
    assert ended["status"] == "ended" and ended["ended_on"]
    (closed,) = await _find(OCCUPANCY, hh.ectx, {"household_id": old["id"]})
    assert (closed["status"], closed["ends_on"]) == ("closed", ended["ended_on"])
    assert await _open_occupancy(hh, unit_id) == []  # sebelum pemilik baru menerima

    (new,) = await _open_households(hh, unit_id)
    await _accept_owner(hh, new)
    (cur,) = await _open_occupancy(hh, unit_id)
    want = (new["id"], "owner", he.today_str())
    assert (cur["household_id"], cur["occupant_type"], cur["starts_on"]) == want
    again = await repo.scoped(OCCUPANCY, hh.ectx).get(closed["id"])
    assert (again["ends_on"], again["version"]) == (ended["ended_on"], closed["version"])  # tidak ditimpa
    new = await repo.scoped(HOUSEHOLDS, hh.ectx).get(new["id"])
    assert (new["status"], new["occupancy"]) == ("active", "owner_occupied")


async def test_handler_twice_single_effect(hh_world):
    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    h = await _issue(hh.org, unit_id)
    ev = await _event(hh.org, f"handover:{h['id']}:issued")
    for _ in range(2):
        await tx.run_in_transaction(lambda s: household_service.on_handover_issued(dict(ev), s))
    cust = await _buyer(hh.org, unit_id)
    assert len(await _find(PERSONS, hh.ctx, {"phone_e164": cust["phone"]})) == 1
    assert len(await _find(OWNERSHIPS, hh.ectx, {"unit_id": unit_id})) == 1
    (household,) = await _households(hh, unit_id)
    (member,) = await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})
    assert len([e for e in await _events_for(hh.org, member["id"]) if e["topic"] == "member.invited"]) == 1
    # Event hook yang sama lewat dispatcher: konsumsi pertama, tanpa efek tambahan.
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    assert len(await _households(hh, unit_id)) == 1
    assert len(await _find(MEMBERS, hh.ectx, {"household_id": household["id"]})) == 1


async def test_missed_hook_caught_by_reconcile(hh_world):
    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    h = await _issue(hh.org, unit_id)
    dedup = outbox.stored_dedup_key(hh.org, f"handover:{h['id']}:issued")
    assert (await collections.raw(specs.OUTBOX_EVENTS).delete_one({"dedup_key": dedup})).deleted_count == 1
    await _drain(hh.org)
    assert await _households(hh, unit_id) == []
    assert await jobs.reconcile_handovers_once(hh.org) >= 1
    ev = await _event(hh.org, f"handover:{h['id']}:issued")
    assert ev["payload"] == {"handover_id": h["id"], "unit_id": unit_id, "source": "reconcile"}
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (household,) = await _households(hh, unit_id)
    assert household["onboarding"]["source"] == "bast_live"


# --- uji tambahan ----------------------------------------------------------------------------


async def test_missed_cancel_caught_by_reconcile(hh_world, monkeypatch):
    hh = hh_world
    unit_id, h, _ = await _bast_household(hh)

    async def lost(**_):
        raise RuntimeError("hook BAST hilang (uji)")

    monkeypatch.setattr(outbox, "publish_standalone", lost)
    await he.cancel(hh.org, h["id"], "uji", CANCEL_REASON)
    monkeypatch.undo()
    assert await _event(hh.org, f"handover:{h['id']}:cancelled") is None
    assert await jobs.reconcile_handovers_once(hh.org) >= 1
    ev = await _event(hh.org, f"handover:{h['id']}:cancelled")
    assert ev["topic"] == "handover.cancelled" and ev["payload"]["source"] == "reconcile"
    await _drain(hh.org)
    (own,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h["id"]})
    assert own["status"] == "ended"
    assert (await _households(hh, unit_id))[0]["status"] == "suspended"
    assert (await _event(hh.org, f"handover:{h['id']}:cancelled"))["status"] == "done"


async def test_existing_person_reused_and_customer_linked(hh_world):
    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    cust = await _buyer(hh.org, unit_id)
    persons = repo.scoped(PERSONS, hh.ctx)
    pre = await tx.run_in_transaction(
        lambda s: persons.insert(Person(full_name="Nama Lama", phone_e164=cust["phone"]), session=s)
    )
    h = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (person,) = await _find(PERSONS, hh.ctx, {"phone_e164": cust["phone"]})
    assert person["id"] == pre["id"] and person["customer_id"] == cust["id"]
    (household,) = await _households(hh, unit_id)
    assert household["bill_to"]["person_id"] == pre["id"]


async def test_phone_of_other_customer_is_conflict(hh_world):
    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    cust = await _buyer(hh.org, unit_id)
    persons = repo.scoped(PERSONS, hh.ctx)
    other = Person(
        full_name="Orang Lain", phone_e164=cust["phone"], customer_id=f"cust-lain-{secrets.token_hex(3)}"
    )
    await tx.run_in_transaction(lambda s: persons.insert(other, session=s))
    h = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "open" and link["reason"] == "conflict"
    assert await _households(hh, unit_id) == []


async def test_open_household_of_other_bast_is_conflict(hh_world, monkeypatch):
    """Pembatalan BAST lama belum diproses (hook hilang) saat BAST baru terbit: konflik, bukan dua
    kepemilikan terbuka."""
    hh = hh_world
    unit_id, h1, household = await _bast_household(hh)

    async def lost(**_):
        raise RuntimeError("hook BAST hilang (uji)")

    monkeypatch.setattr(outbox, "publish_standalone", lost)
    await he.cancel(hh.org, h1["id"], "uji", CANCEL_REASON)
    monkeypatch.undo()
    h2 = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await _assert_done(hh.org, h2["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h2["id"]})
    assert link["status"] == "open" and link["reason"] == "conflict"
    (only,) = await _open_households(hh, unit_id)
    assert only["id"] == household["id"] and only["status"] == "pending_activation"
    assert await _find(OWNERSHIPS, hh.ectx, {"handover_id": h2["id"]}) == []


async def _lose_cancel_hook(org: str, hid: str, monkeypatch) -> None:
    async def lost(**_):
        raise RuntimeError("hook BAST hilang (uji)")

    monkeypatch.setattr(outbox, "publish_standalone", lost)
    await he.cancel(org, hid, "uji", CANCEL_REASON)
    monkeypatch.undo()


async def _unit_events(org: str, *hids: str) -> list[dict]:
    coll = collections.raw(specs.OUTBOX_EVENTS)
    return await coll.find({"org_id": org, "aggregate.id": {"$in": list(hids)}}, {"_id": 0}).to_list(None)


async def test_lost_cancel_conflict_heals_after_reconcile(hh_world, monkeypatch):
    """T8-e: BAST baru tertahan `conflict` karena pembatalan lama hilang; rekonsiliasi memproses
    pembatalan, yang memproses ulang tautan unit itu -> rumah tangga baru terbentuk."""
    hh = hh_world
    unit_id, h1, old = await _bast_household(hh)
    await _lose_cancel_hook(hh.org, h1["id"], monkeypatch)
    cust2 = await _rebuy(hh.org, unit_id, hh.project_id)
    h2 = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h2["id"]})
    assert (link["status"], link["reason"]) == ("open", "conflict")

    assert await jobs.reconcile_handovers_once(hh.org) >= 1  # hanya pembatalan h1; h2 punya tautan open
    assert await _event(hh.org, f"handover:{h2['id']}:issued") is not None
    await _drain(hh.org)
    await _assert_done(hh.org, h1["id"])
    await _assert_done(hh.org, h2["id"])

    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h2["id"]})
    assert link["status"] == "resolved"
    rows = {r["id"]: r for r in await _households(hh, unit_id)}
    assert rows[old["id"]]["status"] == "ended"
    (new,) = await _open_households(hh, unit_id)
    (own2,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h2["id"]})
    (person2,) = await _find(PERSONS, hh.ctx, {"phone_e164": cust2["phone"]})
    assert new["ownership_id"] == own2["id"] and new["bill_to"]["person_id"] == person2["id"]
    (m2,) = await _find(MEMBERS, hh.ectx, {"household_id": new["id"]})
    assert len([e for e in await _events_for(hh.org, m2["id"]) if e["topic"] == "member.invited"]) == 1

    evs = await _unit_events(hh.org, h1["id"], h2["id"])
    keys = [e["dedup_key"] for e in evs]
    assert len(keys) == len(set(keys))
    by = sorted((e["aggregate"]["id"] == h2["id"], e["topic"], e["payload"]["source"]) for e in evs)
    assert by == [
        (False, "handover.cancelled", "reconcile"),
        (False, "handover.issued", "hook"),
        (True, "handover.issued", "hook"),
        (True, "handover.issued", "relink"),
    ]
    assert await jobs.reconcile_handovers_once(hh.org) == 0


async def test_cancel_handler_retry_heals_conflict(hh_world, monkeypatch):
    """T8-e jalur (a): handler pembatalan gagal sekali (backoff), event BAST baru diklaim lebih dulu
    -> `conflict`; percobaan ulang pembatalan memproses ulang tautan itu."""
    hh = hh_world
    unit_id, h1, old = await _bast_household(hh)
    by_name = outbox._HANDLERS["handover.cancelled"]
    real = by_name["identity.on_handover_cancelled"]
    calls = {"n": 0}

    async def flaky(event, s):
        if event["payload"]["handover_id"] == h1["id"]:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("gagal sekali (uji)")
        await real(event, s)

    monkeypatch.setitem(by_name, "identity.on_handover_cancelled", flaky)
    await he.cancel(hh.org, h1["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)
    cancel_ev = await _event(hh.org, f"handover:{h1['id']}:cancelled")
    assert cancel_ev["status"] == "pending" and cancel_ev["available_at"] > bizdate.now_utc()

    h2 = await _issue(hh.org, unit_id)  # pembeli sama, tetapi pemiliknya belum aktif
    await _drain(hh.org)
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h2["id"]})
    assert (link["status"], link["reason"]) == ("open", "conflict")

    await collections.raw(specs.OUTBOX_EVENTS).update_one(
        {"id": cancel_ev["id"]}, {"$set": {"available_at": bizdate.now_utc()}}
    )
    await _drain(hh.org)
    assert calls["n"] == 2
    await _assert_done(hh.org, h1["id"])
    await _assert_done(hh.org, h2["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h2["id"]})
    assert link["status"] == "resolved"
    (new,) = await _open_households(hh, unit_id)
    (own2,) = await _find(OWNERSHIPS, hh.ectx, {"handover_id": h2["id"]})
    assert new["id"] != old["id"] and new["ownership_id"] == own2["id"]
    assert len(await _households(hh, unit_id)) == 2


async def test_relink_bumps_link_version_for_next_scope(world):
    """Tautan yang tetap terbuka setelah relink naik versinya; cakupan berikutnya memproses ulang."""
    import indexes
    from core_utils import new_id
    from db import db

    assert await indexes.ensure_handover_issued_unique()
    hh = await _make_estate(world.a.org_id, with_scope=False)
    c1, c2 = new_id(), new_id()
    for cid in (c1, c2):
        cluster = {"id": cid, "org_id": hh.org, "project_id": hh.project_id, "code": cid[:4]}
        await db.clusters.insert_one(cluster)
    unit_id = await make_bast_unit(hh.org, hh.project_id, cluster_id=c2)
    h = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert (link["reason"], link["cluster_id"], link["version"]) == ("no_scope", c2, 1)

    await tx.run_in_transaction(lambda s: setup_service.create_scope(hh.ctx, hh.estate_id, c1, session=s))
    await _drain(hh.org)
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    # disentuh relink (v2) lalu dievaluasi ulang dan tetap terbuka (v3)
    assert link["status"] == "open" and link["reason"] == "no_scope" and link["version"] == 3
    assert (await _event(hh.org, f"handover:{h['id']}:issued:relink:2"))["status"] == "done"

    await tx.run_in_transaction(lambda s: setup_service.create_scope(hh.ctx, hh.estate_id, c2, session=s))
    await _drain(hh.org)
    assert (await _event(hh.org, f"handover:{h['id']}:issued:relink:4"))["status"] == "done"
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "resolved"
    (household,) = await _households(hh, unit_id)
    assert household["onboarding"]["source"] == "bast_backfill"


async def test_cancel_without_household_resolves_link(hh_world):
    from db import db

    hh = hh_world
    unit_id = await make_bast_unit(hh.org, hh.project_id)
    unit = await db.units.find_one({"id": unit_id})
    await db.customers.update_one({"deal_id": unit["deal_id"], "org_id": hh.org}, {"$set": {"phone": None}})
    h = await _issue(hh.org, unit_id)
    await _drain(hh.org)
    await he.cancel(hh.org, h["id"], "uji", CANCEL_REASON)
    await _drain(hh.org)
    await _assert_done(hh.org, h["id"])
    (link,) = await _find(PENDING_LINKS, hh.ctx, {"handover_id": h["id"]})
    assert link["status"] == "resolved" and link["detail"] == "dibatalkan"


async def test_reconcile_caps_publishes_per_transaction(monkeypatch):
    org = f"org-cap-{secrets.token_hex(4)}"
    calls = {"n": 0}
    real = tx.run_in_transaction

    async def counting(fn):
        calls["n"] += 1
        return await real(fn)

    monkeypatch.setattr(tx, "run_in_transaction", counting)
    items = [("handover.issued", f"h-cap-{i}", f"u-cap-{i}") for i in range(250)]
    try:
        assert await jobs._publish_batches(org, items) == 250
        assert calls["n"] == 3
        assert await jobs._publish_batches(org, items[:10]) == 0  # dedup
        ev = await _event(org, "handover:h-cap-7:issued")
        assert ev["payload"] == {"handover_id": "h-cap-7", "unit_id": "u-cap-7", "source": "reconcile"}
    finally:  # event palsu tak boleh menumpuk di antrean dispatcher tes lain
        await collections.raw(specs.OUTBOX_EVENTS).delete_many({"org_id": org})


async def test_enable_route_wakes_reconcile(client, world, monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(jobs, "wake_reconcile", lambda: calls.append(1))
    h = {**auth(world.a.owner_token), "Idempotency-Key": key()}
    assert (await client.post("/api/manager/v1/instance/estate-enable", headers=h)).status_code == 200
    assert calls == [1]

    def boom() -> None:
        raise RuntimeError("penjadwal rusak")

    monkeypatch.setattr(jobs, "wake_reconcile", boom)
    h = {**auth(world.a.owner_token), "Idempotency-Key": key()}
    r = await client.post("/api/manager/v1/instance/estate-enable", headers=h)
    assert r.status_code == 200 and r.json()["estate_enabled"] is True


async def test_wake_reconcile_never_raises_and_respects_pause(app, monkeypatch):
    import engine

    job = engine._scheduler.get_job(jobs.RECONCILE_JOB_ID)
    assert job is not None and job.next_run_time is None  # dijeda oleh conftest
    jobs.wake_reconcile()
    assert engine._scheduler.get_job(jobs.RECONCILE_JOB_ID).next_run_time is None

    class Broken:
        def get_job(self, _id):
            raise RuntimeError("rusak")

    monkeypatch.setattr(jobs, "_SCHEDULER", Broken())
    assert jobs.wake_reconcile() is None
