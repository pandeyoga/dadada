"""Adapter autentikasi staf: satu-satunya jalan estate ke `security`/`rbac` legacy (impor malas)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import Request
from platform_data.repo import Ctx
from platform_data.schema import ActorRef

log = logging.getLogger("estate.adapters.staff_auth")


@dataclass(frozen=True)
class StaffUser:
    user_id: str
    org_id: str
    roles: frozenset[str]
    raw: Mapping[str, Any] = field(repr=False, compare=False)


def ctx_of(user: StaffUser) -> Ctx:
    """Konteks tenant dari staf (di adapter: G1 melarang router mengimpor `platform_data.repo`)."""
    return Ctx(org_id=user.org_id, actor=ActorRef(type="staff", id=user.user_id))


async def current_staff(request: Request) -> StaffUser:
    """Sesi staf legacy; galat sesi (401/403) diteruskan apa adanya oleh `security`."""
    import security

    u = await security.get_current_user(request)
    roles = frozenset(r for r in (u.get("role"),) if r)
    return StaffUser(user_id=u["id"], org_id=u["org_id"], roles=roles, raw=u)


def has_org_role(user: StaffUser, role: Literal["owner", "admin"]) -> bool:
    """R4: owner/admin org = `rbac.has_role(user, "owner")`, peran platform tidak termasuk."""
    import rbac

    if role not in ("owner", "admin"):
        return False
    if user.roles & rbac.PLATFORM_ROLES:
        return False
    return bool(rbac.has_role(dict(user.raw), "owner"))


async def audit(
    user: StaffUser, action: str, resource: str, entity_id: str | None = None, meta: dict | None = None
) -> None:
    import rbac

    await rbac.audit_log(dict(user.raw), action, resource, entity_id, meta)


async def audit_safe(
    user: StaffUser, action: str, resource: str, entity_id: str | None = None, meta: dict | None = None
) -> None:
    """Seperti `audit`, tetapi tidak pernah gagal: galat dicatat di log (audit setelah commit)."""
    try:
        await audit(user, action, resource, entity_id, meta)
    except Exception:  # noqa: BLE001
        log.exception("estate: audit %s gagal", action)


async def staff_user_exists(org_id: str, user_id: str, *, session: Any = None) -> bool:
    """Staf org aktif (bukan peran platform). Hanya baca `users` legacy."""
    import rbac
    from db import db

    doc = await db.users.find_one(
        {
            "id": user_id,
            "org_id": org_id,
            "is_active": {"$ne": False},
            "role": {"$nin": sorted(rbac.PLATFORM_ROLES)},
        },
        {"_id": 1},
        session=session,
    )
    return doc is not None
