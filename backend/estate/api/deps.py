"""Dependensi rute estate: authN/authZ staf, gerbang kesiapan, Idempotency-Key, cek Origin (CSRF)."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import Depends, Request
from platform_data import bizdate, errors, idempotency, readiness

from estate.adapters.staff_auth import StaffUser, ctx_of, current_staff, has_org_role
from estate.identity import queries

__all__ = [
    "ctx_of",
    "gate",
    "IdemRequest",
    "EstateStaff",
    "owned_estate",
    "owned_operator",
    "require_estate_role",
    "require_household_staff",
    "require_idempotency",
    "require_org_owner",
    "require_same_origin",
]

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_NEVER_TRUSTED = frozenset({"", "*", "null"})
_OWN_FETCH_SITES = frozenset({"same-origin", "none"})


def _norm_origin(value: str) -> str:
    return value.strip().rstrip("/").lower()


def _trusted_origins() -> frozenset[str]:
    """`CORS_ORIGINS` + `ESTATE_TRUSTED_ORIGINS` (dipisah koma). `*` dan `null` tidak pernah dipercaya."""
    raw = f"{os.environ.get('CORS_ORIGINS', '')},{os.environ.get('ESTATE_TRUSTED_ORIGINS', '')}"
    return frozenset(o for o in (_norm_origin(x) for x in raw.split(",")) if o not in _NEVER_TRUSTED)


def _https_only() -> bool:
    """`COOKIE_SECURE=true` (dibaca seperti `db.py` legacy) = situs HTTPS; `http://<host>` tidak dipercaya."""
    return os.environ.get("COOKIE_SECURE", "false").lower() == "true"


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
    """ADR 0014. Dipasang `public_api.register` di semua router estate; GET/HEAD/OPTIONS dilewati.

    Lolos bila tanpa Origin/Referer dan tanpa `Sec-Fetch-Site` lintas situs (bukan peramban), Origin sama
    dengan `https://<Host>` (juga `http://<Host>` bila COOKIE_SECURE mati), atau Origin terdaftar."""
    if request.method in _SAFE_METHODS:
        return
    origin = _request_origin(request)
    if origin is None:
        site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if site and site not in _OWN_FETCH_SITES:
            raise errors.CrossOriginRejected()
        return
    host = (request.headers.get("host") or "").strip().lower()
    own = (f"https://{host}",) if _https_only() else (f"http://{host}", f"https://{host}")
    if host and origin in own:
        return
    if origin in _trusted_origins():
        return
    raise errors.CrossOriginRejected()


async def require_org_owner(user: StaffUser = Depends(current_staff)) -> StaffUser:
    if not has_org_role(user, "owner"):
        raise errors.Forbidden()
    return user


def owned_estate(*, write: bool) -> Callable:
    """Gerbang kesiapan dulu (503), lalu owner org + kawasan `eid` milik org (org lain/tidak ada: 404)."""
    _gate = gate(write=write)

    async def _dep(
        eid: str, _ready: StaffUser = Depends(_gate), user: StaffUser = Depends(require_org_owner)
    ) -> StaffUser:
        if await queries.get_estate(ctx_of(user), eid) is None:
            raise errors.NotFound("Kawasan tidak ditemukan.")
        return user

    return _dep


def owned_operator(*, write: bool) -> Callable:
    """Seperti `owned_estate` untuk operator `oid`."""
    _gate = gate(write=write)

    async def _dep(
        oid: str, _ready: StaffUser = Depends(_gate), user: StaffUser = Depends(require_org_owner)
    ) -> StaffUser:
        if await queries.get_operator(ctx_of(user), oid) is None:
            raise errors.NotFound("Operator tidak ditemukan.")
        return user

    return _dep


@dataclass(frozen=True)
class EstateStaff:
    user: StaffUser
    estate_id: str


async def _estate_staff(user: StaffUser, estate: dict, roles: tuple[str, ...]) -> EstateStaff:
    """Owner org lolos (R10); selain itu butuh penugasan `active` berlaku di kawasan dengan irisan `roles`."""
    eid = estate["id"]
    if has_org_role(user, "owner"):
        return EstateStaff(user=user, estate_id=eid)
    today = bizdate.estate_today(estate)
    for a in await queries.active_assignments(ctx_of(user), eid, user.user_id):
        if a["valid_from"] <= today and (a.get("valid_until") is None or today <= a["valid_until"]):
            if not roles or set(a["roles"]) & set(roles):
                return EstateStaff(user=user, estate_id=eid)
    raise errors.Forbidden()


def require_estate_role(*roles: str, write: bool) -> Callable:
    """Gerbang kesiapan dulu (503, T9-a), lalu peran kawasan (R10): owner org lolos semua; selain itu butuh
    penugasan `active` di kawasan ini dengan jendela berlaku (`valid_from <= hari ini <= valid_until`, zona
    kawasan) dan irisan `roles` (tanpa `roles` = penugasan aktif apa pun). Kawasan org lain atau tidak ada
    -> 404, selain itu 403."""
    _gate = gate(write=write)

    async def _dep(
        eid: str, _ready: StaffUser = Depends(_gate), user: StaffUser = Depends(current_staff)
    ) -> EstateStaff:
        est = await queries.get_estate(ctx_of(user), eid)
        if est is None:
            raise errors.NotFound("Kawasan tidak ditemukan.")
        return await _estate_staff(user, est, roles)

    return _dep


def require_household_staff(*roles: str, write: bool) -> Callable:
    """Seperti `require_estate_role` untuk path `/households/{hid}`: kawasan dicari dari rumah tangganya.
    Rumah tangga tidak ada atau milik org lain -> 404 (setelah gerbang kesiapan)."""
    _gate = gate(write=write)

    async def _dep(
        hid: str, _ready: StaffUser = Depends(_gate), user: StaffUser = Depends(current_staff)
    ) -> EstateStaff:
        ctx = ctx_of(user)
        eid = await queries.household_estate_id(user.org_id, hid)
        est = await queries.get_estate(ctx, eid) if eid else None
        if est is None:
            raise errors.NotFound("Rumah tangga tidak ditemukan.")
        return await _estate_staff(user, est, roles)

    return _dep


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


def _request_hash(path: str, body: bytes) -> str:
    """Path ikut di hash: kunci yang sama untuk `{hid}`/`{batch_id}` lain bukan ulangan (422)."""
    return hashlib.sha256(f"{path}\n{idempotency.body_hash(body)}".encode()).hexdigest()


def require_idempotency(route: str) -> Callable:
    async def _dep(request: Request, user: StaffUser = Depends(current_staff)) -> IdemRequest:
        body = await request.body()
        return IdemRequest(
            org_id=user.org_id,
            actor_key=f"staff:{user.user_id}",
            route=route,
            key=request.headers.get("Idempotency-Key"),
            body_hash=_request_hash(request.url.path, body),
        )

    _dep._pd_idempotency = True  # type: ignore[attr-defined]
    return _dep
