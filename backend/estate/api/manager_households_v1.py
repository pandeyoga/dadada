"""Rute rumah tangga pengelola: batch undangan backfill, daftar/detail, tangguhkan, tautan tertunda."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from platform_data import errors, idempotency, tx
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import staff_auth
from estate.api.deps import (
    EstateStaff,
    IdemRequest,
    ctx_of,
    require_estate_role,
    require_household_staff,
    require_idempotency,
)
from estate.identity import household_service, queries

router = APIRouter(prefix="/api/manager/v1", tags=["estate-manager-households"])

_STRICT = ConfigDict(extra="forbid", strict=True)
_ESTATE = {"x-authz": "estate_admin", "x-money": False, "x-scope": "estate"}
_ROLE = "pengelola_admin"
_EST_R = Depends(require_estate_role(_ROLE, write=False))
_EST_W = Depends(require_estate_role(_ROLE, write=True))
_HH_R = Depends(require_household_staff(_ROLE, write=False))
_HH_W = Depends(require_household_staff(_ROLE, write=True))
_IDEM_BATCH_CREATE = Depends(require_idempotency("manager.v1.invite-batches.create"))
_IDEM_BATCH_SEND = Depends(require_idempotency("manager.v1.invite-batches.send"))
_IDEM_SUSPEND = Depends(require_idempotency("manager.v1.households.suspend"))
_IDEM_REINSTATE = Depends(require_idempotency("manager.v1.households.reinstate"))

# --- DTO keluar: hanya field publik (tanpa `_id`, `*_enc`, `*_hash`, `*_hmac`, nomor HP polos) -----------


class BatchOut(BaseModel):
    model_config = _STRICT
    id: str
    estate_id: str
    household_ids: list[str]
    status: str
    sent_count: int
    version: int


class PendingLinkOut(BaseModel):
    model_config = _STRICT
    id: str
    handover_id: str
    unit_code: str | None
    reason: str
    detail: str | None
    created_at: str


class PendingLinksOut(BaseModel):
    model_config = _STRICT
    items: list[PendingLinkOut]


class OnboardingOut(BaseModel):
    model_config = _STRICT
    source: str
    invite_batch_id: str | None


class HouseholdOut(BaseModel):
    model_config = _STRICT
    id: str
    estate_id: str
    unit_id: str
    unit_code: str
    status: str
    status_reason: str | None
    occupancy: str
    ipl_start_period: str
    onboarding: OnboardingOut
    started_on: str
    ended_on: str | None
    version: int


class HouseholdPageOut(BaseModel):
    model_config = _STRICT
    items: list[HouseholdOut]
    next_cursor: str | None


class MemberOut(BaseModel):
    model_config = _STRICT
    id: str
    person_id: str
    full_name: str | None
    phone_masked: str | None
    role: str
    resides: bool
    permissions: list[str]
    status: str
    valid_from: str | None
    valid_until: str | None
    invite_status: str | None
    invite_expires_at: str | None


class HouseholdDetailOut(HouseholdOut):
    members: list[MemberOut]


def _pick(model: type[BaseModel], doc: dict[str, Any]) -> dict[str, Any]:
    return {k: doc[k] for k in model.model_fields if k in doc}


def _batch(doc: dict) -> dict:
    return BatchOut(**_pick(BatchOut, doc)).model_dump(mode="json")


def _household(doc: dict) -> dict:
    return HouseholdOut(**_pick(HouseholdOut, doc)).model_dump(mode="json")


def _member(doc: dict) -> MemberOut:
    inv = doc.get("invite") or {}
    exp = inv.get("expires_at")
    return MemberOut(
        **_pick(MemberOut, doc),
        invite_status=inv.get("status"),
        invite_expires_at=exp.isoformat() if exp else None,
    )


def _detail(doc: dict) -> dict:
    base = _pick(HouseholdDetailOut, doc) | {"members": [_member(m) for m in doc["members"]]}
    return HouseholdDetailOut(**base).model_dump(mode="json")


def _link(doc: dict) -> PendingLinkOut:
    return PendingLinkOut(**_pick(PendingLinkOut, doc) | {"created_at": doc["created_at"].isoformat()})


# --- DTO masuk ---------------------------------------------------------------------------------------


class BatchIn(BaseModel):
    model_config = _STRICT
    household_ids: list[str] = Field(min_length=1, max_length=500)


class EmptyIn(BaseModel):
    model_config = _STRICT


class StatusChangeIn(BaseModel):
    model_config = _STRICT
    reason: str = Field(min_length=household_service.REASON_MIN, max_length=household_service.REASON_MAX)
    version: int = Field(ge=1)


# --- pembantu tulis ----------------------------------------------------------------------------------


async def _write(
    idem: IdemRequest,
    user: staff_auth.StaffUser,
    fn: Callable[[Any], Awaitable[tuple[int, dict]]],
    *,
    action: str,
    resource: str,
) -> JSONResponse:
    """Tulis idempoten dalam satu transaksi; audit legacy sesudah commit dan tidak pernah menggagalkan."""
    status, body, replayed = await idempotency.execute(
        org_id=idem.org_id,
        actor_key=idem.actor_key,
        route=idem.route,
        key=idem.key,
        body_hash=idem.body_hash,
        fn=fn,
    )
    if not replayed:
        await staff_auth.audit_safe(
            user, action, resource, body.get("id") if isinstance(body, dict) else None
        )
    return JSONResponse(status_code=status, content=body)


async def _write_resumable(
    idem: IdemRequest,
    user: staff_auth.StaffUser,
    fn: Callable[[], Awaitable[tuple[int, dict]]],
    *,
    action: str,
    resource: str,
) -> JSONResponse:
    """Seperti `_write` untuk kerja yang bukan satu transaksi (kirim batch): `fn` mengelola transaksinya
    sendiri. Catatan idempotensi diselesaikan sesudahnya; gagal di tengah -> catatan dibuang, kunci yang
    sama menjalankan ulang (dapat dilanjutkan)."""
    begun = await idempotency.begin(
        org_id=idem.org_id, actor_key=idem.actor_key, route=idem.route, key=idem.key, body_hash=idem.body_hash
    )
    if begun.replay is not None:
        return JSONResponse(status_code=begun.replay[0], content=begun.replay[1])
    try:
        status, body = await fn()
        await tx.run_in_transaction(lambda s: idempotency.complete(s, begun, status, body))
    except BaseException:
        await idempotency.abandon(begun)
        raise
    await staff_auth.audit_safe(user, action, resource, body.get("id"))
    return JSONResponse(status_code=status, content=body)


def _ctx_at(staff: EstateStaff):
    return replace(ctx_of(staff.user), estate_id=staff.estate_id)


# --- tautan tertunda ---------------------------------------------------------------------------------


@router.get("/estates/{eid}/pending-links", response_model=PendingLinksOut, openapi_extra=_ESTATE)
async def list_pending_links(eid: str, staff: EstateStaff = _EST_R) -> dict:
    ctx = ctx_of(staff.user)
    estate = await queries.get_estate(ctx, eid)
    rows = await queries.list_pending_links(ctx, estate["project_id"]) if estate else []
    return {"items": [_link(d).model_dump(mode="json") for d in rows]}


# --- batch undangan ----------------------------------------------------------------------------------


@router.post("/estates/{eid}/invite-batches", response_model=BatchOut, status_code=201, openapi_extra=_ESTATE)
async def create_invite_batch(
    eid: str, body: BatchIn, staff: EstateStaff = _EST_W, idem: IdemRequest = _IDEM_BATCH_CREATE
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await household_service.create_invite_batch(
            ctx_of(staff.user), eid, body.household_ids, session=session
        )
        return 201, _batch(doc)

    return await _write(idem, staff.user, fn, action="estate_invite_batch_create", resource="invite_batch")


@router.post("/estates/{eid}/invite-batches/{batch_id}/send", response_model=BatchOut, openapi_extra=_ESTATE)
async def send_invite_batch(
    eid: str,
    batch_id: str,
    body: EmptyIn,
    staff: EstateStaff = _EST_W,
    idem: IdemRequest = _IDEM_BATCH_SEND,
) -> JSONResponse:
    async def fn() -> tuple[int, dict]:
        return 200, _batch(await household_service.send_invite_batch(ctx_of(staff.user), eid, batch_id))

    return await _write_resumable(
        idem, staff.user, fn, action="estate_invite_batch_send", resource="invite_batch"
    )


# --- rumah tangga ------------------------------------------------------------------------------------


@router.get("/estates/{eid}/households", response_model=HouseholdPageOut, openapi_extra=_ESTATE)
async def list_households(
    eid: str,
    status: Literal["pending_activation", "active", "suspended", "ended"] | None = None,
    cursor: str | None = Query(None, min_length=1, max_length=64),
    limit: int = Query(50, ge=1, le=100),
    staff: EstateStaff = _EST_R,
) -> dict:
    page = await queries.list_households(ctx_of(staff.user), eid, status=status, cursor=cursor, limit=limit)
    return {"items": [_household(d) for d in page["items"]], "next_cursor": page["next_cursor"]}


@router.get("/households/{hid}", response_model=HouseholdDetailOut, openapi_extra=_ESTATE)
async def get_household(hid: str, staff: EstateStaff = _HH_R) -> dict:
    doc = await queries.household_detail(ctx_of(staff.user), hid)
    if doc is None:  # hilang di antara cek peran dan baca
        raise errors.NotFound("Rumah tangga tidak ditemukan.")
    return _detail(doc)


@router.post("/households/{hid}/suspend", response_model=HouseholdOut, openapi_extra=_ESTATE)
async def suspend_household(
    hid: str, body: StatusChangeIn, staff: EstateStaff = _HH_W, idem: IdemRequest = _IDEM_SUSPEND
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await household_service.suspend_household(
            _ctx_at(staff), hid, body.reason, body.version, session=session
        )
        return 200, _household(doc)

    return await _write(idem, staff.user, fn, action="estate_household_suspend", resource="household")


@router.post("/households/{hid}/reinstate", response_model=HouseholdOut, openapi_extra=_ESTATE)
async def reinstate_household(
    hid: str, body: StatusChangeIn, staff: EstateStaff = _HH_W, idem: IdemRequest = _IDEM_REINSTATE
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await household_service.reinstate_household(
            _ctx_at(staff), hid, body.reason, body.version, session=session
        )
        return 200, _household(doc)

    return await _write(idem, staff.user, fn, action="estate_household_reinstate", resource="household")
