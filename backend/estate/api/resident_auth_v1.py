"""Rute auth warga: app-config, OTP/kode staf, refresh berputar (cookie), logout, step-up, perangkat.

Org login = org instance (R3); rute bertoken membaca org dari token. Cookie refresh disetel di sini, bukan
di service. Kode, token, dan nomor HP polos tidak pernah dicatat.
"""

from __future__ import annotations

import os
import re
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse, Response
from platform_data import crypto, errors
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import identity
from estate.adapters.identity import LoginRef
from estate.api.deps_resident import ResidentPrincipal, public_gate, resident_gate
from estate.api.errors import problem_response
from estate.identity import auth_service, tokens
from estate.identity.auth_service import DeviceIn, SessionOut

router = APIRouter(prefix="/api/resident/v1", tags=["estate-resident-auth"])

_STRICT = ConfigDict(extra="forbid", strict=True)
_PUBLIC = {"x-authz": "public", "x-money": False, "x-scope": "none"}
_COOKIE = {"x-authz": "device_cookie", "x-money": False, "x-scope": "none"}
_ACCOUNT = {"x-authz": "resident", "x-money": False, "x-scope": "account"}
_PUB_R = Depends(public_gate(write=False))
_PUB_W = Depends(public_gate(write=True))
_RES_R = Depends(resident_gate(write=False))
_RES_W = Depends(resident_gate(write=True))

COOKIE_NAME = "rdg_refresh"
COOKIE_PATH = "/api/resident/v1/auth"
COOKIE_MAX_AGE = auth_service.IDLE_DAYS * 24 * 3600
OTP_MESSAGE = (
    "Bila nomor terdaftar, kode dikirim lewat WhatsApp. "
    "Belum menerima? Minta kode masuk ke pengelola kawasan."
)
STEP_UP_MESSAGE = (
    "Kode verifikasi dikirim lewat WhatsApp. Belum menerima? Minta kode verifikasi ke pengelola kawasan."
)
_DEMO_HOSTS = frozenset({"localhost", "127.0.0.1", ""})
_DEMO_HOST = re.compile(r"^(demo|trial)\.")

# --- DTO ------------------------------------------------------------------------------------------


class OtpRequestIn(BaseModel):
    model_config = _STRICT
    phone: str = Field(min_length=1, max_length=32)


class OtpVerifyIn(BaseModel):
    model_config = _STRICT
    phone: str = Field(min_length=1, max_length=32)
    code: str = Field(min_length=1, max_length=16)
    device: DeviceIn


class StepUpVerifyIn(BaseModel):
    model_config = _STRICT
    code: str = Field(min_length=1, max_length=16)


class AppEstateOut(BaseModel):
    model_config = _STRICT
    name: str
    emergency_numbers: list[str]


class AppConfigOut(BaseModel):
    model_config = _STRICT
    demo_allowed: bool
    estate_enabled: bool
    api_version: Literal["v1"]
    estate: AppEstateOut | None


class OtpRequestOut(BaseModel):
    model_config = _STRICT
    sent: bool
    masked: str
    dev_code: str | None
    message: str


class ProfileOut(BaseModel):
    model_config = _STRICT
    name: str | None
    phone_masked: str | None


class SessionResponse(BaseModel):
    model_config = _STRICT
    access_token: str
    expires_in: int
    profile: ProfileOut


class StepUpRequestOut(BaseModel):
    model_config = _STRICT
    sent: bool
    dev_code: str | None
    message: str


class StepUpOut(BaseModel):
    model_config = _STRICT
    step_up_until: str


class DeviceOut(BaseModel):
    model_config = _STRICT
    id: str
    name: str
    platform: str
    created_at: str
    last_seen_at: str
    current: bool


class DevicesOut(BaseModel):
    model_config = _STRICT
    items: list[DeviceOut]


# --- pembantu -------------------------------------------------------------------------------------


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _host(request: Request) -> str:
    """Header `Host` tanpa port (IPv6 bertanda kurung tetap utuh)."""
    raw = (request.headers.get("host") or "").strip().lower()
    if raw.startswith("["):
        return raw.split("]", 1)[0] + "]"
    return raw.split(":", 1)[0]


def _cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "false").strip().lower() == "true"


def _cookie_attrs() -> dict:
    return {"path": COOKIE_PATH, "secure": _cookie_secure(), "httponly": True, "samesite": "strict"}


def _clear_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE_NAME, **_cookie_attrs())


def _masked(phone: str | None) -> str | None:
    return crypto.mask_phone(phone) if phone else None


def _session_response(out: SessionOut) -> JSONResponse:
    body = SessionResponse(
        access_token=out.access_token,
        expires_in=out.expires_in,
        profile=ProfileOut(name=out.login.name, phone_masked=_masked(out.login.phone_e164)),
    )
    resp = JSONResponse(content=body.model_dump())
    resp.set_cookie(COOKIE_NAME, out.refresh_token, max_age=COOKIE_MAX_AGE, **_cookie_attrs())
    return resp


def _refresh_cookie(request: Request) -> str:
    """Hanya cookie `rdg_refresh` (body diabaikan). Tanpa cookie -> 401."""
    value = request.cookies.get(COOKIE_NAME)
    if not value:
        raise errors.Unauthenticated()
    return value


# --- konfigurasi aplikasi -------------------------------------------------------------------------


@router.get("/app-config", response_model=AppConfigOut, openapi_extra=_PUBLIC)
async def app_config(request: Request) -> AppConfigOut:
    host = _host(request)
    demo = identity.demo_mode() and (host in _DEMO_HOSTS or bool(_DEMO_HOST.match(host)))
    enabled, estate = await auth_service.app_state(identity.instance_org_id())
    return AppConfigOut(
        demo_allowed=demo,
        estate_enabled=enabled,
        api_version="v1",
        estate=AppEstateOut(**estate) if estate else None,
    )


# --- login ----------------------------------------------------------------------------------------


@router.post("/auth/otp/request", response_model=OtpRequestOut, openapi_extra=_PUBLIC)
async def otp_request(
    body: OtpRequestIn, request: Request, tasks: BackgroundTasks, org_id: str = _PUB_R
) -> OtpRequestOut:
    """Jawaban sama untuk nomor terdaftar dan tidak (kecuali `masked`; `dev_code` hanya mode dev)."""
    phone = identity.normalize_phone(body.phone)
    if phone is None:
        raise errors.InvalidRequest("Nomor HP tidak valid.", context={"reason": "phone_invalid"})
    identity.check_otp_request_limits(_ip(request), phone)
    login = await identity.find_login(org_id, phone)
    issued = await identity.otp_issue(org_id, login, "login")
    if issued.deliver is not None:
        tasks.add_task(issued.deliver)
    masked = crypto.mask_phone(phone)
    return OtpRequestOut(sent=True, masked=masked, dev_code=issued.dev_code, message=OTP_MESSAGE)


@router.post("/auth/otp/verify", response_model=SessionResponse, openapi_extra=_PUBLIC)
async def otp_verify(body: OtpVerifyIn, request: Request, org_id: str = _PUB_W) -> JSONResponse:
    """OTP atau kode staf `purpose=login`. Kunci token diperiksa sebelum kode dipakai."""
    tokens.ensure_configured()
    identity.check_otp_verify_limits(_ip(request))
    phone = identity.normalize_phone(body.phone)
    login: LoginRef | None = await identity.find_login(org_id, phone) if phone else None
    if login is None:
        raise errors.InvalidCode()
    await identity.otp_verify(org_id, login.portal_user_id, body.code, "login")
    out = await auth_service.login(org_id, login, body.device)
    return _session_response(out)


@router.post("/auth/refresh", response_model=SessionResponse, openapi_extra=_COOKIE)
async def refresh(token: str = Depends(_refresh_cookie), org_id: str = _PUB_W) -> JSONResponse:
    """Cookie diputar (R9). Cookie basi atau dipakai ulang -> 401 dan cookie dihapus."""
    try:
        out = await auth_service.refresh(org_id, token)
    except errors.Unauthenticated as exc:
        resp = problem_response(exc)
        _clear_cookie(resp)
        return resp
    return _session_response(out)


@router.post("/auth/logout", status_code=204, response_class=Response, openapi_extra=_COOKIE)
async def logout(token: str = Depends(_refresh_cookie)) -> Response:
    """Selalu 204 bila cookie ada (perangkat dicabut bila cocok); cookie dihapus."""
    await auth_service.logout(identity.instance_org_id(), token)
    resp = Response(status_code=204)
    _clear_cookie(resp)
    return resp


# --- step-up --------------------------------------------------------------------------------------


@router.post("/auth/step-up/request", response_model=StepUpRequestOut, openapi_extra=_ACCOUNT)
async def step_up_request(
    request: Request, tasks: BackgroundTasks, principal: ResidentPrincipal = _RES_R
) -> StepUpRequestOut:
    login = principal.login
    identity.check_otp_request_limits(_ip(request), login.phone_e164 or f"pu:{principal.portal_user_id}")
    issued = await identity.otp_issue(principal.org_id, login, "step_up")
    if issued.deliver is not None:
        tasks.add_task(issued.deliver)
    return StepUpRequestOut(sent=True, dev_code=issued.dev_code, message=STEP_UP_MESSAGE)


@router.post("/auth/step-up/verify", response_model=StepUpOut, openapi_extra=_ACCOUNT)
async def step_up_verify(
    body: StepUpVerifyIn, request: Request, principal: ResidentPrincipal = _RES_W
) -> StepUpOut:
    identity.check_otp_verify_limits(_ip(request))
    at = await auth_service.verify_step_up(
        principal.org_id,
        portal_user_id=principal.portal_user_id,
        device_doc_id=principal.device_doc_id,
        code=body.code,
    )
    return StepUpOut(step_up_until=(at + timedelta(seconds=auth_service.STEP_UP_SECONDS)).isoformat())


# --- perangkat ------------------------------------------------------------------------------------


@router.get("/me/devices", response_model=DevicesOut, openapi_extra=_ACCOUNT)
async def my_devices(principal: ResidentPrincipal = _RES_R) -> DevicesOut:
    docs = await auth_service.list_devices(principal.org_id, principal.portal_user_id)
    items = [
        DeviceOut(
            id=d["id"],
            name=d["name"],
            platform=d["platform"],
            created_at=d["created_at"].isoformat(),
            last_seen_at=d["last_seen_at"].isoformat(),
            current=d["id"] == principal.device_doc_id,
        )
        for d in docs
    ]
    return DevicesOut(items=items)


@router.delete("/me/devices/{did}", status_code=204, response_class=Response, openapi_extra=_ACCOUNT)
async def revoke_my_device(did: str, principal: ResidentPrincipal = _RES_W) -> Response:
    """Perangkat milik akun lain atau org lain -> 404 (bukan 403)."""
    ctx = auth_service.resident_ctx(principal.org_id, principal.portal_user_id)
    await auth_service.revoke_device(ctx, did, "self", owner=principal.portal_user_id)
    return Response(status_code=204)

