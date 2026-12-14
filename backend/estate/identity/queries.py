"""Baca koleksi identitas kawasan (selalu terscope org/kawasan lewat repo)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, TypedDict

from platform_data import collections, crypto, repo
from platform_data.schema import ActorRef

from estate.adapters import units
from estate.identity.household_models import HOUSEHOLDS, MEMBERS, PENDING_LINKS, PERSONS
from estate.identity.models import BOOKS, ESTATES, OPERATORS, SCOPES, STAFF, TERMS

# Butir syarat aktivasi (DD-30). Nama ini ikut ke `extra["missing"]` problem+json.
GAP_TERM = "term"
GAP_BOOK = "book"
GAP_GO_LIVE = "go_live_period"
GAP_CONTACT = "escalation_contact"


def _at(ctx: repo.Ctx, estate_id: str) -> repo.Ctx:
    return replace(ctx, estate_id=estate_id)


async def get_estate(ctx: repo.Ctx, estate_id: str) -> dict | None:
    return await repo.scoped(ESTATES, ctx).get(estate_id)


async def list_estates(ctx: repo.Ctx) -> list[dict]:
    return await repo.scoped(ESTATES, ctx).find(sort=[("code", 1)])


async def app_config_estate(org_id: str) -> dict | None:
    """R19: `{name, emergency_numbers}` (kontak `estate_emergency`, urut `order`) bila org punya tepat satu
    kawasan `active`; selain itu None. Klien selalu menambah 112."""
    ctx = repo.Ctx(org_id=org_id, actor=ActorRef(type="system", id="app-config"))
    rows = await repo.scoped(ESTATES, ctx).find({"status": "active"}, limit=2)
    if len(rows) != 1:
        return None
    contacts = [c for c in rows[0].get("escalation_contacts") or [] if c.get("kind") == "estate_emergency"]
    contacts.sort(key=lambda c: (c.get("order", 0), c.get("id", "")))
    return {"name": rows[0]["name"], "emergency_numbers": [c["phone_e164"] for c in contacts]}


async def active_assignments(
    ctx: repo.Ctx, estate_id: str, user_id: str, *, session: Any = None
) -> list[dict]:
    """Penugasan `active` satu staf di satu kawasan (jendela berlaku dicek pemanggil)."""
    return await repo.scoped(STAFF, _at(ctx, estate_id)).find(
        {"user_id": user_id, "status": "active"}, session=session
    )


async def list_scopes(
    ctx: repo.Ctx, estate_id: str, *, status: str | None = None, session: Any = None
) -> list[dict]:
    flt = {"status": status} if status else None
    return await repo.scoped(SCOPES, _at(ctx, estate_id)).find(flt, sort=[("created_at", 1)], session=session)


async def estate_for_project(ctx: repo.Ctx, project_id: str, *, session: Any = None) -> dict | None:
    """Kawasan milik proyek legacy (unik per org, `uq_estates_project`)."""
    rows = await repo.scoped(ESTATES, ctx).find({"project_id": project_id}, limit=1, session=session)
    return rows[0] if rows else None


async def find_active_scope(
    ctx: repo.Ctx, project_id: str, cluster_id: str | None, *, session: Any = None
) -> dict | None:
    """Cakupan `active` yang menaungi unit: cakupan cluster dulu, lalu proyek utuh (`"*"`)."""
    est = await estate_for_project(ctx, project_id, session=session)
    if est is None:
        return None
    scopes = repo.scoped(SCOPES, _at(ctx, est["id"]))
    for key in (cluster_id, "*") if cluster_id else ("*",):
        rows = await scopes.find(
            {"project_id": project_id, "cluster_key": key, "status": "active"}, limit=1, session=session
        )
        if rows:
            return rows[0]
    return None


async def get_operator(ctx: repo.Ctx, operator_id: str, *, session: Any = None) -> dict | None:
    return await repo.scoped(OPERATORS, ctx).get(operator_id, session=session)


async def list_operators(ctx: repo.Ctx) -> list[dict]:
    return await repo.scoped(OPERATORS, ctx).find(sort=[("legal_name", 1)])


async def list_books(ctx: repo.Ctx, estate_id: str) -> list[dict]:
    return await repo.scoped(BOOKS, _at(ctx, estate_id)).find(sort=[("code", 1)])


async def active_term(ctx: repo.Ctx, estate_id: str, *, session: Any = None) -> dict | None:
    rows = await repo.scoped(TERMS, _at(ctx, estate_id)).find({"status": "active"}, limit=1, session=session)
    return rows[0] if rows else None


async def list_staff(ctx: repo.Ctx, estate_id: str, *, session: Any = None) -> list[dict]:
    return await repo.scoped(STAFF, _at(ctx, estate_id)).find(
        sort=[("created_at", 1), ("user_id", 1)], session=session
    )


async def activation_gaps(ctx: repo.Ctx, estate: dict, *, session: Any = None) -> list[str]:
    """Butir syarat `setup→active` yang belum terpenuhi (DD-30): urutan tetap."""
    ectx = _at(ctx, estate["id"])
    gaps: list[str] = []
    if await repo.scoped(TERMS, ectx).count({"status": "active"}, session=session) == 0:
        gaps.append(GAP_TERM)
    if await repo.scoped(BOOKS, ectx).count({"status": "active"}, session=session) == 0:
        gaps.append(GAP_BOOK)
    if not estate.get("go_live_period"):
        gaps.append(GAP_GO_LIVE)
    if not estate.get("escalation_contacts"):
        gaps.append(GAP_CONTACT)
    return gaps


# --- rumah tangga (pengelola) ----------------------------------------------------------------


class Page(TypedDict):
    items: list[dict]
    next_cursor: str | None


async def household_estate_id(org_id: str, hid: str, *, session: Any = None) -> str | None:
    """Kawasan pemilik rumah tangga di org ini. Org lain atau tidak ada -> `None` (pemanggil: 404)."""
    doc = await collections.raw(HOUSEHOLDS).find_one(
        {"org_id": org_id, "id": hid}, {"_id": 0, "estate_id": 1}, session=session
    )
    return doc["estate_id"] if doc else None


async def list_households(
    ctx: repo.Ctx, estate_id: str, *, status: str | None, cursor: str | None, limit: int
) -> Page:
    """Satu halaman rumah tangga kawasan, urutan `id` naik. `next_cursor` = `id` terakhir bila masih ada."""
    base: dict[str, Any] = {"status": status} if status else {}
    flt = {**base, "id": {"$gt": cursor}} if cursor else base
    households = repo.scoped(HOUSEHOLDS, _at(ctx, estate_id))
    items = await households.find(flt or None, sort=[("id", 1)], limit=limit)
    if len(items) < limit:
        return {"items": items, "next_cursor": None}
    # Halaman penuh: `limit` bisa 100 (= batas repo), jadi intip satu baris sesudahnya.
    last = items[-1]["id"]
    more = await households.find({**base, "id": {"$gt": last}}, sort=[("id", 1)], limit=1)
    return {"items": items, "next_cursor": last if more else None}


async def household_detail(ctx: repo.Ctx, hid: str) -> dict | None:
    """Rumah tangga + anggotanya (nama dan `phone_masked`; nomor polos tidak pernah keluar dari sini)."""
    estate_id = await household_estate_id(ctx.org_id, hid)
    if estate_id is None:
        return None
    ectx = _at(ctx, estate_id)
    household = await repo.scoped(HOUSEHOLDS, ectx).get(hid)
    if household is None:
        return None
    order = [("created_at", 1), ("id", 1)]
    members = await repo.scoped(MEMBERS, ectx).find({"household_id": hid}, sort=order)
    persons = {}
    if members:
        ids = sorted({m["person_id"] for m in members})
        found = await repo.scoped(PERSONS, ctx).find({"id": {"$in": ids}})
        persons = {p["id"]: p for p in found}
    out = []
    for m in members:
        p = persons.get(m["person_id"]) or {}
        phone = p.get("phone_e164")
        out.append(
            {
                **m,
                "full_name": p.get("full_name"),
                "phone_masked": crypto.mask_phone(phone) if isinstance(phone, str) else None,
            }
        )
    return {**household, "members": out}


async def list_pending_links(ctx_org: repo.Ctx, project_id: str, status: str = "open") -> list[dict]:
    """Tautan BAST tertunda proyek (R18: tanpa scope kawasan), terlama dulu, dengan `unit_code` legacy."""
    rows = await repo.scoped(PENDING_LINKS, ctx_org).find(
        {"project_id": project_id, "status": status}, sort=[("created_at", 1), ("id", 1)]
    )
    out = []
    for link in rows:
        unit = await units.get_unit(ctx_org.org_id, link["unit_id"])
        out.append({**link, "unit_code": (unit.code or None) if unit else None})
    return out
