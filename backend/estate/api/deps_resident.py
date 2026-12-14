"""Dependensi rute warga: sesi `resident_app` (otorisasi dibaca dari DB tiap permintaan, DD-07), gerbang
kesiapan per org token atau org instance, step-up, keanggotaan rumah tangga, dan Idempotency-Key warga."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import Depends, Request
from platform_data import bizdate, errors, readiness

from estate.adapters import identity
from estate.adapters.identity import LoginRef
from estate.api.deps import IdemRequest, _request_hash
from estate.identity import auth_service, queries, roles, tokens

__all__ = [
    "MemberPrincipal",
    "ResidentPrincipal",
    "public_gate",
    "require_member",
    "require_resident",
    "require_resident_idempotency",
    "require_step_up",
    "resident_gate",
]


@dataclass(frozen=True)
class ResidentPrincipal:
    org_id: str
    portal_user_id: str
    device_doc_id: str
    login: LoginRef
    step_up_at: datetime | None
    step_up_method: str | None


def _bearer(request: Request) -> str | None:
    """Hanya header `Authorization: Bearer` (bukan cookie atau query): token akses ada di memori klien."""
    scheme, _, value = (request.headers.get("authorization") or "").partition(" ")
    value = value.strip()
    return value if scheme.lower() == "bearer" and value else None


async def require_resident(request: Request) -> ResidentPrincipal:
    """Bearer -> `decode_access` -> perangkat `active`, `idle_expires_at > now`, milik `sub` -> login aktif.
    Gagal apa pun -> 401 `unauthenticated` + `WWW-Authenticate: Bearer`. Kunci token tidak sah -> 503."""
    token = _bearer(request)
    if token is None:
        raise errors.Unauthenticated()
    claims = tokens.decode_access(token)
    dev = await auth_service.session_device(claims.org_id, claims.did)
    if (
        dev is None
        or dev["status"] != "active"
        or dev["portal_user_id"] != claims.sub
        or dev["idle_expires_at"] <= bizdate.now_utc()
    ):
        raise errors.Unauthenticated()
    login = await identity.get_login(claims.org_id, claims.sub)
    if login is None:
        raise errors.Unauthenticated()
    return ResidentPrincipal(
        org_id=claims.org_id,
        portal_user_id=claims.sub,
        device_doc_id=claims.did,
        login=login,
        step_up_at=dev.get("step_up_at"),
        step_up_method=dev.get("step_up_method"),
    )


def resident_gate(*, write: bool) -> Callable:
    """Sesi warga dulu (org dibaca dari token, R3), lalu kesiapan org itu (503)."""

    async def _gate(principal: ResidentPrincipal = Depends(require_resident)) -> ResidentPrincipal:
        if write:
            await readiness.write_gate(principal.org_id)
        else:
            await readiness.read_gate(principal.org_id)
        return principal

    return _gate


def public_gate(*, write: bool) -> Callable:
    """Kesiapan org instance (R3) untuk rute publik; mengembalikan org itu."""

    async def _gate() -> str:
        org_id = identity.instance_org_id()
        if write:
            await readiness.write_gate(org_id)
        else:
            await readiness.read_gate(org_id)
        return org_id

    return _gate


def require_step_up(principal: ResidentPrincipal = Depends(require_resident)) -> ResidentPrincipal:
    """`now - step_up_at <= STEP_UP_SECONDS` di perangkat ini, selain itu `StepUpRequired` (403)."""
    at = principal.step_up_at
    window = timedelta(seconds=auth_service.STEP_UP_SECONDS)
    if at is None or bizdate.now_utc() - at > window:
        raise errors.StepUpRequired()
    return principal


@dataclass(frozen=True)
class MemberPrincipal:
    principal: ResidentPrincipal
    household: dict
    member: dict
    estate: dict


def require_member(permission: str | None = None, *, write: bool = False, step_up: bool = False) -> Callable:
    """Path `{hid}`. Urutan: sesi (401) dan kesiapan org (503) lebih dulu; lalu rumah tangga org ini yang
    belum `ended` dengan keanggotaan `active` login ini yang `valid_from <= hari ini <= valid_until` (zona
    kawasan), selain itu 404 (bukan anggota; rumah tangga lain atau org lain tidak dibedakan); lalu
    `permission` harus di `member.permissions ∩ role_bounds(...)`, selain itu 403; terakhir step-up bila
    diminta (403)."""
    _gate = resident_gate(write=write)

    async def _dep(hid: str, principal: ResidentPrincipal = Depends(_gate)) -> MemberPrincipal:
        found = await queries.member_context(
            principal.org_id, hid, principal.portal_user_id, principal.login.phone_e164
        )
        if found is None:
            raise errors.NotFound("Rumah tangga tidak ditemukan.")
        household, member, estate = found
        if permission is not None:
            if permission not in roles.effective_permissions(member, household["bill_to"]["type"]):
                raise errors.Forbidden()
        if step_up:
            require_step_up(principal)
        return MemberPrincipal(principal=principal, household=household, member=member, estate=estate)

    return _dep


def require_resident_idempotency(route: str) -> Callable:
    """Seperti `deps.require_idempotency`: aktor `resident:<portal_user_id>`, path ikut di hash (T9-d)."""

    async def _dep(request: Request, principal: ResidentPrincipal = Depends(require_resident)) -> IdemRequest:
        body = await request.body()
        return IdemRequest(
            org_id=principal.org_id,
            actor_key=f"resident:{principal.portal_user_id}",
            route=route,
            key=request.headers.get("Idempotency-Key"),
            body_hash=_request_hash(request.url.path, body),
        )

    _dep._pd_idempotency = True  # type: ignore[attr-defined]
    return _dep
