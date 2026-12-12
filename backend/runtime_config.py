"""Konfigurasi runtime: flag env, syarat jalan pintas demo, OTP master, validasi startup.

Env dibaca saat fungsi dipanggil (bukan saat impor) supaya uji bisa memakai monkeypatch.
Modul ini tidak mengimpor `db`.
"""
import hashlib
import hmac
import logging
import os

logger = logging.getLogger("sipro.runtime_config")

_TRUE = {"1", "true", "yes", "on"}

# Digest sha256 nilai lemah/bawaan lama (sandi demo, JWT contoh, placeholder umum).
# Hanya digest yang disimpan; nilai aslinya tidak boleh ada di repo.
KNOWN_WEAK_SHA256: frozenset = frozenset({
    "fddc473ea0f5a445686f735d0cdb28b46130c2fdc538cecec9e5f946fe6940aa",
    "937e8d5fbb48bd4949536cd65b8d35c426b80d2f830c5c308e2cdec422ae2244",
    "f6a2147a7737d924b1783d3527ca2bbb09e30cb2d9ccaf9250bac3a0ec043349",
    "84463f36acdbfbd7c1ed845dc98275ad947a8ae0f50dcaef935ee0671e208943",
    "057ba03d6c44104863dc7361fe4578965d1887360f90a0895882e58a6248fc86",
    "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
    "2bb80d537b1da3e38bd30361aa855686bde0eacd7162fef6a25fe97bf527a25b",
    "240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9",
    "048af2438891a89a3536ac09cc96ccbd34a1714e88cf8fdb63e6186dcc3ff89d",
})


class StartupConfigError(RuntimeError):
    """Konfigurasi produksi tidak aman; pesan hanya menyebut nama env, bukan nilainya."""


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "")
    if not raw.strip():
        return default
    return raw.strip().lower() in _TRUE


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip())
    except (ValueError, AttributeError):
        return default


def is_production() -> bool:
    return os.environ.get("ENV", "").strip().lower() == "production"


def demo_mode() -> bool:
    return env_flag("DEMO_MODE", False)


def demo_shortcuts_allowed() -> bool:
    return (not is_production()) or demo_mode()


def _env_or_none(name: str):
    return os.environ.get(name) or None


def demo_user_password():
    return _env_or_none("DEMO_USER_PASSWORD")


def superadmin_password():
    return _env_or_none("SUPERADMIN_PASSWORD")


def seed_demo_users_enabled() -> bool:
    return env_flag("SEED_DEMO_USERS", False) and demo_shortcuts_allowed() and bool(demo_user_password())


def portal_otp_template_code() -> str:
    """Kode `wa_templates` (status approved) untuk OTP portal otomatis lewat WA resmi."""
    return (os.environ.get("PORTAL_OTP_TEMPLATE_CODE") or "").strip() or "portal_otp"


def master_otp():
    v = (os.environ.get("PORTAL_MASTER_OTP") or "").strip()
    if v.isdigit() and 6 <= len(v) <= 12 and demo_shortcuts_allowed():
        return v
    return None


def master_otp_matches(code: str) -> bool:
    m = master_otp()
    if not m or not code:
        return False
    return hmac.compare_digest(str(code).strip().encode(), m.encode())


def is_blocklisted(value) -> bool:
    """True bila sha256(value) ada di `KNOWN_WEAK_SHA256` (nilai bawaan/contoh lama yang publik)."""
    return bool(value) and hashlib.sha256(value.encode()).hexdigest() in KNOWN_WEAK_SHA256


def is_weak_secret(value, min_len: int) -> bool:
    if not value or len(value) < min_len or len(set(value)) < 4:
        return True
    return is_blocklisted(value)


def validate_startup() -> list:
    """Kembalikan daftar peringatan; di produksi lempar StartupConfigError bila ada masalah."""
    problems, warnings = [], []
    prod = is_production()
    if prod:
        if is_weak_secret(os.environ.get("JWT_SECRET"), 32):
            problems.append("JWT_SECRET kosong, kurang dari 32 karakter, atau termasuk daftar blokir")
        if is_weak_secret(superadmin_password(), 12):
            problems.append("SUPERADMIN_PASSWORD kosong, kurang dari 12 karakter, atau termasuk daftar blokir")
        if demo_mode() and env_flag("SEED_DEMO_USERS") and is_weak_secret(demo_user_password(), 12):
            problems.append("DEMO_USER_PASSWORD kosong, kurang dari 12 karakter, atau termasuk daftar blokir")
    if demo_mode():
        warnings.append("DEMO_MODE=true: OTP master, dev_code, dan akun demo AKTIF")
    if prod and not demo_mode():
        if (os.environ.get("PORTAL_MASTER_OTP") or "").strip():
            warnings.append("PORTAL_MASTER_OTP diabaikan di produksi tanpa DEMO_MODE")
        if env_flag("SEED_DEMO_USERS"):
            warnings.append("SEED_DEMO_USERS=true diabaikan di produksi tanpa DEMO_MODE")
    if problems:
        raise StartupConfigError("Konfigurasi tidak aman: " + "; ".join(problems))
    return warnings
