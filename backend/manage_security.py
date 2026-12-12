"""CLI keamanan platform (D5): satu-satunya jalan memberi/mencabut peran platform.

Dijalankan di container backend, mis. `docker compose ... exec -T backend python manage_security.py list`:

  set-password --email E   sandi baru dibaca dari stdin (minimal 12 karakter); berlaku untuk user mana pun
  grant --email E          jadikan super admin (dicatat platform_granted_via=cli)
  revoke --email E --role R  cabut super admin, ganti ke peran R (peran dikenal, bukan peran platform)
  list                     daftar akun peran platform
  rekey-secrets            JWT_SECRET LAMA dibaca dari stdin; kredensial channel dienkripsi ulang
                           dengan JWT_SECRET sekarang (setelah rotasi, lihat deploy/rotate_jwt_secret.sh).
                           Keluar 3 = tidak ada yang ditulis; 4 = gagal setelah penulisan dimulai (ulangi).
  report                   laporan migrasi keamanan P0 terakhir (JSON)

Sandi dan rahasia tidak pernah dicetak. Semua perubahan dicatat di audit log (actor "cli").
"""
import argparse
import asyncio
import getpass
import json
import logging
import os
import re
import sys
from typing import TextIO

from cryptography.fernet import InvalidToken

import runtime_config as rc
from core_utils import now_iso
from db import db, ORG_ID

logger = logging.getLogger("sipro.manage_security")

MIN_PASSWORD = 12
# Kode keluar `rekey-secrets`, dibaca deploy/rotate_jwt_secret.sh:
#   3 = gagal SEBELUM ada penulisan → aman memulihkan JWT_SECRET lama;
#   4 = gagal SETELAH penulisan dimulai → JWT_SECRET baru WAJIB dipertahankan, rekey diulang.
EXIT_REKEY_NOTHING_WRITTEN = 3
EXIT_REKEY_INCOMPLETE = 4
# Akun layanan (tidak bisa login lewat form) bukan tujuan pencabutan super admin.
NON_TARGET_ROLES = frozenset({"ai_agent"})
_CLI_ACTOR = {"email": "cli", "role": "system"}


def _rbac():
    import rbac  # impor lambat: rbac memuat fastapi/security
    return rbac


async def _audit(org_id, action: str, resource: str, entity_id, meta: dict) -> None:
    await _rbac().audit_log({**_CLI_ACTOR, "org_id": org_id or ORG_ID}, action, resource, entity_id, meta)


async def _user(email: str) -> dict:
    email = (email or "").strip()
    if not email:
        raise ValueError("Email wajib diisi.")
    rows = await db.users.find({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}},
                               {"_id": 0, "password_hash": 0}).to_list(3)
    if not rows:
        raise LookupError(f"User {email} tidak ditemukan.")
    if len(rows) > 1:
        raise ValueError(f"Email {email} cocok dengan lebih dari satu user; rapikan datanya dulu.")
    return rows[0]


async def set_password(email: str, password: str) -> dict:
    from security import hash_password
    if rc.is_weak_secret(password, MIN_PASSWORD):
        raise ValueError(f"Sandi minimal {MIN_PASSWORD} karakter dan tidak boleh termasuk daftar sandi lemah.")
    u = await _user(email)
    await db.users.update_one({"id": u["id"]}, {"$set": {"password_hash": hash_password(password), "updated_at": now_iso()}})
    await _audit(u.get("org_id"), "cli_set_password", "users", u["id"], {"email": u["email"]})
    return {"id": u["id"], "email": u["email"], "role": u.get("role")}


async def grant_super_admin(email: str) -> dict:
    u = await _user(email)
    ts = now_iso()
    await db.users.update_one({"id": u["id"]}, {
        "$set": {"role": "super_admin", "platform_granted_via": "cli", "platform_granted_at": ts, "updated_at": ts},
        "$unset": {"platform_revoked_at": ""}})
    await _audit(u.get("org_id"), "cli_grant", "users", u["id"],
                 {"email": u["email"], "from_role": u.get("role"), "to_role": "super_admin"})
    return {"id": u["id"], "email": u["email"], "role": "super_admin", "from_role": u.get("role")}


async def revoke_super_admin(email: str, role: str) -> dict:
    rbac = _rbac()
    await rbac.load_custom_roles(force=True)
    if role in rbac.PLATFORM_ROLES or role in NON_TARGET_ROLES or not rbac.is_known_role(role):
        raise ValueError(f"Peran tujuan '{role}' tidak valid: harus peran dikenal yang bukan peran platform.")
    u = await _user(email)
    if u.get("role") not in rbac.PLATFORM_ROLES:
        raise ValueError(f"{u['email']} bukan super admin.")
    sisa = await db.users.count_documents({"role": {"$in": sorted(rbac.PLATFORM_ROLES)},
                                           "is_active": {"$ne": False}, "id": {"$ne": u["id"]}})
    if not sisa:
        raise ValueError("Ditolak: setelah pencabutan tidak tersisa super admin aktif.")
    ts = now_iso()
    await db.users.update_one({"id": u["id"]}, {
        "$set": {"role": role, "platform_revoked_at": ts, "updated_at": ts},
        "$unset": {"platform_granted_via": "", "platform_granted_at": ""}})
    await _audit(u.get("org_id"), "cli_revoke", "users", u["id"],
                 {"email": u["email"], "from_role": u.get("role"), "to_role": role})
    return {"id": u["id"], "email": u["email"], "role": role, "from_role": u.get("role")}


async def list_super_admins() -> list:
    rows = await db.users.find(
        {"role": {"$in": sorted(_rbac().PLATFORM_ROLES)}},
        {"_id": 0, "id": 1, "email": 1, "org_id": 1, "role": 1, "is_active": 1, "created_via": 1,
         "platform_granted_via": 1, "platform_granted_at": 1}).sort("email", 1).to_list(None)
    return rows


class RekeyAborted(Exception):
    """Rekey berhenti sebelum ada dokumen yang ditulis."""


class RekeyIncomplete(Exception):
    """Rekey gagal setelah penulisan dimulai: sebagian dokumen mungkin sudah memakai kunci baru."""


def _rekey_value(value: str, old, new):
    """(nilai baru | None bila sudah memakai kunci sekarang). InvalidToken bila tidak terbaca."""
    try:
        return new.encrypt(old.decrypt(value.encode())).decode()
    except InvalidToken:
        new.decrypt(value.encode())  # sudah dienkripsi ulang (rekey diulang): biarkan
        return None


async def rekey_secrets(old_secret: str) -> dict:
    """Enkripsi ulang semua `*_enc` di `channel_accounts` dari kunci lama ke JWT_SECRET sekarang.
    Bila satu field saja gagal didekripsi, tidak ada yang ditulis (`failed` > 0).

    `RekeyAborted`: berhenti sebelum penulisan. `RekeyIncomplete`: gagal setelah penulisan dimulai;
    aman diulang dengan rahasia lama yang sama (field yang sudah berkunci baru dihitung `already`)."""
    from wa_gateway import fernet_for
    if not old_secret:
        raise RekeyAborted("JWT_SECRET lama kosong.")
    updates, fields, already, failed = {}, 0, 0, []
    try:
        old, new = fernet_for(old_secret), fernet_for(os.environ["JWT_SECRET"])
        async for doc in db.channel_accounts.find({}):
            for key, val in doc.items():
                if not key.endswith("_enc"):
                    continue
                items = val.items() if isinstance(val, dict) else [(None, val)]
                for sub, v in items:
                    if not isinstance(v, str) or not v:
                        continue
                    path = f"{key}.{sub}" if sub is not None else key
                    try:
                        out = _rekey_value(v, old, new)
                    except InvalidToken:
                        failed.append(f"{doc.get('id') or doc['_id']}:{path}")
                        continue
                    if out is None:
                        already += 1
                        continue
                    updates.setdefault(doc["_id"], {})[path] = (v, out)
                    fields += 1
    except Exception as e:  # noqa: BLE001 — belum ada yang ditulis
        raise RekeyAborted(f"membaca channel_accounts gagal ({type(e).__name__})") from e
    result = {"docs": len(updates), "fields": fields, "failed": len(failed), "already": already,
              "failed_fields": failed}
    if failed:
        return result
    done = 0
    try:
        for _id, upd in updates.items():
            # Bersyarat nilai lama: kredensial yang baru disimpan lewat aplikasi selama rekey tidak tertimpa.
            res = await db.channel_accounts.update_one({"_id": _id, **{k: old_v for k, (old_v, _) in upd.items()}},
                                                       {"$set": {k: new_v for k, (_, new_v) in upd.items()}})
            if not res.matched_count:
                result["changed_meanwhile"] = result.get("changed_meanwhile", 0) + 1
            done += 1
    except Exception as e:  # noqa: BLE001
        raise RekeyIncomplete(f"penulisan gagal setelah {done} dari {len(updates)} dokumen ({type(e).__name__})") from e
    try:  # semua penulisan sudah berhasil: audit yang gagal tidak boleh membuat rekey tampak gagal
        await _audit(ORG_ID, "cli_rekey_secrets", "channel_accounts", None,
                     {"docs": result["docs"], "fields": fields, "already": already})
    except Exception:  # noqa: BLE001
        logger.exception("Audit cli_rekey_secrets gagal; rekey tetap berhasil.")
    return result


async def _cli_rekey(stdin: TextIO) -> int:
    try:
        out = await rekey_secrets(_read_secret(stdin, "JWT_SECRET lama: "))
    except RekeyAborted as e:
        print(f"GAGAL: {e}; tidak ada yang ditulis.", file=sys.stderr)
        return EXIT_REKEY_NOTHING_WRITTEN
    except RekeyIncomplete as e:
        print(f"GAGAL setelah penulisan dimulai: {e}. Pertahankan JWT_SECRET baru, lalu jalankan ulang "
              "rekey-secrets dengan JWT_SECRET lama yang sama (aman diulang).", file=sys.stderr)
        return EXIT_REKEY_INCOMPLETE
    if out["failed"]:
        print(f"GAGAL: {out['failed']} field tidak bisa didekripsi dengan kunci lama; tidak ada yang ditulis.",
              file=sys.stderr)
        for f in out["failed_fields"]:
            print(f"  {f}", file=sys.stderr)
        return EXIT_REKEY_NOTHING_WRITTEN
    print(f"OK: {out['fields']} field di {out['docs']} dokumen dienkripsi ulang "
          f"({out['already']} sudah memakai kunci baru).")
    if out.get("changed_meanwhile"):
        print(f"PERINGATAN: {out['changed_meanwhile']} dokumen berubah selama rekey dan dilewati; "
              "jalankan ulang rekey-secrets dengan rahasia lama yang sama.", file=sys.stderr)
    return 0


async def latest_report():
    from migrations_security_p0 import MIGRATION_NAME
    return await db.migration_runs.find_one({"name": MIGRATION_NAME}, {"_id": 0}, sort=[("at", -1)])


def _read_secret(stdin: TextIO, prompt: str) -> str:
    if hasattr(stdin, "isatty") and stdin.isatty():
        return getpass.getpass(prompt)
    return (stdin.readline() or "").rstrip("\r\n")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="manage_security.py", description="CLI keamanan platform Estora.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("set-password", help="setel sandi (dibaca dari stdin)").add_argument("--email", required=True)
    sub.add_parser("grant", help="jadikan super admin").add_argument("--email", required=True)
    rv = sub.add_parser("revoke", help="cabut super admin")
    rv.add_argument("--email", required=True)
    rv.add_argument("--role", required=True)
    sub.add_parser("list", help="daftar super admin")
    sub.add_parser("rekey-secrets", help="enkripsi ulang kredensial (JWT_SECRET lama dari stdin)")
    sub.add_parser("report", help="laporan migrasi keamanan P0 terakhir")
    return p


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


async def run_cli(argv: list, stdin: TextIO) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as e:  # argparse sudah mencetak pesannya ke stderr
        return int(e.code or 2)
    try:
        if args.cmd == "set-password":
            out = await set_password(args.email, _read_secret(stdin, "Sandi baru: "))
            print(f"OK: sandi {out['email']} (peran {out['role']}) diperbarui.")
        elif args.cmd == "grant":
            out = await grant_super_admin(args.email)
            print(f"OK: {out['email']} kini super admin (sebelumnya {out['from_role']}).")
        elif args.cmd == "revoke":
            out = await revoke_super_admin(args.email, args.role)
            print(f"OK: super admin {out['email']} dicabut; peran kini {out['role']}.")
        elif args.cmd == "list":
            for r in await list_super_admins():
                print(f"{r.get('email')}\taktif={r.get('is_active', True)}\torg={r.get('org_id')}"
                      f"\tdibuat={r.get('created_via') or '-'}\tdiberi={r.get('platform_granted_via') or '-'}")
        elif args.cmd == "rekey-secrets":
            return await _cli_rekey(stdin)
        elif args.cmd == "report":
            rep = await latest_report()
            if not rep:
                print("Belum ada laporan migrasi keamanan P0.", file=sys.stderr)
                return 1
            print(_dump(rep))
    except (ValueError, LookupError) as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 1
    return 0


def main(argv: list = None) -> int:
    return asyncio.run(run_cli(argv if argv is not None else sys.argv[1:], sys.stdin))


if __name__ == "__main__":
    sys.exit(main())
