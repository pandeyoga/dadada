"""Rute rumah tangga pengelola: batch undangan backfill, daftar/detail, tangguhkan, tautan tertunda, kode
masuk anggota (R16, dicatat di `access_audit_logs`)."""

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
from estate.compliance import service as compliance
from estate.identity import auth_service, household_service, queries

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
_IDEM_LOGIN_CODE = Depends(require_idempotency("manager.v1.members.login-code"))
_NO_STORE = {"Cache-Control": "no-store"}
_BATCH_LIST_LIMIT = 50

# --- DTO keluar: hanya field publik (tanpa `_id`, `*_enc`, `*_hash`, `*_hmac`, nomor HP polos) -----------


class BatchOut(BaseModel):
    model_config = _STRICT
    id: str
    estate_id: str
    household_ids: list[str]
    status: str
    sent_count: int
    version: int


class BatchesOut(BaseModel):
    model_config = _STRICT
    items: list[BatchOut]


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
    """`owner_invite_open`: ada anggota pemilik `invited`/`active`. Rumah tangga `pending_activation` tanpa
    itu (belum diundang, atau undangan pemiliknya kedaluwarsa) boleh masuk batch undangan baru (I-1)."""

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
    owner_invite_open: bool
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


class LoginCodeOut(BaseModel):
    """Respons pertama memuat `code` dan `login_with` (nomor login bermasker). Putar ulang (R16) hanya
    `{replayed: true, expires_at, ttl_minutes}`: kode tidak pernah disimpan."""

    model_config = _STRICT
    code: str | None = None
    expires_at: str
    ttl_minutes: int
    login_with: str | None = None
    replayed: bool = False


def _pick(model: type[BaseModel], doc: dict[str, Any]) -> dict[str, Any]:
    return {k: doc[k] for k in model.model_fields if k in doc}


def _batch(doc: dict) -> dict:
    return BatchOut(**_pick(BatchOut, doc)).model_dump(mode="json")


def _household(doc: dict) -> dict:
    return HouseholdOut(**_pick(HouseholdOut, doc)).model_dump(mode="json")


async def _changed(doc: dict, staff: EstateStaff, session: Any) -> tuple[int, dict]:
    """Jawaban tangguhkan/hidupkan lagi: rumah tangga + `owner_invite_open`, dibaca di transaksi yang sama."""
    invited = await queries.open_owner_households(
        ctx_of(staff.user), doc["estate_id"], [doc["id"]], session=session
    )
    return 200, _household({**doc, "owner_invite_open": doc["id"] in invited})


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


class LoginCodeIn(BaseModel):
    """Alasan `step_up` (>= 10 karakter) diperiksa service (422 `invalid_request`), bukan skema (400)."""

    model_config = _STRICT
    purpose: Literal["login", "step_up"]
    reason: str | None = Field(None, max_length=household_service.REASON_MAX)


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


@router.get("/estates/{eid}/invite-batches", response_model=BatchesOut, openapi_extra=_ESTATE)
async def list_invite_batches(
    eid: str, status: Literal["draft", "sending", "sent"] | None = None, staff: EstateStaff = _EST_R
) -> dict:
    """Batch kawasan terbaru dulu (maks. 50). Klien memuat `draft`/`sending` untuk melanjutkan kirim."""
    rows = await queries.list_invite_batches(ctx_of(staff.user), eid, status=status, limit=_BATCH_LIST_LIMIT)
    return {"items": [_batch(d) for d in rows]}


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
        return await _changed(doc, staff, session)

    return await _write(idem, staff.user, fn, action="estate_household_suspend", resource="household")


@router.post("/households/{hid}/reinstate", response_model=HouseholdOut, openapi_extra=_ESTATE)
async def reinstate_household(
    hid: str, body: StatusChangeIn, staff: EstateStaff = _HH_W, idem: IdemRequest = _IDEM_REINSTATE
) -> JSONResponse:
    async def fn(session: Any) -> tuple[int, dict]:
        doc = await household_service.reinstate_household(
            _ctx_at(staff), hid, body.reason, body.version, session=session
        )
        return await _changed(doc, staff, session)

    return await _write(idem, staff.user, fn, action="estate_household_reinstate", resource="household")


# --- kode masuk anggota (R16, T12-a) -----------------------------------------------------------------


@router.post("/households/{hid}/members/{mid}/login-code", response_model=LoginCodeOut, openapi_extra=_ESTATE)
async def issue_login_code(
    hid: str, mid: str, body: LoginCodeIn, staff: EstateStaff = _HH_W, idem: IdemRequest = _IDEM_LOGIN_CODE
) -> JSONResponse:
    """Kode diterbitkan lewat adapter SEBELUM transaksi. Transaksi mencatat `access_audit_logs` dan
    menyelesaikan catatan idempotensi tanpa `code`; putar ulang menjawab tanpa kode. Bila transaksi gagal,
    kode itu tidak pernah tampil dan digantikan kode dari permintaan berikutnya."""
    begun = await idempotency.begin(
        org_id=idem.org_id, actor_key=idem.actor_key, route=idem.route, key=idem.key, body_hash=idem.body_hash
    )
    if begun.replay is not None:
        return JSONResponse(status_code=begun.replay[0], content=begun.replay[1], headers=_NO_STORE)
    ctx = _ctx_at(staff)
    reason = (body.reason or "").strip() or None
    ttl = auth_service.STAFF_CODE_TTL_MINUTES
    try:
        issued, login_with = await auth_service.staff_login_code(
            ctx, staff.user, hid=hid, mid=mid, purpose=body.purpose, reason=reason
        )
        expires_at = issued.expires_at.isoformat()
        stored = {"replayed": True, "expires_at": expires_at, "ttl_minutes": ttl}

        async def fn(session: Any) -> None:
            await compliance.record_access(
                ctx,
                action="staff_login_code",
                target={"type": "household_member", "id": mid},
                reason=reason or "login",
                ip_hash=None,
                session=session,
            )
            await idempotency.complete(session, begun, 200, stored)

        await tx.run_in_transaction(fn)
    except BaseException:
        await idempotency.abandon(begun)
        raise
    out = LoginCodeOut(
        code=issued.code, expires_at=expires_at, ttl_minutes=ttl, login_with=login_with, replayed=False
    )
    return JSONResponse(status_code=200, content=out.model_dump(), headers=_NO_STORE)
