"""Batas data tenant untuk backup, restore, dan impor penuh (D8, D9, D12).

Koleksi non-tenant (akun, org, audit, akuntansi global, penghitung, izin, sesi/OTP) tidak
pernah ikut di-dump maupun ditimpa oleh restore/impor. Rahasia dicabut dari setiap dokumen.
Koleksi milik estate/platform (awalan `estate_`/`pd_` dan registry estate) juga tidak pernah
ikut (perubahan #8, R12): datanya hanya ditulis lewat repo estate dalam transaksi.
"""
import copy
import logging

logger = logging.getLogger("sipro.tenant_data")

TENANT_EXCLUDED = frozenset({
    "users", "orgs", "app_flags", "audit_logs", "journal_entries", "accounting_periods",
    "gl_year_closings", "counters", "sequences", "permission_settings", "roles",
    "portal_otps", "portal_login_codes", "data_backups", "data_import_sessions",
    "wa_webhook_events", "migration_runs",
})

SECRET_FIELDS = {
    "users": ("password_hash",),
    "channel_accounts": ("credentials_enc", "api_key_enc", "token_enc", "webhook_secret_hash",
                         "webhook_secret_enc", "register_pin_enc"),
}


ESTATE_PREFIXES = ("estate_", "pd_")
RESTORE_PREFIX = "_restore_"  # koleksi sementara restore mode ganti (ADR 0017)
# Cadangan statis bila registry estate tak terbaca; G20 menjaga isinya mencakup semua nama tanpa awalan.
_ESTATE_FALLBACK = frozenset(
    {
        "estates",
        "operator_terms",
        "ledger_books",
        "persons",
        "unit_ownerships",
        "households",
        "invite_batches",
        "household_members",
        "occupancy_periods",
        "consent_records",
        "app_devices",
        "resident_notifications",
        "access_audit_logs",
    }
)


def estate_owned() -> frozenset[str]:
    """Koleksi milik estate menurut registry, plus cadangan statis. Tidak pernah melempar."""
    try:
        from estate import public_api  # malas: tenant_data dimuat lebih dulu oleh legacy

        return frozenset(public_api.owned_collections()) | _ESTATE_FALLBACK
    except Exception:  # noqa: BLE001 — estate rusak tidak boleh menjatuhkan backup/restore legacy
        logger.warning("estate: owned_collections tak terbaca; pakai cadangan statis", exc_info=True)
        return _ESTATE_FALLBACK


def is_tenant_collection(name: str) -> bool:
    return (not name.startswith("system.") and name not in TENANT_EXCLUDED
            and not name.startswith((*ESTATE_PREFIXES, RESTORE_PREFIX)) and name not in estate_owned())


def strip_secrets(coll: str, doc: dict) -> dict:
    out = dict(doc)
    out.pop("password_hash", None)
    for f in SECRET_FIELDS.get(coll, ()):
        out.pop(f, None)
    return out


def sanitize_backup(payload: dict) -> dict:
    """Salinan arsip tanpa koleksi non-tenant dan tanpa rahasia; meta dihitung ulang."""
    out = copy.deepcopy(payload)
    data = {}
    for coll, docs in (out.get("data") or {}).items():
        if not is_tenant_collection(coll) or not isinstance(docs, list):
            continue
        data[coll] = [strip_secrets(coll, d) if isinstance(d, dict) else d for d in docs]
    out["data"] = data
    meta = out.setdefault("meta", {})
    counts = {c: len(d) for c, d in data.items() if d}
    meta["collections"] = counts
    meta["documents"] = sum(counts.values())
    return out
