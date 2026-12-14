"""Tulis `household_members`: undangan pemilik dan pencabutan massal per rumah tangga.

Status hanya lewat `platform_data.transitions` (G4). Kartu desain: `design_card.md`."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from datetime import timedelta
from typing import Any

from platform_data import bizdate, outbox, repo, transitions
from platform_data.schema import ActorRef

from estate.identity import roles
from estate.identity.household_models import MEMBERS, HouseholdMember, Invite

INVITE_TTL = timedelta(hours=72)
PURGE_AFTER = timedelta(days=365)
OPEN = ("invited", "active")


def _members(ctx: repo.Ctx, household: dict) -> repo.TenantRepo:
    return repo.scoped(MEMBERS, replace(ctx, estate_id=household["estate_id"]))


async def invite_owner(
    ctx: repo.Ctx, household: dict, person_id: str, *, invited_by: ActorRef, session: Any
) -> dict:
    """Anggota `owner` (`invited`, tinggal di unit, izin = batas peran pemilik) + event `member.invited`.

    Idempoten: keanggotaan terbuka orang itu di rumah tangga ini dikembalikan apa adanya."""
    members = _members(ctx, household)
    found = await members.find(
        {"household_id": household["id"], "person_id": person_id, "status": {"$in": list(OPEN)}},
        limit=1,
        session=session,
    )
    if found:
        return found[0]
    bounds = roles.role_bounds("owner", resides=True, bill_to_type=household["bill_to"]["type"])
    member = await members.insert(
        HouseholdMember(
            household_id=household["id"],
            unit_id=household["unit_id"],
            person_id=person_id,
            role="owner",
            resides=True,
            permissions=sorted(bounds),
            invite=Invite(
                status="pending", expires_at=bizdate.now_utc() + INVITE_TTL, invited_by=invited_by
            ),
            status="invited",
        ),
        session=session,
    )
    await outbox.publish(
        session,
        org_id=ctx.org_id,
        topic="member.invited",
        aggregate={"type": "household_member", "id": member["id"]},
        payload={
            "member_id": member["id"],
            "household_id": household["id"],
            "estate_id": household["estate_id"],
            "person_id": person_id,
            "role": "owner",
        },
        dedup_key=f"member.invited:{member['id']}:1",
    )
    return member


async def revoke_open_members(
    ctx: repo.Ctx,
    household: dict,
    *,
    reason: str,
    keep_roles: Collection[str] = (),
    session: Any,
) -> int:
    """Cabut semua anggota terbuka rumah tangga kecuali peran `keep_roles`. Undangan yang belum
    diterima ikut `revoked`; penyewa/ART mendapat `purge_after` +1 tahun. Mengembalikan jumlahnya."""
    members = _members(ctx, household)
    now = bizdate.now_utc()
    n = 0
    while True:
        rows = await members.find(
            {
                "household_id": household["id"],
                "status": {"$in": list(OPEN)},
                "role": {"$nin": list(keep_roles)},
            },
            session=session,
        )
        for m in rows:
            fields: dict[str, Any] = {"revoked_at": now, "revoked_by": ctx.actor, "revoked_reason": reason}
            if m["role"] in roles.TIME_BOUND_ROLES:
                fields["purge_after"] = now + PURGE_AFTER
            if m.get("invite") and m["invite"]["status"] == "pending":
                fields["invite"] = {**m["invite"], "status": "revoked"}
            await transitions.transition(
                members,
                m["id"],
                field="status",
                from_states=[m["status"]],
                to_state="revoked",
                expected_version=m["version"],
                reason=reason,
                set_fields=fields,
                session=session,
            )
            n += 1
        if len(rows) < repo.MAX_LIMIT:
            return n
