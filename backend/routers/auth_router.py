"""Auth routes: login, register, me, logout, refresh."""
import logging
import os
import time

from fastapi import APIRouter, Request, Response, HTTPException, Depends

from db import db, ORG_ID, COOKIE_SECURE, COOKIE_SAMESITE
from core_utils import new_id, now_iso, serialize_doc
from security import (
    hash_password, verify_password, create_access_token, create_refresh_token,
    get_current_user, candidate_tokens, claims_ignoring_expiry, decode_session_tokens,
    session_error, apply_org_context, ACCESS_TTL, REFRESH_TTL, SESSION_REVOKED,
)
from rbac import effective_permissions, audit_log
import rbac as _rbac
from rbac_labels import resource_meta
from models import LoginRequest
import rate_limit
import runtime_config as rc
from typing import Optional
from pydantic import BaseModel, Field

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("sipro.auth")
WEAK_DEFAULT_PASSWORD_MSG = ("Sandi akun ini adalah sandi bawaan yang sudah tidak diizinkan. "
                             "Minta Owner atau admin platform menggantinya.")

# Umur cookie dibaca dari SATU sumber (`security.ACCESS_TTL`/`REFRESH_TTL`) supaya cookie
# tidak pernah lagi hidup lebih lama/pendek daripada token di dalamnya. Dulu angka 86400 &
# 604800 diketik langsung di sini, terpisah dari `timedelta` di `security.py` — dua tempat
# yang harus diubah bersamaan dan karena itu pasti akan berbeda suatu hari.
ACCESS_MAX_AGE = int(ACCESS_TTL.total_seconds())
REFRESH_MAX_AGE = int(REFRESH_TTL.total_seconds())


def _set_cookies(response: Response, access: str, refresh: str = None):
    response.set_cookie("access_token", access, httponly=True, secure=COOKIE_SECURE,
                        samesite=COOKIE_SAMESITE, max_age=ACCESS_MAX_AGE, path="/")
    if refresh:
        response.set_cookie("refresh_token", refresh, httponly=True, secure=COOKIE_SECURE,
                            samesite=COOKIE_SAMESITE, max_age=REFRESH_MAX_AGE, path="/")


def _public_user(u: dict) -> dict:
    u = serialize_doc(u)
    u.pop("password_hash", None)
    return u


async def session_payload(user: dict) -> dict:
    """Profil sesi LENGKAP — dipakai `/auth/login`, `/auth/register`, dan `/auth/me`.

    ## Cacat NYATA yang ditutup fungsi ini (dilaporkan pemakai: "saya masih belum punya
    ## akses, padahal superadmin")
    Dulu `/auth/login` mengembalikan `_public_user()` saja, sementara `/auth/me` menambahkan
    `permissions` (izin efektif peran). Frontend `AuthContext.login()` mengisi `user` dari
    jawaban LOGIN, jadi sepanjang sesi itu `user.permissions` = `undefined` dan
    `can(resource, action)` menjawab **false untuk apa pun** — termasuk untuk `super_admin`
    yang izinnya `{"*": ["*"]}`. Akibatnya, tepat setelah masuk:
      * `/documents` berkata \"Akun Anda belum diberi izin `documents` maupun `permits`\",
      * `/tax` menampilkan kartu AKSES DITOLAK,
      * `/bi` berkata \"Anda tidak punya akses ke Analitik & BI\",
    dan semuanya sembuh sendiri begitu halaman dimuat ulang (karena `bootstrap()` memanggil
    `/auth/me`). Layar menuduh hak akses padahal yang kurang adalah SATU FIELD di jawaban
    login. Sejak sekarang ketiga endpoint memakai SATU fungsi ini, sehingga bentuk profil
    sesi tidak bisa lagi berbeda antar pintu masuk.
    """
    u = _public_user(dict(user))
    org = await db.orgs.find_one({"id": user.get("org_id")}, {"_id": 0, "id": 1, "name": 1})
    home_id = user.get("home_org_id", user.get("org_id"))
    u["active_org"] = {"id": org.get("id"), "name": org.get("name")} if org else None
    u["home_org_id"] = home_id
    u["is_switched"] = bool(user.get("active_org_id")) and user.get("org_id") != home_id
    # Izin EFEKTIF peran ini (Fase 39b) — sumbernya tetap satu, `rbac.py`; yang dikirim ke
    # klien hanya HASILnya supaya tampilan tidak menawarkan aksi yang pasti ditolak.
    u["permissions"] = await effective_permissions(user.get("role"))
    # Peran kustom (Fase peran dinamis): peta menu memakai peran induknya, label dari koleksi `roles`.
    u["nav_role"] = _rbac.nav_role(user.get("role"))
    u["role_label"] = _rbac.role_label(user.get("role"))
    u["role_scope"] = _rbac.role_scope(user.get("role"))
    # Akses BAGIAN RAB (granular) — dipakai frontend untuk menyembunyikan tab RAB yang
    # tidak boleh dilihat peran ini. Peran tanpa entri = semua bagian (backward compatible).
    import rab_sections as _rs
    u["rab_sections"] = await _rs.allowed_for(user.get("role"))
    # Label manusiawi resource — supaya layar Profil bisa menulis "Bagan Akun", bukan `coa`,
    # tanpa harus membaca /admin/permissions (yang memang khusus admin).
    u["resource_labels"] = {k: v["label"] for k, v in resource_meta(u["permissions"].keys()).items() if k != "*"}
    # Preferensi tampilan dari Pusat Konfigurasi (`ui.table_page_size`) — dipakai useListQuery.
    import settings_store as cfg
    u["ui"] = {"table_page_size": int(await cfg.get("ui.table_page_size",
                                                    org_id=user.get("org_id", ORG_ID)) or 25)}
    # Indikator data uji: akun/transaksi demo hanya ada bila jalan pintas demo diizinkan dan
    # SEED_DEMO_USERS=true. Dikirim ke klien agar layar bisa menandai "DATA DEMO" secara global.
    import runtime_config as _rc
    u["demo_data"] = _rc.seed_demo_users_enabled()
    return u


@router.post("/login")
async def login(payload: LoginRequest, response: Response, request: Request):
    email = payload.email.lower()
    lkey = f"{request.client.host if request.client else 'unknown'}|{email}"
    lmax, lwin = rc.env_int("LOGIN_MAX_FAILURES", 10), rc.env_int("LOGIN_FAIL_WINDOW_S", 900)
    # Jatah dipesan atomik SEBELUM lookup/await: permintaan serentak tak bisa lolos bersamaan.
    wait = rate_limit.hit("login_fail", lkey, lmax, lwin)
    if wait:
        raise HTTPException(status_code=429, detail=f"Terlalu banyak percobaan masuk. Coba lagi dalam {wait} detik.",
                            headers={"Retry-After": str(wait)})
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Email atau kata sandi salah")
    # I4: sandi bawaan lama yang publik ditolak di produksi tanpa DEMO_MODE. Dicek SETELAH sandi
    # terbukti benar, SEBELUM `clear`: percobaan ini tetap terhitung di pembatas login (tidak
    # me-reset hitungan gagal), sama seperti login yang tidak berhasil. Sandi tidak pernah dicatat.
    if not rc.demo_shortcuts_allowed() and rc.is_blocklisted(payload.password):
        logger.warning("Login ditolak: akun %s masih memakai sandi bawaan (ganti lewat CLI set-password)",
                       user.get("email"))
        raise HTTPException(status_code=403, detail=WEAK_DEFAULT_PASSWORD_MSG)
    rate_limit.clear("login_fail", lkey)
    if not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Akun nonaktif, hubungi admin")
    if user.get("role") == "ai_agent":  # akun layanan Estora AI: tidak boleh login lewat form
        raise HTTPException(status_code=403, detail="Akun layanan tidak dapat login")
    # EPIC M4 — block login for users of a suspended tenant (super_admin exempt).
    if user.get("role") != "super_admin":
        org = await db.orgs.find_one({"id": user.get("org_id")}, {"_id": 0, "status": 1})
        if org and org.get("status") == "suspended":
            raise HTTPException(status_code=403, detail="Organisasi dinonaktifkan, hubungi super admin")
    access = create_access_token(user["id"], user["email"], user["role"])
    refresh = create_refresh_token(user["id"])
    _set_cookies(response, access, refresh)
    return {"data": await session_payload(user), "access_token": access,
            "token_type": "bearer"}


# Fase 94A — `POST /auth/register` DIHAPUS: endpoint publik ini menerima `role` dari payload
# (termasuk super_admin). Pembuatan pengguna hanya lewat `POST /admin/users` (users:create).


@router.get("/me")
async def me(user: dict = Depends(get_current_user)):
    return {"data": await session_payload(user)}


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6)


@router.put("/me")
async def update_me(payload: ProfileUpdate, user: dict = Depends(get_current_user)):
    """Profil sendiri: nama & telepon. Peran/email/status TIDAK bisa diubah dari sini (itu urusan admin)."""
    updates = {}
    if payload.name is not None:
        if len(payload.name.strip()) < 2:
            raise HTTPException(400, "Nama minimal 2 karakter.")
        updates["name"] = payload.name.strip()
    if payload.phone is not None:
        updates["phone"] = payload.phone.strip() or None
    if not updates:
        raise HTTPException(400, "Tidak ada perubahan.")
    updates["updated_at"] = now_iso()
    await db.users.update_one({"id": user["id"]}, {"$set": updates})
    await audit_log(user, "update", "profile", user["id"], {k: v for k, v in updates.items() if k != "updated_at"})
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    return {"data": await session_payload({**fresh, "org_id": user.get("org_id"), "active_org_id": user.get("active_org_id")})}


@router.post("/me/password")
async def change_password(payload: PasswordChange, user: dict = Depends(get_current_user)):
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 1})
    if not fresh or not verify_password(payload.current_password, fresh.get("password_hash") or ""):
        raise HTTPException(400, "Kata sandi saat ini salah.")
    if payload.current_password == payload.new_password:
        raise HTTPException(400, "Kata sandi baru harus berbeda dari yang lama.")
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": hash_password(payload.new_password),
                                                           "updated_at": now_iso()}})
    await audit_log(user, "update", "profile", user["id"], {"password_changed": True})
    return {"data": {"ok": True}}


@router.get("/me/activity")
async def my_activity(user: dict = Depends(get_current_user)):
    """Jejak audit tindakan SAYA (20 terakhir) — pengguna berhak melihat apa yang tercatat atas namanya."""
    rows = await db.audit_logs.find({"actor": user.get("email")}, {"_id": 0}).sort("created_at", -1).to_list(20)
    return {"data": rows}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Berhasil keluar"}


async def _tenant_gate(user: dict) -> None:
    """Gerbang penyewa — SAMA dengan yang dipakai `/auth/login`.

    Kalau gerbang ini tidak ada di jalur perpanjangan, perbaikan Fase 54 justru membuka
    pintu belakang: organisasi yang sudah disuspend tetap bisa memperpanjang sesinya
    berulang kali selama bekal 7 harinya belum habis, sehingga "menonaktifkan penyewa"
    hanya menjadi tulisan di layar admin.
    """
    if user.get("role") == "super_admin":
        return
    org = await db.orgs.find_one({"id": user.get("home_org_id", user.get("org_id"))},
                                {"_id": 0, "status": 1})
    if org and org.get("status") == "suspended":
        raise session_error(SESSION_REVOKED, status_code=403,
                            detail="Organisasi Anda sedang dinonaktifkan. Hubungi super admin.")


def _read_refresh_token(request: Request, body: dict) -> list:
    """Kandidat bekal perpanjangan: cookie, badan permintaan, lalu tajuk khusus.

    Peramban memakai cookie `httponly` (tidak bisa dibaca JavaScript — memang itu gunanya).
    Klien BUKAN peramban (skrip gate, aplikasi lapangan, alat uji) tidak punya cookie jar,
    jadi jalur badan/tajuk disediakan agar mereka tidak dipaksa memalsukan peramban.
    """
    out = []
    ck = request.cookies.get("refresh_token")
    if ck:
        out.append(ck)
    fromm_body = (body or {}).get("refresh_token")
    if fromm_body and fromm_body not in out:
        out.append(fromm_body)
    hdr = request.headers.get("X-Refresh-Token")
    if hdr and hdr not in out:
        out.append(hdr)
    return out


@router.post("/refresh")
async def refresh(request: Request, response: Response):
    """Perpanjang sesi TANPA meminta pemakai mengetik sandi lagi.

    ## Cacat yang ditutup endpoint ini

    Baris pertama berkas ini sudah menjanjikan "refresh" sejak lama, `login()` dan
    `register()` sudah memanggil `create_refresh_token()`, dan `_set_cookies()` sudah menulis
    cookie `refresh_token` berumur 7 hari — tetapi **tidak ada satu baris pun yang
    membacanya**. Jadi sesi mati keras di jam ke-24: pemakai yang sedang mengisi rincian
    biaya kontrak atau dialog tahap legal kehilangan pekerjaannya dan dilempar ke halaman
    masuk. Itulah keluhan "sesi sering habis, harus login berulang".

    ## Yang dipaksakan di sini

    1. **Jenis token dipaksa.** Hanya token ber-`type="refresh"` diterima; token kerja yang
       dikirim ke sini ditolak. Kalau tidak, umur sesi efektif menjadi 7 hari dan seluruh
       guna access token hilang.
    2. **Gerbang akun & penyewa sama dengan login.** Akun nonaktif dan organisasi disuspend
       TIDAK bisa memperpanjang; sebabnya dilaporkan `revoked`, bukan `expired`.
    3. **Konteks penyewa dipertahankan.** `super_admin` yang sedang "bertindak sebagai"
       penyewa lain tetap di penyewa itu — klaim `active_org_id` dibaca dari token kerja yang
       ADA (walau sudah kedaluwarsa; tanda tangannya tetap diperiksa). Tanpa ini, sekali
       diperpanjang ia pulang ke org asalnya tanpa pesan apa pun.
    4. **Bentuk profil sesi tetap satu.** Jawaban memakai `session_payload()` yang sama
       dengan `/login` dan `/me` (aturan Fase 53), sehingga izin yang baru diubah admin ikut
       berlaku begitu sesi diperpanjang dan tidak ada pintu masuk yang bentuknya beda.
    5. **Jendela bergeser, tapi tetap berbatas.** Bekal 7 hari hanya diperbarui bila sisanya
       sudah kurang dari separuh — supaya orang yang MEMANG masih bekerja tidak diusir tepat
       di hari ke-7, tetapi jendelanya tidak menjadi tak terbatas hanya karena aplikasi
       ramai memanggil endpoint ini.
    """
    try:
        body = await request.json()
    except Exception:
        body = {}
    tokens = _read_refresh_token(request, body if isinstance(body, dict) else {})
    payload, state = decode_session_tokens(tokens, expected_type="refresh")
    if payload is None:
        raise session_error(state)

    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    if not user:
        raise session_error(SESSION_REVOKED,
                            detail="Akun Anda tidak ditemukan lagi. Hubungi admin.")
    if not user.get("is_active", True):
        raise session_error(SESSION_REVOKED, status_code=403)
    if user.get("role") == "ai_agent":  # akun layanan Estora AI: tidak punya sesi yang bisa diperpanjang
        raise session_error(SESSION_REVOKED, status_code=403)
    user["home_org_id"] = user.get("org_id")
    await _tenant_gate(user)

    # Konteks "bertindak sebagai" dibaca dari token KERJA (bukan dari token refresh, yang
    # sengaja tidak membawa klaim peran/organisasi apa pun).
    prev = claims_ignoring_expiry(candidate_tokens(request), expected_type="access")
    active = prev.get("active_org_id") if user.get("role") == "super_admin" else None

    access = create_access_token(user["id"], user["email"], user["role"], active_org_id=active)
    response.set_cookie("access_token", access, httponly=True, secure=COOKIE_SECURE,
                        samesite=COOKIE_SAMESITE, max_age=ACCESS_MAX_AGE, path="/")
    renewal = "renewed"
    sisa = payload.get("exp", 0) - int(time.time())
    if sisa < REFRESH_TTL.total_seconds() / 2:
        response.set_cookie("refresh_token", create_refresh_token(user["id"]), httponly=True,
                            secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE,
                            max_age=REFRESH_MAX_AGE, path="/")
        renewal = "slid"

    user = apply_org_context(user, {"active_org_id": active})
    return {"data": await session_payload(user), "access_token": access,
            "token_type": "bearer", "renewal": renewal}
