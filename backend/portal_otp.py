"""OTP portal pembeli: identitas per org, kode di-hash (HMAC), percobaan dihitung atomik,
laju dibatasi. Respons gagal selalu satu kalimat generik (`GENERIC_FAIL`)."""
import hashlib
import hmac
import logging
import os
import re
import secrets
from typing import NamedTuple

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

import rate_limit
import runtime_config as rc
from core_utils import due_in, new_id, normalize_phone_e164, now_iso
from db import ORG_ID, db
from notifications import send_whatsapp

logger = logging.getLogger("portal_otp")

OTP_DIGITS = 6
STAFF_CODE_DIGITS = 8
STAFF_CODE_TTL_MIN = 10
GENERIC_FAIL = "Kode salah atau sudah tidak berlaku."
PURPOSES = ("login", "step_up")
STEP_UP_REASON_MIN = 10
STEP_UP_REASON_MSG = "Alasan wajib minimal 10 huruf untuk kode verifikasi."


class ChallengeResult(NamedTuple):
    method: str  # "otp" | "staff" | "master"
    record_id: str | None
    reason: str | None


def _check_purpose(purpose: str) -> None:
    if purpose not in PURPOSES:
        raise ValueError(f"purpose tidak dikenal: {purpose!r}")


def _purpose_filter(purpose: str):
    """Dokumen lama tanpa `purpose` = login."""
    return {"$in": [None, "login"]} if purpose == "login" else purpose


def new_code(digits: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(digits))


def otp_ttl_minutes() -> int:
    return rc.env_int("PORTAL_OTP_TTL_MIN", 5)


def max_attempts() -> int:
    return rc.env_int("PORTAL_OTP_MAX_ATTEMPTS", 5)


def _pepper() -> bytes:
    p = os.environ.get("PORTAL_OTP_PEPPER", "")
    if p:
        return p.encode()
    return hashlib.sha256(b"portal-otp:" + (os.environ.get("JWT_SECRET") or "").encode()).digest()


def code_hash(portal_user_id: str, code: str) -> str:
    return hmac.new(_pepper(), f"{portal_user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def normalize_identifier(ident: str) -> tuple:
    ident = (ident or "").strip()
    if "@" in ident:
        return "email", ident.lower()
    return "phone", normalize_phone_e164(ident)


def identifier_query(kind: str, val: str) -> dict:
    if kind == "email":
        return {"email": {"$regex": f"^{re.escape(val)}$", "$options": "i"}}
    return {kind: val}


async def find_portal_user(ident: str, org: str = ORG_ID):
    """Auto-provision dari customer — atau LEAD pemegang reservasi (booking fee). Per org."""
    kind, val = normalize_identifier(ident)
    if not val:
        return None
    q = {**identifier_query(kind, val), "org_id": org}
    pu = await db.portal_users.find_one(q, {"_id": 0})
    if pu:
        return pu if pu.get("is_active", True) else None
    cust = await db.customers.find_one(q, {"_id": 0})
    lead = None
    if not cust:
        lead = await db.leads.find_one(q, {"_id": 0})
        if not lead or not await db.deals.find_one(
                {"lead_id": lead["id"], "org_id": org, "status": {"$in": ["reserved", "booked"]}}, {"_id": 1}):
            return None
    src = cust or lead
    email = src.get("email")
    pu = {"id": new_id(), "org_id": org, "is_active": True,
          "customer_id": cust["id"] if cust else None, "lead_id": None if cust else lead["id"],
          "name": src.get("name"), "phone": src.get("phone"),
          "email": email.lower() if email else email,
          "created_at": now_iso(), "last_login_at": None}
    await db.portal_users.insert_one(dict(pu))
    pu.pop("_id", None)
    return pu


async def find_login(org_id: str, phone: str):
    """Login aktif per org lewat nomor HP. Tanpa provisi dari customers/leads (beda dari `find_portal_user`)."""
    val = normalize_phone_e164(phone)
    if not val:
        return None
    return await db.portal_users.find_one({"org_id": org_id, "phone": val, "is_active": True}, {"_id": 0})


async def ensure_portal_user_for_invite(org_id: str, phone: str, name: str) -> dict:
    """Login untuk penerima undangan estate. Memakai portal_user yang sudah ada (mis. pembeli) bila nomornya
    sama; bila tidak, membuat baris tanpa customer/lead (`source="estate_invite"`)."""
    val = normalize_phone_e164(phone)
    if not val:
        raise ValueError("Nomor HP tidak valid.")
    q = {"org_id": org_id, "phone": val}
    pu = await db.portal_users.find_one(q, {"_id": 0})
    if pu:
        return pu
    doc = {"id": new_id(), "org_id": org_id, "is_active": True, "customer_id": None, "lead_id": None,
           "source": "estate_invite", "name": name, "phone": val, "email": None,
           "created_at": now_iso(), "last_login_at": None}
    try:
        await db.portal_users.insert_one(dict(doc))
    except DuplicateKeyError:
        return await db.portal_users.find_one(q, {"_id": 0})
    return doc


async def issue_challenge(pu: dict, purpose: str):
    """OTP 6 digit untuk `purpose`. Satu dokumen per portal_user: permintaan baru (purpose apa pun)
    menggantikan yang lama. None bila terkunci."""
    _check_purpose(purpose)
    now = now_iso()
    locked = await db.portal_otps.find_one(
        {"portal_user_id": pu["id"], "attempts": {"$gte": max_attempts()}, "expires_at": {"$gt": now}},
        {"_id": 1})
    if locked:
        return None
    code = new_code(OTP_DIGITS)
    await db.portal_otps.update_one(
        {"portal_user_id": pu["id"]},
        {"$set": {"portal_user_id": pu["id"], "org_id": pu["org_id"], "code_hash": code_hash(pu["id"], code),
                  "purpose": purpose, "attempts": 0, "expires_at": due_in(minutes=otp_ttl_minutes()),
                  "created_at": now},
         "$unset": {"code": ""}},
        upsert=True)
    return code


async def issue_otp(pu: dict):
    return await issue_challenge(pu, "login")


class ContactTakenError(Exception):
    """Kontak customer sudah dipakai akun portal milik customer lain."""


async def ensure_portal_user_for_customer(customer: dict) -> dict:
    """Portal user milik customer (per org). Dicari lewat customer_id, lalu lewat phone/email
    yang sama di org itu (customer_id diisi bila kosong); bila tetap tidak ada, dibuat."""
    org, cid = customer["org_id"], customer["id"]
    phone = normalize_phone_e164(customer["phone"]) if customer.get("phone") else None
    email = customer["email"].strip().lower() if customer.get("email") else None
    if not phone and not email:
        raise ValueError("Customer tidak punya nomor HP maupun email.")
    pu = await db.portal_users.find_one({"org_id": org, "customer_id": cid}, {"_id": 0})
    if pu:
        return pu
    alt = []
    if phone:
        alt.append({"phone": phone})
    if email:
        alt.append(identifier_query("email", email))
    pu = await db.portal_users.find_one({"org_id": org, "$or": alt}, {"_id": 0})
    if pu:
        if pu.get("customer_id") and pu["customer_id"] != cid:
            raise ContactTakenError()
        if not pu.get("customer_id"):
            await db.portal_users.update_one({"id": pu["id"], "customer_id": {"$in": [None, ""]}},
                                             {"$set": {"customer_id": cid}})
            pu["customer_id"] = cid
        return pu
    pu = {"id": new_id(), "org_id": org, "is_active": True, "customer_id": cid, "lead_id": None,
          "name": customer.get("name"), "phone": phone, "email": email,
          "created_at": now_iso(), "last_login_at": None}
    await db.portal_users.insert_one(dict(pu))
    pu.pop("_id", None)
    return pu


async def issue_staff_code(pu: dict, actor: dict, purpose: str = "login", reason: str | None = None) -> dict:
    """Kode masuk 8 digit sekali-pakai dari staf. Kode lama yang belum dipakai digantikan.
    Kode `step_up` wajib beralasan. Kode hanya dikembalikan ke pemanggil; tidak pernah masuk audit atau log."""
    from rbac import audit_log  # impor lambat: rbac memuat banyak modul
    _check_purpose(purpose)
    reason = (reason or "").strip() or None
    if purpose == "step_up" and (reason is None or len(reason) < STEP_UP_REASON_MIN):
        raise ValueError(STEP_UP_REASON_MSG)
    now = now_iso()
    await db.portal_login_codes.update_many(
        {"portal_user_id": pu["id"], "used_at": None, "expires_at": {"$gt": now}},
        {"$set": {"expires_at": now, "superseded_at": now}})
    code = new_code(STAFF_CODE_DIGITS)
    rec = {"id": new_id(), "org_id": pu["org_id"], "portal_user_id": pu["id"],
           "customer_id": pu.get("customer_id"), "code_hash": code_hash(pu["id"], code),
           "purpose": purpose, "reason": reason,
           "attempts": 0, "expires_at": due_in(minutes=STAFF_CODE_TTL_MIN), "used_at": None,
           "created_by": actor.get("email"), "created_at": now}
    await db.portal_login_codes.insert_one(dict(rec))
    await audit_log(actor, "create", "portal_login_code", rec["id"],
                    {"customer_id": rec["customer_id"], "portal_user_id": pu["id"],
                     "expires_at": rec["expires_at"], "purpose": purpose})
    return {"id": rec["id"], "code": code, "expires_at": rec["expires_at"]}


async def wa_config(org_id: str) -> dict:
    """Konfigurasi WA resmi org (`wa_gateway.get_config`). Dibaca sekali per permintaan OTP lalu
    diteruskan ke `wa_simulated` dan `otp_deliverable`."""
    import wa_gateway as gw  # impor lambat, sama seperti notifications.send_whatsapp
    return await gw.get_config(org_id)


async def wa_simulated(org_id: str, cfg: dict = None) -> bool:
    """R1: "WA berjalan dalam mode simulasi" = kanal WA resmi org tidak efektif live (mode simulasi
    atau kredensial kosong); `send_whatsapp` lalu melapor provider "simulation". Sama dengan pemilihan
    adapter di `wa_channels.official_adapter`. Hanya menentukan `dev_code`; penerbitan OTP memakai
    `otp_deliverable`."""
    cfg = cfg or await wa_config(org_id)
    return cfg["effective_mode"] != "live"


async def otp_template(org_id: str):
    """Template OTP berstatus approved milik org (kode dari `PORTAL_OTP_TEMPLATE_CODE`), atau None."""
    return await db.wa_templates.find_one(
        {"org_id": org_id, "code": rc.portal_otp_template_code(), "status": "approved"}, {"_id": 0})


async def otp_deliverable(org_id: str, cfg: dict = None) -> bool:
    """I1: OTP otomatis hanya bisa sampai bila WA resmi live, kanalnya aktif (`wa_gateway.send`
    menolak `channel_inactive`), dan template OTP approved ada (tanpanya teks bebas ditolak di luar
    sesi 24 jam, `wa_compliance.check_outbound`). Berlaku per org, tidak tergantung pembeli."""
    cfg = cfg or await wa_config(org_id)
    if await wa_simulated(org_id, cfg) or not cfg.get("is_active", True):
        return False
    return await otp_template(org_id) is not None


async def send_otp(pu: dict, code: str):
    if not pu.get("phone"):
        return None
    tpl = await otp_template(pu["org_id"])
    return await send_whatsapp(
        pu["phone"],
        f"Kode OTP Portal Estora Anda: {code} (berlaku {otp_ttl_minutes()} menit). Jangan bagikan kode ini.",
        kind="otp", org_id=pu["org_id"], template=tpl, template_params=[code] if tpl else None)


async def send_otp_safe(pu: dict, code: str) -> None:
    try:
        await send_otp(pu, code)
    except Exception:  # noqa: BLE001
        logger.exception("Pengiriman OTP portal gagal untuk portal_user %s", pu.get("id"))


def _too_many(n: int) -> HTTPException:
    return HTTPException(429, f"Terlalu sering meminta kode. Coba lagi dalam {n} detik.",
                         headers={"Retry-After": str(n)})


def check_request_limits(ip: str, ident_key: str) -> None:
    n = rate_limit.hit("otp_req_ip", ip, rc.env_int("PORTAL_OTP_IP_MAX", 20), 600)
    if not n:
        n = rate_limit.hit("otp_cooldown", ident_key, 1, rc.env_int("PORTAL_OTP_COOLDOWN_S", 60))
    if not n:
        n = rate_limit.hit("otp_hourly", ident_key, rc.env_int("PORTAL_OTP_MAX_SENDS_PER_HOUR", 5), 3600)
    if n:
        raise _too_many(n)


def check_verify_limits(ip: str) -> None:
    n = rate_limit.hit("otp_verify_ip", ip, rc.env_int("PORTAL_OTP_VERIFY_IP_MAX", 30), 600)
    if n:
        raise HTTPException(429, f"Terlalu banyak percobaan. Coba lagi dalam {n} detik.",
                            headers={"Retry-After": str(n)})


async def verify(pu: dict, code: str) -> str:
    return (await verify_challenge(pu, code, "login")).method


async def verify_challenge(pu: dict, code: str, purpose: str) -> ChallengeResult:
    _check_purpose(purpose)
    now = now_iso()
    pf = _purpose_filter(purpose)
    if purpose == "login" and rc.master_otp_matches(code):  # OTP master tidak pernah memenuhi step_up
        logger.warning("OTP master dipakai untuk portal_user %s", pu["id"])
        return ChallengeResult("master", None, None)
    if len(code) == OTP_DIGITS:
        rec = await db.portal_otps.find_one_and_update(
            {"portal_user_id": pu["id"], "purpose": pf, "attempts": {"$lt": max_attempts()},
             "expires_at": {"$gt": now}},
            {"$inc": {"attempts": 1}}, return_document=ReturnDocument.AFTER)
        if rec and hmac.compare_digest(rec.get("code_hash", ""), code_hash(pu["id"], code)):
            res = await db.portal_otps.delete_one({"_id": rec["_id"]})
            if res.deleted_count == 1:
                return ChallengeResult("otp", None, None)
    elif len(code) == STAFF_CODE_DIGITS:
        rec = await db.portal_login_codes.find_one_and_update(
            {"portal_user_id": pu["id"], "purpose": pf, "used_at": None, "attempts": {"$lt": max_attempts()},
             "expires_at": {"$gt": now}},
            {"$inc": {"attempts": 1}}, sort=[("created_at", -1)], return_document=ReturnDocument.AFTER)
        if rec and hmac.compare_digest(rec.get("code_hash", ""), code_hash(pu["id"], code)):
            res = await db.portal_login_codes.update_one({"id": rec["id"], "used_at": None},
                                                         {"$set": {"used_at": now}})
            if res.modified_count == 1:
                from rbac import audit_log
                await audit_log({"email": f"portal:{pu['id']}", "role": "portal_buyer", "org_id": pu["org_id"]},
                                "use", "portal_login_code", rec["id"], {"purpose": purpose})
                return ChallengeResult("staff", rec["id"], rec.get("reason"))
    # Satu jalur gagal: salah, terkunci, kedaluwarsa, terpakai, atau tak ada = respons SAMA
    # (tidak membocorkan kontak mana yang terdaftar).
    raise HTTPException(400, GENERIC_FAIL)
