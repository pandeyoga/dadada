"""Rute warga: profil dan rumah tangga sendiri, undangan (R11), anggota rumah tangga (step-up), kontak
darurat, notifikasi in-app sendiri.

Otorisasi dibaca dari DB tiap permintaan (`require_member`): rumah tangga lain atau org lain -> 404, anggota
tanpa izin -> 403. Nomor HP warga keluar hanya bermasker. Login penerima undangan dibuat lewat fungsi legacy
sebelum transaksi estate (R6).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from platform_data import bizdate, crypto, errors, idempotency, tx
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import identity
from estate.api.deps import IdemRequest
from estate.api.deps_resident import (
    MemberPrincipal,
    ResidentPrincipal,
    require_member,
    require_resident_idempotency,
    resident_gate,
)
from estate.api.resident_auth_v1 import ProfileOut
from estate.communication import queries as notification_queries
from estate.communication import service as notifications
from estate.identity import auth_service, member_service, queries
from estate.identity.member_service import EmergencyContactIn, MemberInviteIn

router = APIRouter(prefix="/api/resident/v1", tags=["estate-resident"])

_STRICT = ConfigDict(extra="forbid", strict=True)
_ACCOUNT = {"x-authz": "resident", "x-money": False, "x-scope": "account"}
_HOUSEHOLD = {"x-authz": "household_member", "x-money": False, "x-scope": "household"}
_DAY = r"^\d{4}-\d{2}-\d{2}$"
_RES_R = Depends(resident_gate(write=False))
_RES_W = Depends(resident_gate(write=True))
_MEMBER_R = Depends(require_member())
_MANAGE_W = Depends(require_member("members.manage", write=True, step_up=True))
_CONTACTS_W = Depends(require_member("members.manage", write=True))
_IDEM_ACCEPT = Depends(require_resident_idempotency("resident.v1.invitations.accept"))
_IDEM_INVITE = Depends(require_resident_idempotency("resident.v1.members.invite"))
_IDEM_UPDATE = Depends(require_resident_idempotency("resident.v1.members.update"))
_IDEM_REVOKE = Depends(require_resident_idempotency("resident.v1.members.revoke"))
_IDEM_CONTACTS = Depends(require_resident_idempotency("resident.v1.emergency-contacts.put"))

# --- DTO keluar (tanpa `_id`, `*_hash`, nomor HP warga polos) ---------------------------------------


class CapabilitiesOut(BaseModel):
    model_config = _STRICT
    resident: bool
    buyer: bool
    partner: bool


class MyHouseholdOut(BaseModel):
    model_config = _STRICT
    id: str
    unit_code: str
    estate_name: str
    role: str
    status: str


class MeOut(BaseModel):
    model_config = _STRICT
    profile: ProfileOut
    capabilities: CapabilitiesOut
    households: list[MyHouseholdOut]


class InvitationOut(BaseModel):
    """Sebelum menerima, penerima hanya melihat unit dan kawasan (N-24): tanpa nama/anggota lain."""

    model_config = _STRICT
    id: str
    estate_name: str
    unit_code: str
    role: str
    expires_at: str


class InvitationsOut(BaseModel):
    model_config = _STRICT
    items: list[InvitationOut]


class AcceptOut(BaseModel):
    model_config = _STRICT
    member_id: str
    household: MyHouseholdOut


class ResidentMemberOut(BaseModel):
    model_config = _STRICT
    id: str
    name: str | None
    role: str
    status: str
    phone_masked: str | None
    permissions: list[str]
    valid_until: str | None
    version: int


class ResidentMembersOut(BaseModel):
    model_config = _STRICT
    items: list[ResidentMemberOut]


class EmergencyContactOut(BaseModel):
    """Nomor kontak darurat utuh: dipakai untuk menelepon dan untuk mengirim ulang daftar lewat PUT."""

    model_config = _STRICT
    name: str
    phone_e164: str
    relation: str


class EmergencyContactsOut(BaseModel):
    model_config = _STRICT
    contacts: list[EmergencyContactOut]
    version: int


class NotificationRefOut(BaseModel):
    model_config = _STRICT
    type: str
    id: str


class NotificationOut(BaseModel):
    """Tanpa `portal_user_id`, `household_id`, `dedup_key`, dan `purge_after`: tujuan navigasi lewat `ref`."""

    model_config = _STRICT
    id: str
    kind: str
    title: str
    body: str
    ref: NotificationRefOut
    read_at: str | None
    created_at: str


class NotificationsOut(BaseModel):
    model_config = _STRICT
    items: list[NotificationOut]
    next_cursor: str | None


class ReadAllOut(BaseModel):
    model_config = _STRICT
    updated: int


# --- DTO masuk ---------------------------------------------------------------------------------------


class ConsentIn(BaseModel):
    model_config = _STRICT
    text_version: str = Field(min_length=1, max_length=40)


class AcceptIn(BaseModel):
    model_config = _STRICT
    consent: ConsentIn


class MemberPatchIn(BaseModel):
    """`null`/tanpa field = tidak diubah. Hanya mempersempit (lihat `member_service.update_member`)."""

    model_config = _STRICT
    permissions: list[str] | None = Field(None, max_length=5)
    valid_until: str | None = Field(None, pattern=_DAY)
    version: int = Field(ge=1)


class EmergencyContactsIn(BaseModel):
    model_config = _STRICT
    contacts: list[EmergencyContactIn] = Field(max_length=member_service.MAX_EMERGENCY_CONTACTS)
    version: int = Field(ge=1)


# --- pembantu ----------------------------------------------------------------------------------------


def _ctx(p: ResidentPrincipal) -> Any:
    return auth_service.resident_ctx(p.org_id, p.portal_user_id)


def _mine(member: dict, household: dict, estate: dict) -> MyHouseholdOut:
    return MyHouseholdOut(
        id=household["id"],
        unit_code=household["unit_code"],
        estate_name=estate["name"],
        role=member["role"],
        status=household["status"],
    )


def _shown_name(doc: dict) -> str | None:
    """Undangan yang belum diterima (juga yang dicabut/kedaluwarsa sebelum diterima) menampilkan nama
    ketikan pengundang (`invite.name`), bukan `persons.full_name`: nomor yang sudah dikenal sistem tidak
    boleh membuka nama tersimpannya ke pengundang (T11-b). Nama orang hanya untuk anggota yang menerima."""
    invite = doc.get("invite")
    if doc["status"] == "invited" or (invite is not None and invite.get("status") != "accepted"):
        return (invite or {}).get("name")
    return doc.get("full_name")


def _member_out(doc: dict) -> dict:
    return ResidentMemberOut(
        id=doc["id"],
        name=_shown_name(doc),
        role=doc["role"],
        status=doc["status"],
        phone_masked=doc.get("phone_masked"),
        permissions=list(doc["permissions"]),
        valid_until=doc.get("valid_until"),
        version=doc["version"],
    ).model_dump()


async def _view(ctx: Any, doc: dict, session: Any) -> dict:
    return _member_out((await queries.with_people(ctx, [doc], session=session))[0])


def _notification(doc: dict) -> dict:
    read_at = doc.get("read_at")
    return NotificationOut(
        id=doc["id"],
        kind=doc["kind"],
        title=doc["title"],
        body=doc["body"],
        ref=NotificationRefOut(**doc["ref"]),
        read_at=read_at.isoformat() if read_at else None,
        created_at=doc["created_at"].isoformat(),
    ).model_dump()


def _contacts(household: dict) -> dict:
    rows = [EmergencyContactOut(**c) for c in household.get("emergency_contacts") or []]
    return EmergencyContactsOut(contacts=rows, version=household["version"]).model_dump()


async def _write(idem: IdemRequest, fn: Callable[[Any], Awaitable[tuple[int, dict]]]) -> JSONResponse:
    status, body, _ = await idempotency.execute(
        org_id=idem.org_id,
        actor_key=idem.actor_key,
        route=idem.route,
        key=idem.key,
        body_hash=idem.body_hash,
        fn=fn,
    )
    return JSONResponse(status_code=status, content=body)


async def _invitee(iid: str, principal: ResidentPrincipal = _RES_W) -> ResidentPrincipal:
    """Undangan `iid` (status apa pun, agar putar ulang tetap jalan) milik orang login ini; selain itu 404
    sebelum body divalidasi (warga lain atau org lain tidak dibedakan)."""
    p = principal
    if await queries.login_member(p.org_id, iid, p.portal_user_id, p.login.phone_e164) is None:
        raise errors.NotFound("Undangan tidak ditemukan.")
    return principal


# --- akun ----------------------------------------------------------------------------------------------


@router.get("/me", response_model=MeOut, openapi_extra=_ACCOUNT)
async def me(principal: ResidentPrincipal = _RES_R) -> dict:
    login = principal.login
    rows = await queries.memberships_for_login(principal.org_id, principal.portal_user_id, login.phone_e164)
    profile = ProfileOut(
        name=login.name, phone_masked=crypto.mask_phone(login.phone_e164) if login.phone_e164 else None
    )
    return MeOut(
        profile=profile,
        capabilities=CapabilitiesOut(resident=bool(rows), buyer=False, partner=False),
        households=[_mine(r["member"], r["household"], r["estate"]) for r in rows],
    ).model_dump()


@router.get("/me/invitations", response_model=InvitationsOut, openapi_extra=_ACCOUNT)
async def my_invitations(principal: ResidentPrincipal = _RES_R) -> dict:
    p = principal
    rows = await queries.invitations_for_login(p.org_id, p.portal_user_id, p.login.phone_e164)
    items = [
        InvitationOut(
            id=r["member"]["id"],
            estate_name=r["estate"]["name"],
            unit_code=r["household"]["unit_code"],
            role=r["member"]["role"],
            expires_at=r["member"]["invite"]["expires_at"].isoformat(),
        )
        for r in rows
    ]
    return InvitationsOut(items=items).model_dump()


@router.post("/invitations/{iid}/accept", response_model=AcceptOut, openapi_extra=_ACCOUNT)
async def accept_invitation(
    iid: str,
    body: AcceptIn,
    principal: ResidentPrincipal = Depends(_invitee),
    idem: IdemRequest = _IDEM_ACCEPT,
) -> JSONResponse:
    ctx = _ctx(principal)

    async def fn(session: Any) -> tuple[int, dict]:
        m = await member_service.accept_invitation(
            ctx,
            portal_user_id=principal.portal_user_id,
            phone_e164=principal.login.phone_e164,
            device_id=principal.device_doc_id,
            member_id=iid,
            consent_text_version=body.consent.text_version,
            session=session,
        )
        household = await queries.get_household(ctx, m["estate_id"], m["household_id"], session=session)
        estate = await queries.get_estate(ctx, m["estate_id"])
        if household is None or estate is None:  # pragma: no cover - dibaca di transaksi yang sama
            raise errors.NotFound("Rumah tangga tidak ditemukan.")
        return 200, AcceptOut(member_id=m["id"], household=_mine(m, household, estate)).model_dump()

    return await _write(idem, fn)


# --- notifikasi (milik login sendiri; milik warga lain -> 404) ---------------------------------------


@router.get("/me/notifications", response_model=NotificationsOut, openapi_extra=_ACCOUNT)
async def my_notifications(
    cursor: str | None = Query(None, min_length=1, max_length=64),
    limit: int = Query(20, ge=1, le=100),
    principal: ResidentPrincipal = _RES_R,
) -> dict:
    page = await notification_queries.list_notifications(
        principal.org_id, principal.portal_user_id, cursor=cursor, limit=limit
    )
    return {"items": [_notification(d) for d in page["items"]], "next_cursor": page["next_cursor"]}


@router.post("/me/notifications/read-all", response_model=ReadAllOut, openapi_extra=_ACCOUNT)
async def read_all_notifications(principal: ResidentPrincipal = _RES_W) -> dict:
    ctx = _ctx(principal)
    n = await tx.run_in_transaction(
        lambda s: notifications.mark_all_read(ctx, principal.portal_user_id, session=s)
    )
    return {"updated": n}


@router.post("/me/notifications/{nid}/read", response_model=NotificationOut, openapi_extra=_ACCOUNT)
async def read_notification(nid: str, principal: ResidentPrincipal = _RES_W) -> dict:
    ctx = _ctx(principal)
    doc = await tx.run_in_transaction(
        lambda s: notifications.mark_read(ctx, principal.portal_user_id, nid, session=s)
    )
    return _notification(doc)


# --- anggota rumah tangga ----------------------------------------------------------------------------


@router.get("/households/{hid}/members", response_model=ResidentMembersOut, openapi_extra=_HOUSEHOLD)
async def list_members(hid: str, mp: MemberPrincipal = _MEMBER_R) -> dict:
    rows = await queries.household_members(_ctx(mp.principal), mp.household["estate_id"], hid)
    return {"items": [_member_out(r) for r in rows]}


@router.post(
    "/households/{hid}/members", response_model=ResidentMemberOut, status_code=201, openapi_extra=_HOUSEHOLD
)
async def invite_member(
    hid: str, body: MemberInviteIn, mp: MemberPrincipal = _MANAGE_W, idem: IdemRequest = _IDEM_INVITE
) -> JSONResponse:
    """Aturan tanpa DB dulu, lalu pra-cek orang penerima (anak/orang tergabung ditolak, T11-g), baru login
    penerima lewat fungsi legacy di luar transaksi estate (R6): undangan yang ditolak tidak membuat login;
    bila transaksi batal, login tanpa keanggotaan tertinggal (aman). Galat adapter sudah problem+json."""
    p = mp.principal
    ctx = _ctx(p)
    member_service.check_invite(mp.member, mp.household, body, bizdate.estate_today(mp.estate))
    await member_service.check_invitee(ctx, body)
    await identity.ensure_login_for_invite(p.org_id, body.phone, body.full_name)

    async def fn(session: Any) -> tuple[int, dict]:
        doc = await member_service.invite_member(
            ctx, actor_member=mp.member, household=mp.household, data=body, session=session
        )
        return 201, await _view(ctx, doc, session)

    return await _write(idem, fn)


@router.patch("/households/{hid}/members/{mid}", response_model=ResidentMemberOut, openapi_extra=_HOUSEHOLD)
async def update_member(
    hid: str, mid: str, body: MemberPatchIn, mp: MemberPrincipal = _MANAGE_W, idem: IdemRequest = _IDEM_UPDATE
) -> JSONResponse:
    ctx = _ctx(mp.principal)

    async def fn(session: Any) -> tuple[int, dict]:
        doc = await member_service.update_member(
            ctx,
            actor_member=mp.member,
            household=mp.household,
            member_id=mid,
            permissions=body.permissions,
            valid_until=body.valid_until,
            version=body.version,
            session=session,
        )
        return 200, await _view(ctx, doc, session)

    return await _write(idem, fn)


@router.delete("/households/{hid}/members/{mid}", response_model=ResidentMemberOut, openapi_extra=_HOUSEHOLD)
async def revoke_member(
    hid: str,
    mid: str,
    version: int = Query(ge=1),
    mp: MemberPrincipal = _MANAGE_W,
    idem: IdemRequest = _IDEM_REVOKE,
) -> JSONResponse:
    ctx = _ctx(mp.principal)

    async def fn(session: Any) -> tuple[int, dict]:
        doc = await member_service.revoke_member(
            ctx,
            actor_member=mp.member,
            household=mp.household,
            member_id=mid,
            version=version,
            session=session,
        )
        return 200, await _view(ctx, doc, session)

    return await _write(idem, fn)


# --- kontak darurat ----------------------------------------------------------------------------------


@router.get(
    "/households/{hid}/emergency-contacts", response_model=EmergencyContactsOut, openapi_extra=_HOUSEHOLD
)
async def emergency_contacts(hid: str, mp: MemberPrincipal = _MEMBER_R) -> dict:
    return _contacts(mp.household)


@router.put(
    "/households/{hid}/emergency-contacts", response_model=EmergencyContactsOut, openapi_extra=_HOUSEHOLD
)
async def put_emergency_contacts(
    hid: str, body: EmergencyContactsIn, mp: MemberPrincipal = _CONTACTS_W, idem: IdemRequest = _IDEM_CONTACTS
) -> JSONResponse:
    ctx = _ctx(mp.principal)

    async def fn(session: Any) -> tuple[int, dict]:
        household = await member_service.set_emergency_contacts(
            ctx, household=mp.household, contacts=body.contacts, version=body.version, session=session
        )
        return 200, _contacts(household)

    return await _write(idem, fn)
