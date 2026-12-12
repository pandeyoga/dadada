"""Perbaikan data keamanan P0 (sekali jalan, idempoten) dan laporan untuk pemilik.

Dipanggil di lifespan setelah `run_migrations()`. Jalan pertama mencatat laporan di
`migration_runs` (`name` = MIGRATION_NAME); jalan berikutnya dilewati kecuali `force=True`.

Yang DIUBAH:
- `portal_otps` lama (kode polos) dihapus.
- `email` di `customers`, `leads`, `portal_users` dijadikan huruf kecil, kecuali yang bentrok
  dengan dokumen lain di org yang sama (bentrokan hanya dilaporkan).
- Badan pesan OTP lama di `messages` disamarkan.

Yang hanya DILAPORKAN: portal user yang org-nya beda dengan org customer-nya, akun peran
platform yang tidak dibuat lewat seed/CLI, jejak pemberian peran platform di audit log, akun
demo yang masih aktif di produksi tanpa DEMO_MODE, dokumen tanpa `org_id` (tidak lagi
ditemukan lookup portal sejak D4), serta jumlah org (total/aktif) dan apakah org demo
`org-nusa` masih aktif (`demo_org_present`; org kedua membuat matriks izin terkunci, D7).
"""
import logging
import os
import re

import runtime_config as rc
from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger("sipro.migrations_security_p0")

MIGRATION_NAME = "keamanan_p0_2026_12"
OTP_BODY_RE = re.compile(r"^Kode OTP Portal Estora Anda: \d{4,8}")
# Sebelum rebrand (commit 6baef81) OTP tercatat dengan awalan "SIPRO" dan kind "notification".
LEGACY_OTP_BODY_RE = re.compile(r"^Kode OTP Portal (Estora|SIPRO) Anda: \d{4,8}")
EMAIL_COLLECTIONS = ("customers", "leads", "portal_users")
# Akun demo org kedua yang dibuat seed (lihat seed.seed_if_empty).
EXTRA_DEMO_EMAILS = ("owner@nusaproperti.co.id",)
DEMO_ORG_ID = "org-nusa"  # org kedua yang dibuat seed demo lama (SEED_DEMO_USERS dulu bawaannya menyala)
_ORG_ACTIVE = {"status": {"$ne": "suspended"}}
_NO_ORG = {"org_id": {"$in": [None, ""]}}  # cocok juga untuk field yang tidak ada


def _platform_roles() -> list:
    from rbac import PLATFORM_ROLES  # impor lambat: rbac memuat security/fastapi
    return sorted(PLATFORM_ROLES)


def _superadmin_email() -> str:
    return (os.environ.get("SUPERADMIN_EMAIL") or "superadmin@estora.id").strip().lower()


def _ident(doc: dict) -> str:
    return doc.get("id") or str(doc["_id"])


async def _delete_plain_otps() -> int:
    res = await db.portal_otps.delete_many(
        {"$or": [{"code": {"$exists": True}}, {"code_hash": {"$exists": False}}]})
    return res.deleted_count


async def _lowercase_emails(coll: str) -> tuple:
    """(jumlah diubah, daftar bentrokan). Dokumen yang bentrok dibiarkan apa adanya."""
    changed, collisions, seen = 0, [], set()
    cands = await db[coll].find({"email": {"$type": "string", "$regex": "[A-Z]"}},
                                {"_id": 1, "id": 1, "org_id": 1, "email": 1}).to_list(None)
    for doc in cands:
        low = doc["email"].lower()
        key = (doc.get("org_id"), low)
        if key in seen:
            continue
        same = await db[coll].find(
            {"org_id": doc.get("org_id"), "email": {"$regex": f"^{re.escape(low)}$", "$options": "i"}},
            {"_id": 1, "id": 1}).to_list(None)
        if len(same) > 1:
            seen.add(key)
            collisions.append({"collection": coll, "org_id": doc.get("org_id"), "email": low,
                               "ids": sorted(_ident(d) for d in same)})
            continue
        res = await db[coll].update_one({"_id": doc["_id"], "email": doc["email"]}, {"$set": {"email": low}})
        changed += res.modified_count
    return changed, collisions


async def _portal_org_mismatch() -> list:
    pus = await db.portal_users.find({"customer_id": {"$nin": [None, ""]}},
                                     {"_id": 1, "id": 1, "org_id": 1, "customer_id": 1}).to_list(None)
    ids = list({p["customer_id"] for p in pus})
    org_of = {c["id"]: c.get("org_id") async for c in
              db.customers.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "org_id": 1})}
    return sorted(_ident(p) for p in pus
                  if p["customer_id"] in org_of and org_of[p["customer_id"]] != p.get("org_id"))


async def _redact_otp_messages() -> int:
    from wa_gateway import REDACTED_OTP_BODY
    res = await db.messages.update_many(
        {"body": {"$ne": REDACTED_OTP_BODY},
         "$or": [{"kind": "otp"}, {"body": {"$regex": OTP_BODY_RE.pattern}},
                 {"body": {"$regex": LEGACY_OTP_BODY_RE.pattern}}]},
        {"$set": {"body": REDACTED_OTP_BODY, "redacted": True}})
    return res.modified_count


async def _superadmins_to_review() -> list:
    rows = await db.users.find(
        {"role": {"$in": _platform_roles()}, "created_via": {"$nin": ["seed", "cli"]},
         "platform_granted_via": {"$ne": "cli"}},
        {"_id": 0, "email": 1}).to_list(None)
    sa = _superadmin_email()
    return sorted(r["email"] for r in rows if r.get("email") and r["email"].lower() != sa)


async def _superadmin_grants_in_audit() -> list:
    rows = await db.audit_logs.find({"resource": "users", "meta.role": {"$in": _platform_roles()}},
                                    {"_id": 1, "id": 1}).to_list(None)
    return sorted(_ident(r) for r in rows)


async def _demo_accounts_active() -> list:
    if not rc.is_production() or rc.demo_mode():
        return []
    import seed
    import seed_phase29
    emails = [u["email"] for u in seed.DEMO_USERS + seed_phase29.NEW_USERS] + list(EXTRA_DEMO_EMAILS)
    rows = await db.users.find({"email": {"$in": emails}, "is_active": {"$ne": False}},
                               {"_id": 0, "email": 1}).to_list(None)
    return sorted(r["email"] for r in rows)


async def run_security_p0(force: bool = False) -> dict:
    if not force and await db.migration_runs.find_one({"name": MIGRATION_NAME}, {"_id": 1}):
        return {"skipped": True}
    lowered, collisions = {}, []
    for coll in EMAIL_COLLECTIONS:
        lowered[coll], found = await _lowercase_emails(coll)
        collisions += found
    report = {
        "portal_otps_deleted": await _delete_plain_otps(),
        "emails_lowercased": lowered,
        "email_collisions": collisions,
        "portal_org_mismatch": await _portal_org_mismatch(),
        "messages_redacted": await _redact_otp_messages(),
        "superadmins_to_review": await _superadmins_to_review(),
        "superadmin_grants_in_audit": await _superadmin_grants_in_audit(),
        "demo_accounts_active": await _demo_accounts_active(),
        "docs_without_org_id": {c: await db[c].count_documents(_NO_ORG) for c in EMAIL_COLLECTIONS},
        "orgs_total": await db.orgs.count_documents({}),
        "orgs_active": await db.orgs.count_documents(_ORG_ACTIVE),
        "demo_org_present": bool(await db.orgs.find_one({"id": DEMO_ORG_ID, **_ORG_ACTIVE}, {"_id": 1})),
    }
    await db.migration_runs.insert_one({"id": new_id(), "name": MIGRATION_NAME, "at": now_iso(), **report})
    perlu = {k: len(v) for k, v in report.items() if isinstance(v, list) and v}
    perlu.update({f"docs_without_org_id.{k}": n for k, n in report["docs_without_org_id"].items() if n})
    if report["demo_org_present"]:
        perlu["demo_org_present"] = True
    if perlu:
        logger.warning("Migrasi %s: perlu ditinjau pemilik %s. Lihat: python manage_security.py report",
                       MIGRATION_NAME, perlu)
    return report
