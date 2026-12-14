"""Tulis koleksi `estates`. Perubahan status hanya lewat `platform_data.transitions` (G4)."""

from __future__ import annotations

from typing import Any

from platform_data import errors, repo, transitions

from estate.adapters import units
from estate.identity import queries
from estate.identity.models import ESTATES, Estate, EstatePatch

_LABELS = {
    queries.GAP_TERM: "ketentuan operator aktif",
    queries.GAP_BOOK: "buku aktif",
    queries.GAP_GO_LIVE: "periode go-live",
    queries.GAP_CONTACT: "kontak eskalasi",
}


async def create_estate(ctx: repo.Ctx, data: Estate, *, session: Any) -> dict:
    if not await units.project_exists(ctx.org_id, data.project_id, session=session):
        raise errors.NotFound("Proyek tidak ditemukan.")
    return await repo.scoped(ESTATES, ctx).insert(data, session=session)


async def _load(ctx: repo.Ctx, estate_id: str, session: Any) -> dict:
    est = await repo.scoped(ESTATES, ctx).get(estate_id, session=session)
    if est is None:
        raise errors.NotFound("Kawasan tidak ditemukan.")
    return est


async def patch_estate(
    ctx: repo.Ctx, estate_id: str, fields: EstatePatch, version: int, *, session: Any
) -> dict:
    """`go_live_period` hanya boleh diubah saat `setup` (DD-28); sesudahnya terkunci."""
    values = fields.model_dump(include=set(fields.model_fields_set))
    if not values:
        raise errors.InvalidRequest("Tidak ada perubahan.")
    est = await _load(ctx, estate_id, session)
    if "go_live_period" in values and est["status"] != "setup":
        raise errors.InvalidRequest("Periode go-live hanya bisa diubah selama kawasan masih disiapkan.")
    if est["status"] != "setup" and "escalation_contacts" in values and not values["escalation_contacts"]:
        raise errors.InvalidRequest("Kawasan aktif wajib punya minimal satu kontak eskalasi.")
    try:
        return await repo.scoped(ESTATES, ctx).patch(
            estate_id, values, expected_version=version, session=session
        )
    except ValueError as exc:  # None untuk field wajib, dll. (validasi ketat per field)
        raise errors.InvalidRequest("Isian kawasan tidak valid.", context={"why": str(exc)}) from None


async def activate_estate(ctx: repo.Ctx, estate_id: str, version: int, *, session: Any) -> dict:
    """`setup→active`; syarat DD-30: ketentuan + buku aktif, `go_live_period`, ≥ 1 kontak eskalasi."""
    est = await _load(ctx, estate_id, session)
    if est["status"] != "setup":
        raise errors.IllegalTransition("Kawasan sudah aktif atau diarsipkan.")
    gaps = await queries.activation_gaps(ctx, est, session=session)
    if gaps:
        raise errors.InvalidRequest(
            "Setup belum lengkap: " + ", ".join(_LABELS[g] for g in gaps) + ".", missing=gaps
        )
    return await transitions.transition(
        repo.scoped(ESTATES, ctx),
        estate_id,
        field="status",
        from_states=["setup"],
        to_state="active",
        expected_version=version,
        session=session,
    )
