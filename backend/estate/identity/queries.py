"""Baca koleksi `estates` (selalu terscope org lewat repo)."""

from __future__ import annotations

from platform_data import repo

from estate.identity.models import ESTATES


async def get_estate(ctx: repo.Ctx, estate_id: str) -> dict | None:
    return await repo.scoped(ESTATES, ctx).get(estate_id)
