"""Dunia uji dua org (A = org seed, B = org uji): proyek, kawasan, flag menyala."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

from helpers import STAFF

_ORG_B = "org-uji-b"
_B_USERS = (
    ("owner", "owner-b@uji-b.example", "Owner B"),
    ("sales", "sales-b@uji-b.example", "Sales B"),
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


async def _org_world(org_id: str, owner_email: str, staff_email: str, login, tag: str) -> OrgWorld:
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
    )


async def build_world(client, login) -> World:
    await _ensure_org_b()
    pw = os.environ["DEMO_USER_PASSWORD"]

    async def login_b(email: str) -> str:
        return await login(email, pw)

    tag_a, tag_b = secrets.token_hex(2).upper(), secrets.token_hex(2).upper()
    a = await _org_world("org-sipro", "owner@sipro.co.id", "sales@sipro.co.id", login, tag_a)
    b = await _org_world(_ORG_B, _B_USERS[0][1], _B_USERS[1][1], login_b, tag_b)
    return World(a=a, b=b)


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
