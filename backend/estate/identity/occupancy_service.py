"""Masa hunian unit (`occupancy_periods`) dan aktivasi rumah tangga oleh pemilik.

Satu hunian `open` per unit (indeks `uq_occupancy_open`). Hunian dibuka saat pemilik yang tinggal di unit
menerima undangannya (`activate_for_owner`, dipanggil `member_service.accept_invitation`) dan ditutup saat
rumah tangganya berakhir (`close_household_occupancy`, dipanggil `household_service._end_household`, R13).
Status hanya lewat `platform_data.transitions` (G4); penulis memakai sesi transaksi pemanggil. Tidak
mengimpor `estate.api`, `household_service`, atau `member_service` (bebas impor sirkular)."""

from __future__ import annotations

from typing import Any

from platform_data import repo, transitions

from estate.identity.household_models import HOUSEHOLDS, OCCUPANCY, OccupancyPeriod


async def _close(periods: repo.TenantRepo, cur: dict, ends_on: str, reason: str, session: Any) -> None:
    await transitions.transition(
        periods,
        cur["id"],
        field="status",
        from_states=["open"],
        to_state="closed",
        expected_version=cur["version"],
        reason=reason,
        set_fields={"ends_on": ends_on},
        session=session,
    )


async def close_household_occupancy(ectx: repo.Ctx, household: dict, ends_on: str, *, session: Any) -> int:
    """Hunian `open` milik rumah tangga yang berakhir -> `closed` dengan `ends_on` = tanggal berakhirnya
    rumah tangga (T11-c). Mengembalikan jumlah hunian yang ditutup."""
    periods = repo.scoped(OCCUPANCY, ectx)
    flt = {"household_id": household["id"], "status": "open"}
    rows = await periods.find(flt, session=session)
    for cur in rows:
        await _close(periods, cur, ends_on, "household_ended", session)
    return len(rows)


async def _open_owner_occupancy(ectx: repo.Ctx, household: dict, today: str, session: Any) -> None:
    """Satu hunian terbuka per unit. Hunian rumah tangga ini yang sudah terbuka dibiarkan. Hunian terbuka
    rumah tangga lain di unit ini seharusnya sudah ditutup saat rumah tangga itu berakhir; bila masih ada
    (data lama), ditutup di sini sebagai jaring pengaman (`household_replaced`, `ends_on` = hari ini)."""
    periods = repo.scoped(OCCUPANCY, ectx)
    for cur in await periods.find({"unit_id": household["unit_id"], "status": "open"}, session=session):
        if cur["household_id"] == household["id"]:
            return
        await _close(periods, cur, today, "household_replaced", session)
    model = OccupancyPeriod(
        household_id=household["id"],
        unit_id=household["unit_id"],
        occupant_type="owner",
        starts_on=today,
        status="open",
    )
    await periods.insert(model, session=session)


async def activate_for_owner(
    ectx: repo.Ctx, household: dict, member: dict, today: str, *, session: Any
) -> dict:
    """Pemilik menerima undangan: rumah tangga `pending_activation -> active`. Bila ia tinggal di unit,
    `occupancy = owner_occupied` dan masa hunian pemilik dibuka mulai hari ini (zona kawasan)."""
    fields: dict[str, Any] = {"status_reason": "owner_accepted"}
    if member["resides"]:
        await _open_owner_occupancy(ectx, household, today, session)
        fields["occupancy"] = "owner_occupied"
    return await transitions.transition(
        repo.scoped(HOUSEHOLDS, ectx),
        household["id"],
        field="status",
        from_states=["pending_activation"],
        to_state="active",
        expected_version=household["version"],
        reason="owner_accepted",
        set_fields=fields,
        session=session,
    )
