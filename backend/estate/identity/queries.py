"""Baca koleksi identitas kawasan (selalu terscope org/kawasan lewat repo)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from platform_data import repo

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
