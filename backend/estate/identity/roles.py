"""Batas izin per peran anggota rumah tangga (murni, tanpa DB). Kartu desain: `design_card.md`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal, get_args

Permission = Literal["bills.view", "bills.pay", "members.manage", "guests.invite", "sos.send"]
PERMISSIONS: tuple[str, ...] = get_args(Permission)
OWNER_ROLES = frozenset({"owner", "co_owner"})
INVITABLE_ROLES = frozenset({"co_owner", "adult_member", "tenant_lead", "tenant_member", "helper"})
TIME_BOUND_ROLES = frozenset({"tenant_lead", "tenant_member", "helper"})

_BILLS = frozenset({"bills.view", "bills.pay"})


def role_bounds(role: str, *, resides: bool, bill_to_type: str) -> frozenset[str]:
    """Izin maksimum yang boleh diberikan untuk peran ini. Peran tak dikenal tidak punya izin."""
    if role in OWNER_ROLES:
        out = {"members.manage", "sos.send"}
        if bill_to_type == "owner":
            out |= _BILLS
        if resides:
            out.add("guests.invite")
        return frozenset(out)
    if role == "adult_member":
        return frozenset({"bills.view", "guests.invite", "sos.send"})
    if role == "minor":
        return frozenset({"sos.send"})
    if role == "tenant_lead":
        out = {"members.manage", "guests.invite", "sos.send"}
        if bill_to_type == "tenant":
            out |= _BILLS
        return frozenset(out)
    if role == "tenant_member":
        return frozenset({"guests.invite", "sos.send"})
    if role == "helper":
        return frozenset({"sos.send"})
    return frozenset()


def effective_permissions(member: Mapping[str, Any], bill_to_type: str) -> frozenset[str]:
    """Izin yang berlaku = `member.permissions` ∩ batas perannya; izin tersimpan di luar batas tidak
    berlaku."""
    bounds = role_bounds(member["role"], resides=bool(member.get("resides")), bill_to_type=bill_to_type)
    return frozenset(member.get("permissions") or ()) & bounds


def can_manage(actor_role: str, target_role: str) -> bool:
    """Pemilik mengelola semua peran kecuali `owner`; ketua penyewa mengelola anggota penyewa dan ART."""
    if actor_role in OWNER_ROLES:
        return target_role != "owner"
    if actor_role == "tenant_lead":
        return target_role in {"tenant_member", "helper"}
    return False
