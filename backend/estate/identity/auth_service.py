"""Sesi warga: perangkat (`app_devices`), refresh berputar dengan deteksi pakai ulang (R9), step-up.

Penulis tunggal `app_devices`; status hanya lewat `platform_data.transitions` (G4). Semua tulis di
`tx.run_in_transaction`. Token akses tidak pernah disimpan; refresh disimpan sebagai sha256 hex.
Juga handler `member.invited` yang memastikan login penerima undangan (P2), dan penerbitan kode masuk staf
untuk anggota (T12-a; kode hanya dikembalikan ke pemanggil, tidak pernah disimpan polos).
Kartu desain: `design_card.md` (koleksi `app_devices`).
"""

from __future__ import annotations

import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from platform_data import bizdate, crypto, errors, flags, outbox, repo, transitions, tx
from platform_data.schema import ActorRef
from pydantic import BaseModel, ConfigDict, Field

from estate.adapters import identity
from estate.adapters.identity import LoginRef, StaffCode
from estate.adapters.staff_auth import StaffUser
from estate.identity import queries, tokens
from estate.identity.household_models import DEVICES, MEMBERS, PERSONS, AppDevice

log = logging.getLogger("estate.identity.auth_service")

IDLE_DAYS = 30
STEP_UP_SECONDS = 300
STAFF_CODE_TTL_MINUTES = 10  # = kode staf P0 (`portal_otp.STAFF_CODE_TTL_MIN`)
STEP_UP_REASON_MIN = 10  # = `portal_otp.STEP_UP_REASON_MIN` (DD-31)
IDLE = timedelta(days=IDLE_DAYS)
SYSTEM = ActorRef(type="system", id="identity")
RevokedBy = Literal["self", "owner", "manager", "refresh_reuse", "logout"]
_OPEN_MEMBER = ("invited", "active")


class DeviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    platform: Literal["web", "android", "ios"]
    name: str = Field(min_length=1, max_length=60)


@dataclass(frozen=True)
class SessionOut:
    access_token: str = field(repr=False)
    expires_in: int
    refresh_token: str = field(repr=False)
    device_doc_id: str
    login: LoginRef


def _ctx(org_id: str, portal_user_id: str | None = None) -> repo.Ctx:
    actor = ActorRef(type="resident", id=portal_user_id) if portal_user_id else SYSTEM
    return repo.Ctx(org_id=org_id, actor=actor)


def resident_ctx(org_id: str, portal_user_id: str) -> repo.Ctx:
    """Konteks tulis atas nama warga (aktor `resident:<portal_user_id>`)."""
    return _ctx(org_id, portal_user_id)


def _devices(org_id: str, portal_user_id: str | None = None) -> repo.TenantRepo:
    return repo.scoped(DEVICES, _ctx(org_id, portal_user_id))


def _session(org_id: str, login: LoginRef, did: str, refresh_token: str) -> SessionOut:
    access = tokens.mint_access(
        org_id=org_id, portal_user_id=login.portal_user_id, device_doc_id=did, now=bizdate.now_utc()
    )
    return SessionOut(access, tokens.ACCESS_TTL_SECONDS, refresh_token, did, login)


async def _revoke(devices: repo.TenantRepo, cur: dict, by: RevokedBy, session: Any) -> None:
    await transitions.transition(
        devices,
        cur["id"],
        field="status",
        from_states=["active"],
        to_state="revoked",
        expected_version=cur["version"],
        reason=by,
        set_fields={"revoked_at": bizdate.now_utc(), "revoked_by": by},
        session=session,
    )


async def _revoke_for_reuse(org_id: str, did: str, session: Any) -> None:
    """R9: refresh dipakai ulang (hash beda atau kalah CAS) -> perangkat dicabut."""
    devices = _devices(org_id)
    cur = await devices.get(did, session=session)
    if cur is not None and cur["status"] == "active":
        await _revoke(devices, cur, "refresh_reuse", session)
        log.warning("estate: refresh dipakai ulang; perangkat %s dicabut", did)


# --- login, refresh, logout ----------------------------------------------------------------------


async def login(org_id: str, login: LoginRef, device: DeviceIn) -> SessionOut:
    """Perangkat aktif `(portal_user_id, device_id)` diputar dengan `refresh_family` baru (step-up lama
    dihapus); bila tidak ada, insert. Token refresh membawa id dokumen perangkat, jadi dokumen baru
    disisipkan dengan hash acak tak terpakai lalu di-patch dalam transaksi yang sama. Kalah balapan sisip
    (`Duplicate`) diulang sekali, bukan 409."""
    tokens.ensure_configured()
    devices = _devices(org_id, login.portal_user_id)

    async def fn(s: Any) -> tuple[str, str]:
        now = bizdate.now_utc()
        flt = {"portal_user_id": login.portal_user_id, "device_id": device.device_id, "status": "active"}
        found = await devices.find(flt, limit=1, session=s)
        if found:
            cur = found[0]
        else:
            model = AppDevice(
                portal_user_id=login.portal_user_id,
                device_id=device.device_id,
                platform=device.platform,
                name=device.name,
                refresh_hash=secrets.token_hex(32),
                refresh_family=uuid.uuid4().hex,
                refresh_rotated_at=now,
                last_seen_at=now,
                idle_expires_at=now + IDLE,
                status="active",
            )
            cur = await devices.insert(model, session=s)
        token, digest = tokens.new_refresh(cur["id"])
        fields = {
            "refresh_hash": digest,
            "refresh_family": uuid.uuid4().hex,
            "refresh_rotated_at": now,
            "last_seen_at": now,
            "idle_expires_at": now + IDLE,
            "name": device.name,
            "step_up_at": None,
            "step_up_method": None,
            "step_up_ref": None,
        }
        await devices.patch(cur["id"], fields, expected_version=cur["version"], session=s)
        return cur["id"], token

    try:
        did, token = await tx.run_in_transaction(fn)
    except errors.Duplicate:
        # Login pertama bersamaan di perangkat yang sama: pemenang sudah commit perangkatnya sesudah snapshot
        # transaksi ini dibaca, jadi sisipnya menabrak `uq_devices_user_device`. Ulang sekali: bacaan baru
        # menemukan perangkat pemenang dan memutarnya (sama seperti login ulang biasa).
        did, token = await tx.run_in_transaction(fn)
    return _session(org_id, login, did, token)


async def refresh(org_id: str, token: str | None) -> SessionOut:
    """R9: rotasi lewat CAS `version`. Hash tidak cocok atau kalah CAS = pakai ulang -> perangkat dicabut
    (pencabutan ikut commit; galat 401 dilempar sesudahnya). Perangkat dicabut, menganggur > 30 hari,
    atau login nonaktif -> 401 tanpa tulis."""
    tokens.ensure_configured()
    parts = tokens.split_refresh(token)
    if parts is None or token is None:
        raise errors.Unauthenticated()
    did = parts[0]
    digest = tokens.refresh_hash(token)
    pre = await _devices(org_id).get(did)
    if pre is None or pre["status"] != "active":
        raise errors.Unauthenticated()
    who = await identity.get_login(org_id, pre["portal_user_id"])
    if who is None:
        raise errors.Unauthenticated()
    devices = _devices(org_id, who.portal_user_id)

    async def fn(s: Any) -> str | None:
        now = bizdate.now_utc()
        cur = await devices.get(did, session=s)
        if cur is None or cur["status"] != "active" or cur["portal_user_id"] != who.portal_user_id:
            return None
        if not hmac.compare_digest(cur["refresh_hash"], digest):
            await _revoke_for_reuse(org_id, did, s)
            return None
        if cur["idle_expires_at"] <= now:
            return None
        new_token, new_digest = tokens.new_refresh(did)
        fields = {
            "refresh_hash": new_digest,
            "refresh_rotated_at": now,
            "last_seen_at": now,
            "idle_expires_at": now + IDLE,
        }
        try:
            await devices.patch(did, fields, expected_version=cur["version"], session=s)
        except errors.StateConflict:
            await _revoke_for_reuse(org_id, did, s)
            return None
        return new_token

    new = await tx.run_in_transaction(fn)
    if new is None:
        raise errors.Unauthenticated()
    return _session(org_id, who, did, new)


async def logout(org_id: str, token: str | None) -> None:
    """Cabut perangkat pemilik cookie (`logout`; cookie basi = pakai ulang). Tidak pernah galat."""
    try:
        parts = tokens.split_refresh(token)
        if parts is None or token is None:
            return
        did, digest = parts[0], tokens.refresh_hash(token)

        async def fn(s: Any) -> None:
            cur = await _devices(org_id).get(did, session=s)
            if cur is None or cur["status"] != "active":
                return
            if hmac.compare_digest(cur["refresh_hash"], digest):
                await _revoke(_devices(org_id, cur["portal_user_id"]), cur, "logout", s)
            else:
                await _revoke_for_reuse(org_id, did, s)

        await tx.run_in_transaction(fn)
    except Exception as exc:  # noqa: BLE001 - logout tidak pernah gagal di sisi klien
        log.warning("estate: logout tidak mencabut perangkat (%s)", type(exc).__name__)


# --- perangkat -----------------------------------------------------------------------------------


async def session_device(org_id: str, device_doc_id: str) -> dict | None:
    """Dokumen perangkat untuk otorisasi per permintaan (dibaca dari DB, DD-07)."""
    if not isinstance(device_doc_id, str) or not device_doc_id:
        return None
    return await _devices(org_id).get(device_doc_id)


async def list_devices(org_id: str, portal_user_id: str) -> list[dict]:
    """Perangkat aktif (belum menganggur 30 hari) milik login ini, terbaru dulu."""
    now = bizdate.now_utc()
    flt = {"portal_user_id": portal_user_id, "status": "active", "idle_expires_at": {"$gt": now}}
    return await _devices(org_id).find(flt, sort=[("last_seen_at", -1), ("id", 1)])


async def revoke_device(
    ctx: repo.Ctx, device_doc_id: str, by: RevokedBy, *, owner: str | None = None
) -> None:
    """Cabut perangkat di org `ctx`. `owner` = hanya perangkat login itu (lainnya 404, bukan 403).
    Perangkat yang sudah dicabut: tanpa efek."""
    devices = repo.scoped(DEVICES, repo.Ctx(org_id=ctx.org_id, actor=ctx.actor))

    async def fn(s: Any) -> None:
        cur = await devices.get(device_doc_id, session=s)
        if cur is None or (owner is not None and cur["portal_user_id"] != owner):
            raise errors.NotFound("Perangkat tidak ditemukan.")
        if cur["status"] == "active":
            await _revoke(devices, cur, by, s)

    await tx.run_in_transaction(fn)


# --- step-up -------------------------------------------------------------------------------------


async def verify_step_up(org_id: str, *, portal_user_id: str, device_doc_id: str, code: str) -> datetime:
    """OTP `step_up` atau kode staf `step_up` -> `step_up_at/method/ref` di perangkat ini (berlaku
    `STEP_UP_SECONDS`). Kode staf -> event `step_up.staff_code_used` (notifikasi pemilik, DD-31)."""
    res = await identity.otp_verify(org_id, portal_user_id, code, "step_up")
    devices = _devices(org_id, portal_user_id)

    async def fn(s: Any) -> datetime | None:
        now = bizdate.now_utc()
        cur = await devices.get(device_doc_id, session=s)
        if cur is None or cur["status"] != "active" or cur["portal_user_id"] != portal_user_id:
            return None
        fields = {"step_up_at": now, "step_up_method": res.method, "step_up_ref": res.challenge_id}
        await devices.patch(device_doc_id, fields, expected_version=cur["version"], session=s)
        if res.method == "staff_code" and res.challenge_id:
            await outbox.publish(
                s,
                org_id=org_id,
                topic="step_up.staff_code_used",
                aggregate={"type": "portal_user", "id": portal_user_id},
                payload={"portal_user_id": portal_user_id, "reason": res.reason},
                dedup_key=f"step_up:{res.challenge_id}",
            )
        return now

    at = await tx.run_in_transaction(fn)
    if at is None:
        raise errors.Unauthenticated()
    return at


# --- kode masuk dari pengelola (T12-a, R16) ------------------------------------------------------


async def staff_login_code(
    ctx: repo.Ctx, staff: StaffUser, *, hid: str, mid: str, purpose: str, reason: str | None
) -> tuple[StaffCode, str]:
    """Kode masuk 8 digit untuk anggota `mid` rumah tangga `hid` di kawasan `ctx.estate_id`:
    `(kode, nomor login bermasker)`. Kode `step_up` wajib alasan >= `STEP_UP_REASON_MIN`.

    Anggota di luar `hid` (atau tidak ada) -> 404. Anggota bukan `invited`/`active`, rumah tangga bukan
    `pending_activation`/`active`, anak (I-04: tanpa akun selama belum ada persetujuan wali), atau tanpa
    nomor -> 422 dengan alasan singkat di `extra`. Login penerima dibuat lewat fungsi legacy (R6) bila
    orangnya belum tertaut. Kedua tulis legacy itu terjadi di sini, sebelum transaksi pencatatan pemanggil."""
    reason = (reason or "").strip() or None
    if purpose == "step_up" and len(reason or "") < STEP_UP_REASON_MIN:
        raise errors.InvalidRequest(
            f"Alasan wajib minimal {STEP_UP_REASON_MIN} karakter untuk kode verifikasi.",
            reason="reason_required",
        )
    if ctx.estate_id is None:
        raise errors.ScopeError("estate_id wajib untuk kode masuk anggota")
    found = await queries.member_with_context(ctx.org_id, ctx.estate_id, mid)
    if found is None or found[0]["household_id"] != hid:
        raise errors.NotFound("Anggota tidak ditemukan.")
    member, household, _estate, person = found
    if member["status"] not in _OPEN_MEMBER:
        raise errors.InvalidRequest("Anggota ini sudah tidak aktif.", reason="member_not_open")
    if household["status"] not in queries.ACCEPTING:
        raise errors.InvalidRequest("Rumah tangga ini sedang tidak aktif.", reason="household_not_open")
    if person.get("is_minor"):
        raise errors.InvalidRequest(
            "Anak di bawah umur tidak punya akun tanpa persetujuan wali.", reason="minor"
        )
    phone = person.get("phone_e164")
    if not phone:
        raise errors.InvalidRequest("Anggota ini belum punya nomor HP.", reason="no_phone")
    if person.get("portal_user_id"):
        login = await identity.get_login(ctx.org_id, person["portal_user_id"])
        if login is None:
            raise errors.InvalidRequest("Login anggota ini nonaktif.", reason="login_inactive")
    else:
        login = await identity.ensure_login_for_invite(ctx.org_id, phone, person["full_name"])
    code = await identity.issue_staff_code(ctx.org_id, login.portal_user_id, staff, purpose, reason)
    return code, crypto.mask_phone(login.phone_e164 or phone)


# --- konfigurasi aplikasi ------------------------------------------------------------------------


async def app_state(org_id: str) -> tuple[bool, dict | None]:
    """(`estate_enabled`, kawasan R19). Kawasan hanya diisi saat estate menyala."""
    enabled = await flags.is_enabled(org_id)
    return enabled, (await queries.app_config_estate(org_id) if enabled else None)


# --- handler outbox (P2) -------------------------------------------------------------------------


@outbox.handler("member.invited", "identity.ensure_invitee_login")
async def ensure_invitee_login(event: dict, session: Any) -> None:
    """Penerima undangan mendapat login (`portal_users`, lewat fungsi legacy R6) dan
    `persons.portal_user_id` diisi bila kosong.

    Tulis legacy terjadi di luar transaksi estate dan idempoten (aman diulang). Login nonaktif atau nomor
    tidak sah (T10-a) -> dicatat dan dilewati, agar event tidak diulang terus."""
    org = event["org_id"]
    payload = event.get("payload") or {}
    mid, eid = payload.get("member_id"), payload.get("estate_id")
    if not mid or not eid:
        return
    ctx = repo.Ctx(org_id=org, actor=SYSTEM)
    members = repo.scoped(MEMBERS, repo.Ctx(org_id=org, actor=SYSTEM, estate_id=eid))
    member = await members.get(mid, session=session)
    if member is None or member["status"] not in _OPEN_MEMBER:
        return
    persons = repo.scoped(PERSONS, ctx)
    person = await persons.get(member["person_id"], session=session)
    if person is None or person.get("portal_user_id") or not person.get("phone_e164"):
        return
    if person.get("is_minor"):  # I-04/T11-g: anak tanpa login selama belum ada persetujuan wali
        return
    try:
        who = await identity.ensure_login_for_invite(org, person["phone_e164"], person["full_name"])
    except errors.InvalidRequest as exc:
        log.warning(
            "estate: login penerima undangan anggota %s tidak dibuat (%s)", mid, exc.context.get("reason")
        )
        return
    await persons.patch(
        person["id"],
        {"portal_user_id": who.portal_user_id},
        expected_version=person["version"],
        session=session,
    )
