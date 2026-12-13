"""Dependensi rute estate: authN/authZ staf, gerbang kesiapan, Idempotency-Key."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from platform_data import errors, idempotency, readiness

from estate.adapters.staff_auth import StaffUser, ctx_of, current_staff, has_org_role

__all__ = ["ctx_of", "gate", "IdemRequest", "require_idempotency", "require_org_owner"]


async def require_org_owner(user: StaffUser = Depends(current_staff)) -> StaffUser:
    if not has_org_role(user, "owner"):
        raise errors.Forbidden()
    return user


def gate(*, write: bool, require_enabled: bool = True) -> Callable:
    async def _gate(user: StaffUser = Depends(current_staff)) -> StaffUser:
        if write:
            await readiness.write_gate(user.org_id, require_enabled=require_enabled)
        else:
            await readiness.read_gate(user.org_id)
        return user

    return _gate


@dataclass(frozen=True)
class IdemRequest:
    org_id: str
    actor_key: str
    route: str
    key: str | None
    body_hash: str


def require_idempotency(route: str) -> Callable:
    async def _dep(request: Request, user: StaffUser = Depends(current_staff)) -> IdemRequest:
        body = await request.body()
        return IdemRequest(
            org_id=user.org_id,
            actor_key=f"staff:{user.user_id}",
            route=route,
            key=request.headers.get("Idempotency-Key"),
            body_hash=idempotency.body_hash(body),
        )

    _dep._pd_idempotency = True  # type: ignore[attr-defined]
    return _dep
