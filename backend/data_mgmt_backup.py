"""Backup (JSON penuh per organisasi) & restore, plus snapshot tersimpan di server.

Cakupan: hanya koleksi tenant ber-`org_id` milik org, dan `file_blobs` (opsional — bisa
besar). Akun, org, audit, izin, dan koleksi global lain tidak pernah ikut (lihat
`tenant_data`); rahasia dicabut. Restore menolak arsip org lain dan membuat snapshot
pengaman dulu.
"""
import base64
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId
from pymongo.errors import BulkWriteError

from db import db
from core_utils import new_id, now_iso
from tenant_data import SECRET_FIELDS, is_tenant_collection, strip_secrets
import estate_refs

logger = logging.getLogger("sipro.data_mgmt.backup")
FORMAT, VERSION = "sipro-backup", 1
SYSTEM_COLLS = {"data_backups"}
_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def backup_dir(org: str) -> Path:
    p = Path(os.environ["BACKUP_DIR"]) / _SAFE.sub("-", org)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _json_default(o):
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, ObjectId):
        return str(o)
    if isinstance(o, bytes):
        return {"$b64": base64.b64encode(o).decode()}
    return str(o)


def _clean(doc: dict) -> dict:
    if isinstance(doc.get("_id"), ObjectId):
        doc.pop("_id")
    return doc


async def _org_filter(coll: str, org: str, include_files: bool):
    if coll == "file_blobs":
        return {"path": {"$regex": f"/{re.escape(org)}/"}} if include_files else None
    return {"org_id": org}


async def dump_org(org: str, actor: str, include_files: bool = False, label: str = "") -> dict:
    names = sorted(n for n in await db.list_collection_names()
                   if (is_tenant_collection(n) and n not in SYSTEM_COLLS) or n == "file_blobs")
    data, counts = {}, {}
    for coll in names:
        q = await _org_filter(coll, org, include_files)
        if q is None:
            continue
        docs = [strip_secrets(coll, _clean(d)) async for d in db[coll].find(q)]
        if docs:
            data[coll] = docs
            counts[coll] = len(docs)
    org_doc = await db.orgs.find_one({"id": org}, {"_id": 0, "name": 1})
    return {"meta": {"format": FORMAT, "version": VERSION, "org_id": org,
                     "org_name": (org_doc or {}).get("name"), "created_at": now_iso(),
                     "created_by": actor, "include_files": include_files, "label": label,
                     "collections": counts, "documents": sum(counts.values())},
            "data": data}


def to_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")


def parse_backup(content: bytes) -> dict:
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"Berkas bukan JSON backup yang sah: {e}")
    meta = payload.get("meta") or {}
    if meta.get("format") != FORMAT or not isinstance(payload.get("data"), dict):
        raise ValueError("Format berkas tidak dikenal — gunakan berkas hasil Backup JSON Estora.")
    if int(meta.get("version", 0)) > VERSION:
        raise ValueError("Versi backup lebih baru dari aplikasi ini.")
    return payload


# ------------------------------------------------------------------ snapshot di server
async def save_snapshot(org: str, actor: str, include_files: bool, label: str,
                        kind: str = "manual") -> dict:
    payload = await dump_org(org, actor, include_files, label)
    raw = to_bytes(payload)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    fname = f"{stamp}__{_SAFE.sub('-', label or kind)[:40]}.json"
    (backup_dir(org) / fname).write_bytes(raw)
    rec = {"id": new_id(), "org_id": org, "filename": fname, "label": label or kind, "kind": kind,
           "size": len(raw), "include_files": include_files,
           "collections": payload["meta"]["collections"],
           "documents": payload["meta"]["documents"],
           "created_by": actor, "created_at": payload["meta"]["created_at"]}
    await db.data_backups.insert_one(dict(rec))
    rec.pop("_id", None)
    await prune_snapshots(org)
    return rec


async def prune_snapshots(org: str) -> int:
    """Hapus snapshot (berkas + rekaman) yang lebih tua dari BACKUP_RETENTION_DAYS (bawaan 30,
    maks 36500; <= 0 mematikan). Tidak pernah melempar: kegagalan per rekaman hanya dicatat."""
    try:
        days = int(os.environ.get("BACKUP_RETENTION_DAYS") or 30)
    except ValueError:
        days = 30
    if days <= 0:
        return 0
    days = min(days, 36500)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    n = 0
    async for rec in db.data_backups.find({"org_id": org, "created_at": {"$lt": cutoff}}):
        fname = rec.get("filename")
        if fname:
            try:
                (backup_dir(org) / fname).unlink(missing_ok=True)
            except OSError as e:
                logger.warning("prune: gagal menghapus berkas snapshot %s: %s", fname, e)
        else:
            logger.warning("prune: rekaman snapshot %s tanpa filename", rec.get("id"))
        await db.data_backups.delete_one({"_id": rec["_id"]})
        n += 1
    return n


async def list_snapshots(org: str) -> list:
    return await db.data_backups.find({"org_id": org}, {"_id": 0}).sort("created_at", -1).to_list(200)


async def get_snapshot(org: str, sid: str) -> tuple:
    rec = await db.data_backups.find_one({"id": sid, "org_id": org}, {"_id": 0})
    if not rec:
        raise LookupError("Snapshot tidak ditemukan.")
    path = backup_dir(org) / rec["filename"]
    if not path.exists():
        raise LookupError("Berkas snapshot sudah tidak ada di server.")
    return rec, path


async def delete_snapshot(org: str, sid: str) -> dict:
    rec, path = await get_snapshot(org, sid)
    path.unlink(missing_ok=True)
    await db.data_backups.delete_one({"id": sid, "org_id": org})
    return {"deleted": True, "filename": rec["filename"]}


# ------------------------------------------------------------------ restore
async def _unique_indexes(coll: str) -> list:
    info = await db[coll].index_information()
    return [[k for k, _ in ix["key"]] for ix in info.values() if ix.get("unique")]


def _merge_key(coll: str, d: dict, org: str, uniques: list):
    """Kunci upsert, selalu terikat org: file_blobs → path; _id/id/indeks unik + org_id."""
    if coll == "file_blobs":
        return {"path": d["path"]} if d.get("path") else None
    base = {"org_id": org}
    if "_id" in d:
        return {"_id": d["_id"], **base}
    if d.get("id"):
        return {"id": d["id"], **base}
    for fields in uniques:
        if fields and all(f in d for f in fields):
            return {**{f: d[f] for f in fields}, **base}
    return None


async def _carry_secrets(coll: str, docs: list, org: str) -> None:
    """Arsip tak memuat rahasia; salin dari dokumen yang ada (cocok lewat id) agar tak hilang."""
    fields = SECRET_FIELDS.get(coll)
    if not fields:
        return
    for d in docs:
        if not d.get("id"):
            continue
        ex = await db[coll].find_one({"id": d["id"], "org_id": org})
        for f in fields:
            if ex and f in ex and f not in d:
                d[f] = ex[f]


async def _classify(coll: str, d: dict, org: str) -> str:
    """'ok' | 'rejected_org' | 'skipped_foreign_id' untuk satu dokumen arsip (R7)."""
    if coll == "file_blobs":
        return "ok" if f"/{org}/" in str(d.get("path", "")) else "rejected_org"
    if "org_id" in d and d["org_id"] != org:
        return "rejected_org"
    if d.get("id") and await db[coll].find_one(
            {"id": d["id"], "org_id": {"$ne": org}}, {"_id": 1}):
        return "skipped_foreign_id"
    return "ok"


async def _screen(coll: str, docs: list, org: str, rep: dict) -> list:
    """Lapis per dokumen (R7): org asing ditolak, tanpa org diberi org, id milik org lain dilewati."""
    ok = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        d = {k: v for k, v in d.items() if k != "_id"}
        verdict = await _classify(coll, d, org)
        if verdict != "ok":
            rep[verdict] += 1
            continue
        if coll != "file_blobs":
            d["org_id"] = org
            d.pop("password_hash", None)
        ok.append(d)
    return ok


async def _prescan_replace(payload: dict, org: str) -> None:
    for coll, docs in payload["data"].items():
        if coll in SYSTEM_COLLS or not isinstance(docs, list):
            continue
        if not is_tenant_collection(coll) and coll != "file_blobs":
            continue
        for d in docs:
            if isinstance(d, dict) and await _classify(coll, d, org) != "ok":
                raise ValueError("Arsip memuat data organisasi lain; restore dibatalkan.")


async def _check_replace_refs(payload: dict, org: str) -> None:
    """Replace mengosongkan koleksi arsip milik org: tolak utuh (EstateReferenced) bila data yang
    dirujuk estate tidak ada lagi di arsip."""
    for coll, docs in payload["data"].items():
        if coll in estate_refs.REF_COLLECTIONS and isinstance(docs, list):
            keep = {d.get("id") for d in docs if isinstance(d, dict)}
            await estate_refs.check_wipe(org, coll, keep_ids=keep)


def _foreign_archive_error(payload: dict, org: str) -> None:
    src = (payload.get("meta") or {}).get("org_id")
    if src and src != org:
        raise ValueError("Arsip ini milik organisasi lain; restore lintas organisasi tidak diizinkan.")


async def restore(payload: dict, org: str, actor: str, mode: str, actor_user: dict) -> dict:
    """mode 'replace' = hapus data org pada koleksi yang ada di backup lalu isi ulang;
    'merge' = upsert per `id` (dokumen lain dibiarkan). Hanya koleksi tenant milik `org`."""
    if mode not in ("replace", "merge"):
        raise ValueError("Mode restore harus 'replace' atau 'merge'.")
    _foreign_archive_error(payload, org)  # sebelum snapshot: tidak ada yang ditulis
    if mode == "replace":
        await _prescan_replace(payload, org)  # replace tak boleh menghapus lalu menolak
        await _check_replace_refs(payload, org)  # sebelum snapshot: tidak ada yang ditulis
    src_org = payload["meta"].get("org_id")
    pre = await save_snapshot(org, actor, include_files=True, label="pra-restore", kind="auto")
    report = {}
    for coll, docs in payload["data"].items():
        if coll in SYSTEM_COLLS or not isinstance(docs, list):
            continue
        if not is_tenant_collection(coll) and coll != "file_blobs":
            report[coll] = {"ignored": True}
            continue
        rep = {"deleted": 0, "inserted": 0, "updated": 0, "rejected_org": 0, "skipped_foreign_id": 0}
        docs = await _screen(coll, docs, org, rep)
        await _carry_secrets(coll, docs, org)
        if mode == "replace":
            q = await _org_filter(coll, org, include_files=True)
            rep["deleted"] = (await db[coll].delete_many(q)).deleted_count
            if docs:
                try:
                    await db[coll].insert_many([dict(d) for d in docs], ordered=False)
                    rep["inserted"] = len(docs)
                except BulkWriteError as e:
                    rep["inserted"] = int(e.details.get("nInserted", 0))
                    report.setdefault("_warnings", []).append(
                        f"{coll}: {len(docs) - rep['inserted']} dokumen ditolak indeks unik.")
        else:
            uniques = await _unique_indexes(coll)
            for d in docs:
                key = _merge_key(coll, d, org, uniques)
                if key is None:
                    await db[coll].insert_one(dict(d))
                    rep["inserted"] += 1
                    continue
                res = await db[coll].replace_one(key, dict(d), upsert=True)
                if res.upserted_id is not None:
                    rep["inserted"] += 1
                else:
                    rep["updated"] += 1
        report[coll] = rep
    logger.warning("RESTORE %s oleh %s (org %s): %s koleksi", mode, actor, org, len(report))
    return {"mode": mode, "source_org": src_org, "snapshot_before": pre,
            "collections": report,
            "documents": sum(r.get("inserted", 0) + r.get("updated", 0) for r in report.values()
                             if isinstance(r, dict))}
