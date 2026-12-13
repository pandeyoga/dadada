"""Dependensi rute estate: authN/authZ staf, gerbang kesiapan, Idempotency-Key, cek Origin (CSRF)."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import Depends, Request
from platform_data import errors, idempotency, readiness

from estate.adapters.staff_auth import StaffUser, ctx_of, current_staff, has_org_role

__all__ = ["ctx_of", "gate", "IdemRequest", "require_idempotency", "require_org_owner", "require_same_origin"]

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_NEVER_TRUSTED = frozenset({"", "*", "null"})


def _norm_origin(value: str) -> str:
    return value.strip().rstrip("/").lower()


def _trusted_origins() -> frozenset[str]:
    """`CORS_ORIGINS` + `ESTATE_TRUSTED_ORIGINS` (dipisah koma). `*` dan `null` tidak pernah dipercaya."""
    raw = f"{os.environ.get('CORS_ORIGINS', '')},{os.environ.get('ESTATE_TRUSTED_ORIGINS', '')}"
    return frozenset(o for o in (_norm_origin(x) for x in raw.split(",")) if o not in _NEVER_TRUSTED)


def _request_origin(request: Request) -> str | None:
    """Origin peramban; tanpa `Origin` pakai skema+host dari `Referer`. None = bukan peramban."""
    origin = request.headers.get("origin")
    if origin is not None:
        return _norm_origin(origin)
    referer = request.headers.get("referer")
    if referer is None:
        return None
    parts = urlsplit(referer.strip())
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else "null"


async def require_same_origin(request: Request) -> None:
    """ADR 0014. Dipasang `public_api.register` di semua router estate; metode aman dilewati.

    Lolos bila tanpa Origin/Referer (bukan peramban), host Origin sama dengan `Host`,
    atau Origin terdaftar."""
    if request.method not in _UNSAFE_METHODS:
        return
    origin = _request_origin(request)
    if origin is None:
        return
    host = (request.headers.get("host") or "").strip().lower()
    if host and origin in (f"http://{host}", f"https://{host}"):
        return
    if origin in _trusted_origins():
        return
    raise errors.CrossOriginRejected()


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
