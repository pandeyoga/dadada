"""Batas data tenant untuk backup, restore, dan impor penuh (D8, D9, D12).

Koleksi non-tenant (akun, org, audit, akuntansi global, penghitung, izin, sesi/OTP) tidak
pernah ikut di-dump maupun ditimpa oleh restore/impor. Rahasia dicabut dari setiap dokumen.
"""
import copy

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


def is_tenant_collection(name: str) -> bool:
    return not name.startswith("system.") and name not in TENANT_EXCLUDED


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
