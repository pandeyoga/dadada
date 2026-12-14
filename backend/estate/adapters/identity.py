"""Adapter identitas: satu-satunya jalan estate ke login portal legacy (`portal_otp`, `portal_users`).

Impor legacy malas. Setiap `HTTPException` legacy diterjemahkan ke `PDError`. Kode, token, dan nomor HP
polos tidak pernah masuk log; yang dicatat hanya id internal.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException
from platform_data import errors
from pymongo.errors import DuplicateKeyError

from estate.adapters.staff_auth import StaffUser

log = logging.getLogger("estate.adapters.identity")

_E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")
_PHONE_MAX = 32
_NAME_MAX = 120
_PU_FIELDS = {"_id": 0, "id": 1, "org_id": 1, "name": 1, "phone": 1, "customer_id": 1, "is_active": 1}
# P1: label legacy -> label estate. Label lain gagal-tertutup (InvalidCode).
_METHODS: Mapping[str, Literal["otp", "staff_code"]] = {"otp": "otp", "master": "otp", "staff": "staff_code"}


def instance_org_id() -> str:
    """Org instance (R3): login warga memakai org yang sama dengan portal legacy."""
    from db import ORG_ID

    return ORG_ID


def demo_mode() -> bool:
    """`DEMO_MODE=true` (flag env saja, bukan jalan pintas non-produksi)."""
    import runtime_config as rc

    return rc.demo_mode()


@dataclass(frozen=True)
class LoginRef:
    portal_user_id: str
    org_id: str
    name: str | None
    phone_e164: str | None


@dataclass(frozen=True)
class OtpIssue:
    """`dev_code` hanya bila WA simulasi dan jalan pintas demo; `deliver` dijalankan pemanggil setelah
    respons (penerbitan + kirim), sehingga waktu respons tidak membedakan nomor terdaftar."""

    dev_code: str | None = field(repr=False)
    deliver: Callable[[], Awaitable[None]] | None = field(repr=False)


@dataclass(frozen=True)
class VerifyResult:
    method: Literal["otp", "staff_code"]
    challenge_id: str | None
    reason: str | None


@dataclass(frozen=True)
class StaffCode:
    id: str
    code: str = field(repr=False)
    expires_at: datetime


def normalize_phone(raw: Any) -> str | None:
    """Nomor E.164 (format legacy `normalize_phone_e164`), atau None bila tidak membentuk E.164 utuh
    (mis. "abc" -> "+62" ditolak)."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > _PHONE_MAX:
        return None
    from core_utils import normalize_phone_e164

    norm = normalize_phone_e164(raw)
    return norm if norm and _E164.fullmatch(norm) else None


def _ref(pu: Mapping[str, Any]) -> LoginRef:
    return LoginRef(
        portal_user_id=pu["id"],
        org_id=pu["org_id"],
        name=pu.get("name") or None,
        phone_e164=normalize_phone(pu.get("phone")),
    )


def _po() -> Any:
    import portal_otp

    return portal_otp


async def _active_pu(org_id: str, portal_user_id: str) -> dict | None:
    """Baris `portal_users` aktif (tanpa `is_active` = aktif, sama dengan `get_portal_user` legacy)."""
    if not isinstance(portal_user_id, str) or not portal_user_id:
        return None
    from db import db

    return await db.portal_users.find_one(
        {"id": portal_user_id, "org_id": org_id, "is_active": {"$ne": False}}, _PU_FIELDS
    )


def _legacy_error(exc: HTTPException) -> errors.PDError:
    if exc.status_code == 429:
        retry = (exc.headers or {}).get("Retry-After")
        numeric = bool(retry) and retry.isdigit()
        err = errors.RateLimited(retry_after=int(retry)) if numeric else errors.RateLimited()
        if retry:
            err.headers = {"Retry-After": str(retry)}
        return err
    if exc.status_code == 400:
        return errors.InvalidCode()
    return errors.PDError(context={"legacy_status": exc.status_code})


# --- login ---------------------------------------------------------------------------------------


async def find_login(org_id: str, phone: str) -> LoginRef | None:
    """Login aktif per nomor (tanpa provisi dari customers/leads)."""
    norm = normalize_phone(phone)
    if norm is None:
        return None
    pu = await _po().find_login(org_id, norm)
    return _ref(pu) if pu else None


async def get_login(org_id: str, portal_user_id: str) -> LoginRef | None:
    pu = await _active_pu(org_id, portal_user_id)
    return _ref(pu) if pu else None


async def ensure_login_for_invite(org_id: str, phone: str, name: str) -> LoginRef:
    """Login penerima undangan (R6, tulis lewat fungsi legacy; idempoten). Nomor tidak sah atau baris
    `portal_users` nonaktif -> `InvalidRequest` (alasan di `context`; T10-a).

    T10-e: provisi legacy `find_portal_user` dulu (baris yang ada, atau baris baru tertaut `customer_id`
    pembeli / `lead_id` pemegang reservasi), agar portal pembeli legacy tetap menampilkan datanya. Baris tanpa
    customer/lead (`source="estate_invite"`) hanya bila nomor itu bukan pembeli. Baris nonaktif membuat
    `find_portal_user` mengembalikan None; `ensure_portal_user_for_invite` lalu mengembalikan baris itu dan
    ditolak di bawah."""
    norm = normalize_phone(phone)
    if norm is None:
        raise errors.InvalidRequest("Nomor HP tidak valid.", context={"reason": "phone_invalid"})
    clean = (name or "").strip()[:_NAME_MAX] or "Warga"
    po = _po()
    try:
        pu = await po.find_portal_user(norm, org_id)
    except DuplicateKeyError:  # provisi bersamaan (uq_portal_phone): baris pemenang dibaca di bawah
        pu = None
    try:
        pu = pu or await po.ensure_portal_user_for_invite(org_id, norm, clean)
    except ValueError:
        raise errors.InvalidRequest("Nomor HP tidak valid.", context={"reason": "phone_invalid"}) from None
    if not pu:
        raise errors.InvalidRequest(context={"reason": "portal_user_missing"})
    if pu.get("is_active", True) is False:
        raise errors.InvalidRequest(
            "Nomor HP ini tidak dapat dipakai untuk login. Hubungi pengelola.",
            context={"reason": "portal_user_inactive", "portal_user_id": pu["id"]},
        )
    return _ref(pu)


# --- batas laju (limiter P0) ---------------------------------------------------------------------


def check_otp_request_limits(ip: str, phone: str) -> None:
    """Limiter P0 permintaan OTP: per IP, jeda per nomor, dan kuota per jam per nomor. 429 -> RateLimited.
    Kunci nomor sama dengan portal legacy (`phone:<e164>`), jadi kuota WA per nomor dibagi bersama."""
    try:
        _po().check_request_limits(ip or "unknown", f"phone:{normalize_phone(phone) or phone}")
    except HTTPException as exc:
        raise _legacy_error(exc) from None


def check_otp_verify_limits(ip: str) -> None:
    try:
        _po().check_verify_limits(ip or "unknown")
    except HTTPException as exc:
        raise _legacy_error(exc) from None


# --- OTP dan kode staf ---------------------------------------------------------------------------


def _legacy_pu(login: LoginRef) -> dict:
    return {"id": login.portal_user_id, "org_id": login.org_id, "phone": login.phone_e164}


async def otp_issue(org_id: str, login: LoginRef | None, purpose: str) -> OtpIssue:
    """Logika `portal_router.request_otp`: konfigurasi WA dibaca untuk SETIAP permintaan (terdaftar atau
    tidak); kode hanya terbit bila login ada dan (jalan pintas demo atau OTP bisa sampai); `dev_code` hanya
    bila WA simulasi dan demo. Di luar mode dev itu, penerbitan dan pengiriman ada di `deliver`."""
    import runtime_config as rc

    po = _po()
    demo = rc.demo_shortcuts_allowed()
    cfg = await po.wa_config(org_id)
    simulated = await po.wa_simulated(org_id, cfg)
    deliverable = await po.otp_deliverable(org_id, cfg)
    if login is None or not login.phone_e164 or not (demo or deliverable):
        return OtpIssue(None, None)
    pu = _legacy_pu(login)
    if simulated and demo:
        code = await po.issue_challenge(pu, purpose)
        if code:
            await po.send_otp_safe(pu, code)
        return OtpIssue(code or None, None)

    async def deliver() -> None:
        try:
            code = await po.issue_challenge(pu, purpose)
            if code:
                await po.send_otp_safe(pu, code)
        except Exception:  # noqa: BLE001 - tugas latar: galat dicatat, tidak sampai ke klien
            pu_id = login.portal_user_id
            log.exception("estate: penerbitan OTP %s gagal untuk portal_user %s", purpose, pu_id)

    return OtpIssue(None, deliver)


async def otp_verify(org_id: str, portal_user_id: str, code: str, purpose: str) -> VerifyResult:
    """OTP atau kode staf ber-`purpose`. Gagal apa pun -> InvalidCode (satu jawaban generik)."""
    pu = await _active_pu(org_id, portal_user_id)
    if pu is None or not isinstance(code, str):
        raise errors.InvalidCode()
    try:
        res = await _po().verify_challenge(pu, code.strip(), purpose)
    except HTTPException as exc:
        raise _legacy_error(exc) from None
    except ValueError:
        raise errors.InvalidRequest(context={"reason": "purpose_unknown"}) from None
    method = _METHODS.get(res.method)
    if method is None:
        raise errors.InvalidCode()
    return VerifyResult(method=method, challenge_id=res.record_id, reason=res.reason)


async def issue_staff_code(
    org_id: str, portal_user_id: str, staff: StaffUser, purpose: str, reason: str | None
) -> StaffCode:
    """Kode masuk 8 digit dari staf org yang sama. Kode `step_up` wajib alasan >= 10 huruf.
    Kode hanya dikembalikan ke pemanggil; audit legacy mencatat tanpa kode."""
    if staff.org_id != org_id:
        raise errors.NotFound("Login tidak ditemukan.")
    pu = await _active_pu(org_id, portal_user_id)
    if pu is None:
        raise errors.NotFound("Login tidak ditemukan.")
    try:
        rec = await _po().issue_staff_code(pu, dict(staff.raw), purpose, reason)
    except ValueError as exc:
        raise errors.InvalidRequest(str(exc)) from None
    return StaffCode(id=rec["id"], code=rec["code"], expires_at=datetime.fromisoformat(rec["expires_at"]))
