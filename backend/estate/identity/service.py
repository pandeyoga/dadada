"""Tulis koleksi `estates`. Perubahan status hanya lewat `platform_data.transitions` (G4)."""

from __future__ import annotations

from typing import Any

from platform_data import errors, repo

from estate.adapters import units
from estate.identity.models import ESTATES, Estate


async def create_estate(ctx: repo.Ctx, data: Estate, *, session: Any) -> dict:
    if data.status != "setup":
        raise errors.IllegalTransition("Kawasan baru harus dimulai dengan status setup.")
    if not await units.project_exists(ctx.org_id, data.project_id, session=session):
        raise errors.NotFound("Proyek tidak ditemukan.")
    return await repo.scoped(ESTATES, ctx).insert(data, session=session)
