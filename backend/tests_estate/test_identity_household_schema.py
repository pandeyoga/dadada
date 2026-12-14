"""Koleksi B: orang, kepemilikan, rumah tangga, anggota, perangkat; adapter unit/BAST/pelanggan (Task 6)."""

from __future__ import annotations

import secrets

import pymongo.errors
import pytest
from estate.adapters import customers, handover, units
from estate.identity.household_models import (
    AppDevice,
    ConsentRecord,
    Household,
    HouseholdMember,
    InviteBatch,
    OccupancyPeriod,
    PendingLink,
    Person,
    UnitOwnership,
)
from platform_data import collections, errors, repo, schema, tx
from platform_data.repo import Ctx
from platform_data.schema import ActorRef
from pydantic import ValidationError

pytestmark = pytest.mark.usefixtures("schema")

SYS = ActorRef(type="system", id="uji")
NOW_ISO = "2026-12-01T00:00:00+00:00"

COLLECTIONS_B = [
    "persons",
    "unit_ownerships",
    "households",
    "invite_batches",
    "household_members",
    "occupancy_periods",
    "consent_records",
    "app_devices",
    "estate_pending_links",
]


def _ctx(org: str, eid: str = "est-1") -> Ctx:
    return Ctx(org_id=org, actor=SYS, estate_id=eid)


def _org() -> str:
    return f"org-hh-{secrets.token_hex(4)}"


async def _insert(name: str, ctx: Ctx, model):
    r = repo.scoped(schema.get(name), ctx)
    return await tx.run_in_transaction(lambda s: r.insert(model, session=s))


def _hh(unit_id: str, status: str = "pending_activation") -> Household:
    return Household(
        unit_id=unit_id,
        unit_code="A-1",
        ownership_id="own-1",
        status=status,
        occupancy="unknown",
        bill_to={"type": "owner", "person_id": "p-1", "name_snapshot": "Budi"},
        ipl_start_period="2026-02",
        onboarding={"source": "manual"},
        started_on="2026-01-31",
    )


def _member(hid: str, pid: str, status: str = "invited") -> HouseholdMember:
    return HouseholdMember(
        household_id=hid,
        unit_id="u-1",
        person_id=pid,
        role="adult_member",
        resides=True,
        status=status,
    )


def _device(user: str, device_id: str, refresh_hash: str, status: str = "active") -> AppDevice:
    return AppDevice(
        portal_user_id=user,
        device_id=device_id,
        platform="web",
        name="HP",
        refresh_hash=refresh_hash,
        refresh_family="fam-1",
        refresh_rotated_at=_dt(),
        last_seen_at=_dt(),
        idle_expires_at=_dt(),
        status=status,
    )


def _dt():
    from platform_data.bizdate import now_utc

    return now_utc()


@pytest.mark.parametrize("name", COLLECTIONS_B)
async def test_validator_rejects_stray_field(name):
    spec = schema.get(name)
    with pytest.raises(pymongo.errors.WriteError):
        await collections.raw(spec).insert_one({"x": 1})


async def test_one_open_household_per_unit():
    c = _ctx(_org())
    await _insert("households", c, _hh("u-1"))
    with pytest.raises(errors.Duplicate):
        await _insert("households", c, _hh("u-1"))
    await _insert("households", c, _hh("u-2"))  # unit lain boleh
    spec = schema.get("households")
    await collections.raw(spec).update_one(
        {"org_id": c.org_id, "unit_id": "u-1"}, {"$set": {"status": "ended"}}
    )
    await _insert("households", c, _hh("u-1"))  # yang lama ended -> baru boleh


async def test_one_open_membership_per_person():
    c = _ctx(_org())
    await _insert("household_members", c, _member("h-1", "p-1"))
    with pytest.raises(errors.Duplicate):
        await _insert("household_members", c, _member("h-1", "p-1"))
    await _insert("household_members", c, _member("h-2", "p-1"))  # rumah tangga lain boleh
    spec = schema.get("household_members")
    await collections.raw(spec).update_many({"org_id": c.org_id}, {"$set": {"status": "revoked"}})
    await _insert("household_members", c, _member("h-1", "p-1"))


async def test_device_refresh_hash_unique_global():
    org1, org2 = _org(), _org()
    h = secrets.token_hex(16)
    await _insert("app_devices", Ctx(org_id=org1, actor=SYS), _device("pu-1", "device-0001", h))
    with pytest.raises(errors.Duplicate):  # lintas org pun ditolak (global_scope)
        await _insert("app_devices", Ctx(org_id=org2, actor=SYS), _device("pu-2", "device-0002", h))
    with pytest.raises(errors.Duplicate):  # perangkat aktif yang sama per pengguna
        await _insert("app_devices", Ctx(org_id=org1, actor=SYS), _device("pu-1", "device-0001", "x" + h))


async def test_insert_status_must_be_initial():
    c = _ctx(_org())
    with pytest.raises(errors.IllegalTransition):
        await _insert("households", c, _hh("u-9", status="active"))


def test_person_minor_requires_guardian():
    with pytest.raises(ValidationError):
        Person(full_name="Anak", is_minor=True)
    Person(full_name="Anak", is_minor=True, guardian_person_ids=["p-1"])
    Person(full_name="Dewasa")


def test_person_phone_pattern():
    Person(full_name="A", phone_e164="+628123456789")
    for bad in ("0812345", "+62", "628123456789", "+0123456789"):
        with pytest.raises(ValidationError):
            Person(full_name="A", phone_e164=bad)


def test_models_are_strict():
    for m in (UnitOwnership, InviteBatch, OccupancyPeriod, ConsentRecord, PendingLink):
        assert m.model_config["extra"] == "forbid" and m.model_config["strict"] is True


async def test_persons_phone_unique_only_when_string():
    c = Ctx(org_id=_org(), actor=SYS)
    await _insert("persons", c, Person(full_name="A", phone_e164="+628111111111"))
    with pytest.raises(errors.Duplicate):
        await _insert("persons", c, Person(full_name="B", phone_e164="+628111111111"))
    await _insert("persons", c, Person(full_name="C"))  # tanpa nomor: boleh banyak
    await _insert("persons", c, Person(full_name="D"))


# --- adapter ---------------------------------------------------------------------------------


async def test_buyer_party_prefers_customer_and_normalizes(world, legacy_docs):
    org = world.a.org_id
    cust = await legacy_docs("customers", name="Siti Pelanggan", phone="0812-3456-7890")
    p = await customers.buyer_party(
        org, customer_id=cust, deal_id=None, fallback_name="Nama BAST", fallback_phone="08999"
    )
    assert (p.name, p.phone_e164, p.customer_id) == ("Siti Pelanggan", "+6281234567890", cust)
    # tanpa pelanggan -> cadangan dari BAST
    p = await customers.buyer_party(
        org, customer_id=None, deal_id=None, fallback_name="Nama BAST", fallback_phone="62 812 9999 0000"
    )
    assert (p.name, p.phone_e164, p.customer_id) == ("Nama BAST", "+6281299990000", None)
    # kosong -> None
    p = await customers.buyer_party(
        org, customer_id=None, deal_id=None, fallback_name=None, fallback_phone=""
    )
    assert p.phone_e164 is None and p.name is None
    # sampah ("abc" dinormalkan legacy menjadi "+62") -> None
    junk = await legacy_docs("customers", name="Junk", phone="abc")
    p = await customers.buyer_party(
        org, customer_id=junk, deal_id=None, fallback_name=None, fallback_phone=None
    )
    assert p.phone_e164 is None
    # pelanggan lewat deal
    deal = await legacy_docs("deals")
    via = await legacy_docs("customers", name="Via Deal", phone="+628122223333", deal_id=deal)
    p = await customers.buyer_party(
        org, customer_id=None, deal_id=deal, fallback_name="x", fallback_phone="y"
    )
    assert p.customer_id == via and p.phone_e164 == "+628122223333"
    # org lain tidak terbaca
    p = await customers.buyer_party(
        "org-lain", customer_id=cust, deal_id=None, fallback_name="F", fallback_phone=None
    )
    assert p.customer_id is None and p.name == "F"


async def test_buyer_party_customer_without_phone_uses_bast_phone(world, legacy_docs):
    org = world.a.org_id
    cust = await legacy_docs("customers", name="Tanpa Nomor", phone=None)
    p = await customers.buyer_party(
        org, customer_id=cust, deal_id=None, fallback_name="Nama BAST", fallback_phone="0812-1111-2222"
    )
    assert (p.name, p.phone_e164, p.customer_id) == ("Tanpa Nomor", "+6281211112222", cust)
    # nomor pelanggan sampah -> nomor BAST; keduanya sampah -> None
    junk = await legacy_docs("customers", name="Junk HP", phone="abc")
    p = await customers.buyer_party(
        org, customer_id=junk, deal_id=None, fallback_name=None, fallback_phone="+62 813 3333 4444"
    )
    assert (p.phone_e164, p.customer_id) == ("+6281333334444", junk)
    p = await customers.buyer_party(
        org, customer_id=junk, deal_id=None, fallback_name=None, fallback_phone="x"
    )
    assert p.phone_e164 is None and p.customer_id == junk
    # nomor pelanggan yang sah tetap diutamakan
    ok = await legacy_docs("customers", name="Bernomor", phone="081255556666")
    p = await customers.buyer_party(
        org, customer_id=ok, deal_id=None, fallback_name=None, fallback_phone="081277778888"
    )
    assert p.phone_e164 == "+6281255556666"


async def test_handover_from_doc_and_for_units(world, legacy_docs):
    org = world.a.org_id
    project = await legacy_docs("projects", name="P", code=f"HP{secrets.token_hex(2)}")
    u1 = await legacy_docs("units", project_id=project, code="H-1")
    u2 = await legacy_docs("units", project_id=project, code="H-2")
    h1 = await legacy_docs(
        "unit_handovers",
        unit_id=u1,
        project_id=project,
        deal_id="d1",
        customer_id="c1",
        buyer_name="Budi",
        buyer_phone="0812",
        state="issued",
        handed_over_at="2026-01-31",
        issued_at=NOW_ISO,
    )
    h2 = await legacy_docs(
        "unit_handovers",
        unit_id=u1,
        project_id=project,
        state="cancelled",
        issued_at=NOW_ISO,
        cancelled_at=NOW_ISO,
    )
    ref = await handover.get_handover(org, h1)
    assert ref.id == h1 and ref.org_id == org and ref.unit_id == u1 and ref.project_id == project
    assert (ref.deal_id, ref.customer_id, ref.buyer_name, ref.buyer_phone) == ("d1", "c1", "Budi", "0812")
    assert ref.state == "issued" and ref.handed_over_at == "2026-01-31" and ref.cancelled_at is None
    assert (await handover.get_handover("org-lain", h1)) is None
    assert (await handover.get_handover(org, "nope")) is None
    assert [r.id for r in await handover.for_units(org, [u1, u2], "issued")] == [h1]
    cancelled = await handover.for_units(org, [u1, u2], "cancelled")
    assert [r.id for r in cancelled] == [h2] and cancelled[0].cancelled_at == NOW_ISO
    assert await handover.for_units(org, [], "issued") == []
    r = handover.from_doc({"id": "x", "org_id": org, "unit_id": "u", "state": "issued"})
    assert r.buyer_phone is None and r.issued_at is None


async def test_units_get_and_list(world, legacy_docs):
    org = world.a.org_id
    project = await legacy_docs("projects", name="P", code=f"UP{secrets.token_hex(2)}")
    c1 = await legacy_docs("clusters", project_id=project, code="C1")
    c2 = await legacy_docs("clusters", project_id=project, code="C2")
    u1 = await legacy_docs("units", project_id=project, cluster_id=c1, code="U-1")
    u2 = await legacy_docs("units", project_id=project, cluster_id=c2, code="U-2")
    u3 = await legacy_docs("units", project_id=project, code="U-3")
    ref = await units.get_unit(org, u1)
    assert (ref.id, ref.code, ref.project_id, ref.cluster_id) == (u1, "U-1", project, c1)
    assert (await units.get_unit(org, u3)).cluster_id is None
    assert await units.get_unit("org-lain", u1) is None
    assert {r.id for r in await units.list_units(org, project)} == {u1, u2, u3}
    assert {r.id for r in await units.list_units(org, project, c1)} == {u1}
    assert await units.list_units("org-lain", project) == []


@pytest.mark.parametrize("perms", [["admin.everything"], ["sos.send", "sos.send"]])
def test_member_permissions_rejected_by_field_and_model(perms):
    spec = schema.get("household_members")
    with pytest.raises(Exception):  # noqa: B017 - galat validasi field (jalur patch)
        schema.validate_fields(spec, {"permissions": perms})
    with pytest.raises(ValidationError):
        HouseholdMember(
            household_id="h",
            unit_id="u",
            person_id="p",
            role="adult_member",
            resides=True,
            status="invited",
            permissions=perms,
        )
    schema.validate_fields(spec, {"permissions": ["sos.send", "bills.view"]})


def test_persons_patchable_narrow():
    assert schema.get("persons").patchable == {"portal_user_id", "customer_id"}
