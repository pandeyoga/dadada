"""Dunia uji dua org (A = org seed, B = org uji): proyek, kawasan, flag menyala, warga berperangkat."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from typing import Any

from helpers import STAFF

_ORG_B = "org-uji-b"
_B_USERS = (
    ("owner", "owner-b@uji-b.example", "Owner B"),
    ("sales", "sales-b@uji-b.example", "Sales B"),
)


@dataclass
class Resident:
    """Warga ber-login dan berperangkat: pemilik rumah tangga BAST yang sudah menerima undangannya (Task 11),
    sehingga anggota `active` dan rumah tangganya `active`."""

    org_id: str
    portal_user_id: str
    phone_e164: str
    household_id: str
    person_id: str
    member_id: str  # keanggotaan pemilik (`active`)
    device_id: str
    device_doc_id: str
    access_token: str  # dari login; kedaluwarsa 15 menit
    refresh_token: str
    notification_id: str = ""  # notifikasi in-app undangan pemilik (`member.invited`, Task 12)

    @property
    def token(self) -> str:
        """Token akses segar untuk perangkat ini (sesi uji bisa lebih lama dari 15 menit)."""
        from estate.identity import tokens
        from platform_data.bizdate import now_utc

        return tokens.mint_access(
            org_id=self.org_id,
            portal_user_id=self.portal_user_id,
            device_doc_id=self.device_doc_id,
            now=now_utc(),
        )


@dataclass
class OrgWorld:
    org_id: str
    owner_token: str
    staff_token: str
    project_id: str
    estate_id: str
    any_customer_id: str | None = None  # pelanggan seed (org A); org B tanpa pelanggan
    scope_id: str = ""  # cakupan aktif kawasan (proyek utuh)
    operator_id: str = ""  # operator org
    household_ids: list[str] = field(default_factory=list)  # rumah tangga BAST (kawasan aktif)
    member_ids: list[str] = field(default_factory=list)  # anggota pemilik rumah tangga itu
    # pemilik ber-login (`active`) rumah tangga di atas
    residents: list[Resident] = field(default_factory=list)


@dataclass
class World:
    a: OrgWorld
    b: OrgWorld


async def _ensure_org_b() -> None:
    """Meniru `seed.py` (orgs/users); sandi dari env DEMO_USER_PASSWORD lewat helper hash seed."""
    from core_utils import new_id
    from db import db
    from security import hash_password

    ts = _now_iso()
    await db.orgs.update_one(
        {"id": _ORG_B},
        {"$setOnInsert": {"id": _ORG_B, "name": "PT Uji B", "status": "active", "created_at": ts}},
        upsert=True,
    )
    pw_hash = hash_password(os.environ["DEMO_USER_PASSWORD"])
    for role, email, name in _B_USERS:
        await db.users.update_one(
            {"email": email},
            {
                "$setOnInsert": {
                    "id": new_id(),
                    "org_id": _ORG_B,
                    "name": name,
                    "email": email,
                    "role": role,
                    "phone": None,
                    "password_hash": pw_hash,
                    "is_active": True,
                    "created_at": ts,
                    "updated_at": ts,
                }
            },
            upsert=True,
        )


def _now_iso() -> str:
    from platform_data.bizdate import now_utc

    return now_utc().isoformat()


async def _activate_estate(ctx, estate_id: str, operator_id: str) -> None:
    """Buku, ketentuan, go-live, dan kontak eskalasi, lalu `setup -> active` (DD-30)."""
    from estate.identity import service, setup_service
    from estate.identity.models import BasisDoc, EscalationContact, EstatePatch
    from platform_data import tx

    async def _go(s):
        book = await setup_service.create_book(ctx, estate_id, operator_id, "BK-UJI", None, session=s)
        term = setup_service.TermIn(
            operator_id=operator_id,
            book_id=book["id"],
            valid_from="2026-01-01",
            basis_doc=BasisDoc(type="sk", ref="SK-UJI"),
        )
        await setup_service.create_term(ctx, estate_id, term, session=s)
        contact = EscalationContact(
            id="c1", name="Jaga", phone_e164="+628123456789", kind="estate_emergency", order=0
        )
        patch = EstatePatch(go_live_period="2026-01", escalation_contacts=[contact])
        est = await service.patch_estate(ctx, estate_id, patch, 1, session=s)
        await service.activate_estate(ctx, estate_id, est["version"], session=s)

    await tx.run_in_transaction(_go)


async def _bast_households(org_id: str, project_id: str, estate_id: str, n: int) -> tuple[list, list]:
    """`n` BAST live diproses outbox: (id rumah tangga, id anggota pemilik), urut id."""
    import handover_engine as he
    import indexes
    from estate.identity.household_models import HOUSEHOLDS, MEMBERS
    from platform_data import outbox, repo
    from platform_data.schema import ActorRef

    assert await indexes.ensure_handover_issued_unique()
    for _ in range(n):
        unit_id = await make_bast_unit(org_id, project_id)
        await he.issue(org_id, unit_id, "uji", override=True, override_reason="dunia uji F2")
    for _ in range(20):
        if await outbox.dispatch_once(org_ids=[org_id]) == 0:
            break
    ectx = repo.Ctx(org_id=org_id, actor=ActorRef(type="system", id="uji"), estate_id=estate_id)
    households = await repo.scoped(HOUSEHOLDS, ectx).find(sort=[("id", 1)])
    members = await repo.scoped(MEMBERS, ectx).find(sort=[("id", 1)])
    assert len(households) == n, "BAST dunia uji harus menjadi rumah tangga"
    return [h["id"] for h in households], [m["id"] for m in members]


async def _org_world(
    org_id: str, owner_email: str, staff_email: str, login, tag: str, n_households: int
) -> OrgWorld:
    from core_utils import new_id
    from db import db
    from estate.identity import service, setup_service
    from estate.identity.models import Estate
    from platform_data import flags, tx
    from platform_data.repo import Ctx
    from platform_data.schema import ActorRef

    project_id = new_id()
    await db.projects.insert_one(
        {"id": project_id, "org_id": org_id, "name": "Proyek Uji", "code": f"UJI{tag}"}
    )
    ctx = Ctx(org_id=org_id, actor=ActorRef(type="system", id="uji"))
    data = Estate(project_id=project_id, code=f"UJI-{tag}", name="Kawasan Uji", kind="perumahan")
    estate = await tx.run_in_transaction(lambda s: service.create_estate(ctx, data, session=s))

    async def _setup(s):
        scope = await setup_service.create_scope(ctx, estate["id"], None, session=s)
        op = await setup_service.create_operator(
            ctx,
            setup_service.OperatorIn(
                kind="badan_pengelola",
                legal_name=f"Operator Uji {tag}",
                tax_profile=setup_service.TaxProfileIn(is_pkp=False),
            ),
            session=s,
        )
        return scope["id"], op["id"]

    scope_id, operator_id = await tx.run_in_transaction(_setup)

    async def _enable(s):
        await flags.enable(org_id, STAFF, session=s)

    await tx.run_in_transaction(_enable)
    await _activate_estate(ctx, estate["id"], operator_id)
    household_ids, member_ids = await _bast_households(org_id, project_id, estate["id"], n_households)
    cust = await db.customers.find_one({"org_id": org_id}, {"_id": 0, "id": 1}, sort=[("id", 1)])
    return OrgWorld(
        org_id=org_id,
        owner_token=await login(owner_email),
        staff_token=await login(staff_email),
        project_id=project_id,
        estate_id=estate["id"],
        scope_id=scope_id,
        operator_id=operator_id,
        any_customer_id=(cust or {}).get("id"),
        household_ids=household_ids,
        member_ids=member_ids,
    )


async def build_world(client, login) -> World:
    await _ensure_org_b()
    pw = os.environ["DEMO_USER_PASSWORD"]

    async def login_b(email: str) -> str:
        return await login(email, pw)

    tag_a, tag_b = secrets.token_hex(2).upper(), secrets.token_hex(2).upper()
    a = await _org_world("org-sipro", "owner@sipro.co.id", "sales@sipro.co.id", login, tag_a, 2)
    b = await _org_world(_ORG_B, _B_USERS[0][1], _B_USERS[1][1], login_b, tag_b, 1)
    a.residents = [await _route_resident(client, a, hid) for hid in a.household_ids[:2]]
    b.residents = [await _service_resident(b, b.household_ids[0])]
    for res in (*a.residents, *b.residents):
        await _accept_owner(res)
        res.notification_id = await _invite_notification(res)
    return World(a=a, b=b)


async def _invite_notification(res: Resident) -> str:
    """Id notifikasi in-app undangan pemilik BAST (`member.invited`, Task 12): satu per pemilik."""
    from estate.communication.models import NOTIFICATIONS
    from platform_data import repo
    from platform_data.schema import ActorRef

    ctx = repo.Ctx(org_id=res.org_id, actor=ActorRef(type="system", id="uji"))
    flt = {"portal_user_id": res.portal_user_id, "kind": "member_invited"}
    rows = await repo.scoped(NOTIFICATIONS, ctx).find(flt)
    assert len(rows) == 1, "undangan pemilik BAST harus menjadi satu notifikasi in-app"
    return rows[0]["id"]


async def _accept_owner(res: Resident) -> None:
    """Pemilik menerima undangannya lewat `accept_invitation` (R11): anggota dan rumah tangga `active`."""
    from estate.identity import auth_service, member_service
    from platform_data import tx

    ctx = auth_service.resident_ctx(res.org_id, res.portal_user_id)
    await tx.run_in_transaction(
        lambda s: member_service.accept_invitation(
            ctx,
            portal_user_id=res.portal_user_id,
            phone_e164=res.phone_e164,
            device_id=res.device_doc_id,
            member_id=res.member_id,
            consent_text_version=member_service.CONSENT_TEXT_VERSION,
            session=s,
        )
    )


async def _owner_of(org: OrgWorld, hid: str) -> tuple[dict, Any, str]:
    """(orang pemilik, `LoginRef`, id anggota pemilik) rumah tangga `hid`; login-nya dibuat handler
    `member.invited` (P2)."""
    from estate.adapters import identity
    from estate.identity.household_models import MEMBERS, PERSONS
    from platform_data import repo
    from platform_data.schema import ActorRef

    ctx = repo.Ctx(org_id=org.org_id, actor=ActorRef(type="system", id="uji"))
    ectx = repo.Ctx(org_id=org.org_id, actor=ctx.actor, estate_id=org.estate_id)
    member = (await repo.scoped(MEMBERS, ectx).find({"household_id": hid, "role": "owner"}, limit=1))[0]
    person = await repo.scoped(PERSONS, ctx).get(member["person_id"])
    assert person["portal_user_id"], "handler member.invited harus mengisi persons.portal_user_id"
    login = await identity.ensure_login_for_invite(org.org_id, person["phone_e164"], person["full_name"])
    assert login.portal_user_id == person["portal_user_id"]
    return person, login, member["id"]


async def _route_resident(client, org: OrgWorld, hid: str) -> Resident:
    """Login lewat rute `otp/verify` dengan kode staf (org instance, R3); klien terpisah agar cookie
    refresh tidak masuk jar klien sesi."""
    import httpx
    import rate_limit
    from estate.adapters import identity
    from estate.adapters.staff_auth import StaffUser
    from estate.identity import tokens
    from helpers import owner_user

    person, login, member_id = await _owner_of(org, hid)
    u = await owner_user(org)
    staff = StaffUser(user_id=u["id"], org_id=u["org_id"], roles=frozenset({u["role"]}), raw=u)
    code = await identity.issue_staff_code(org.org_id, login.portal_user_id, staff, "login", None)
    device_id = secrets.token_hex(16)
    body = {
        "phone": person["phone_e164"],
        "code": code.code,
        "device": {"device_id": device_id, "platform": "web", "name": "Perangkat Uji"},
    }
    rate_limit.reset_all()
    async with httpx.AsyncClient(transport=client._transport, base_url=str(client.base_url)) as c:
        r = await c.post("/api/resident/v1/auth/otp/verify", json=body)
    assert r.status_code == 200, r.text
    access = r.json()["access_token"]
    return Resident(
        org_id=org.org_id,
        portal_user_id=login.portal_user_id,
        phone_e164=person["phone_e164"],
        household_id=hid,
        person_id=person["id"],
        member_id=member_id,
        device_id=device_id,
        device_doc_id=tokens.decode_access(access).did,
        access_token=access,
        refresh_token=r.cookies["rdg_refresh"],
    )


async def _service_resident(org: OrgWorld, hid: str) -> Resident:
    """Org B bukan org instance (R3: rute login hanya untuk `db.ORG_ID`): sesi dibuat lewat `auth_service`."""
    from estate.identity import auth_service

    person, login, member_id = await _owner_of(org, hid)
    device_id = secrets.token_hex(16)
    device = auth_service.DeviceIn(device_id=device_id, platform="android", name="Perangkat Uji B")
    out = await auth_service.login(org.org_id, login, device)
    return Resident(
        org_id=org.org_id,
        portal_user_id=login.portal_user_id,
        phone_e164=person["phone_e164"],
        household_id=hid,
        person_id=person["id"],
        member_id=member_id,
        device_id=device_id,
        device_doc_id=out.device_doc_id,
        access_token=out.access_token,
        refresh_token=out.refresh_token,
    )


async def make_bast_unit(
    org: str, project_id: str, cluster_id: str | None = None, phone: str | None = None
) -> str:
    """Unit siap BAST (unit -> deal -> lead + customer bernomor HP). Data legacy ditulis langsung."""
    from core_utils import new_id
    from db import db

    tag = secrets.token_hex(3).upper()
    phone = phone or f"+6281{secrets.randbelow(10**9):09d}"
    unit_id, lead_id, deal_id = new_id(), new_id(), new_id()
    await db.leads.insert_one({"id": lead_id, "org_id": org, "name": f"Pembeli {tag}", "phone": phone})
    await db.deals.insert_one(
        {"id": deal_id, "org_id": org, "lead_id": lead_id, "unit_id": unit_id, "project_id": project_id}
    )
    unit = {
        "id": unit_id, "org_id": org, "project_id": project_id, "code": f"BAST-{tag}",
        "type": "36", "status": "sold", "deal_id": deal_id,
    }
    if cluster_id:
        unit["cluster_id"] = cluster_id
    await db.units.insert_one(unit)
    await db.customers.insert_one(
        {"id": new_id(), "org_id": org, "name": f"Pembeli {tag}", "phone": phone,
         "lead_id": lead_id, "deal_id": deal_id}
    )
    return unit_id
