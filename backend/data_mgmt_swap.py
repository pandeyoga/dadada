"""Restore mode ganti yang aman (ADR 0017): periksa arsip, salin data lama, baru ganti.

Urutannya penting. Sebelum ada satu dokumen pun dihapus, MongoDB sudah menerima semua dokumen arsip di koleksi
sementara dan data lama sudah tersalin apa adanya (dengan `_id` dan rahasia). Gagal di tengah = semua koleksi
yang tersentuh dikembalikan. Bila server mati di tengah, salinan `_restore_<id>_old_<koleksi>` tetap ada; cara
mengembalikannya ada di docs/engineering/runbooks/restore.md.
"""
import logging
import uuid

from bson.errors import BSONError
from pymongo.errors import BulkWriteError, OperationFailure

from db import db
from tenant_data import RESTORE_PREFIX

logger = logging.getLogger("sipro.data_mgmt.swap")
_REFUSED = (BSONError, OverflowError, RecursionError, UnicodeError, OperationFailure)
_DUPLICATE = 11000


class RestoreFailed(RuntimeError):
    """Pengisian gagal setelah data lama mulai diganti. Pesannya untuk pemakai."""


def _old(rid: str, coll: str) -> str:
    return f"{RESTORE_PREFIX}{rid}_old_{coll}"


async def _drop(names: list) -> None:
    """Koleksi sementara yang gagal dibuang tidak boleh mengubah hasil restore."""
    for name in names:
        try:
            await db[name].drop()
        except Exception:  # noqa: BLE001
            logger.exception("restore: koleksi sementara %s gagal dibuang", name)


async def _check(rid: str, coll: str, docs: list) -> None:
    """Database sendiri yang menilai arsip: ukuran, kedalaman, dan tipe angka."""
    if not docs:
        return
    tmp = f"{RESTORE_PREFIX}{rid}_new_{coll}"
    try:
        await db[tmp].insert_many([dict(d) for d in docs])
    except _REFUSED as e:
        logger.warning("restore: arsip koleksi %s ditolak database: %.500s", coll, e)
        raise ValueError(f"Arsip tidak bisa dipulihkan: koleksi {coll} memuat dokumen yang ditolak database (angka "
                         "terlalu besar, karakter rusak, dokumen terlalu besar, atau bersarang terlalu dalam). Data tidak berubah.") from e
    finally:
        await _drop([tmp])


async def _fill(coll: str, docs: list) -> int:
    """Jumlah yang masuk. Kalah indeks unik hanya mengurangi jumlah (seperti dulu); penolakan lain dilempar."""
    if not docs:
        return 0
    try:
        await db[coll].insert_many([dict(d) for d in docs], ordered=False)
    except BulkWriteError as e:
        errors = e.details.get("writeErrors") or []
        if not errors or any(w.get("code") != _DUPLICATE for w in errors):
            raise
        return int(e.details.get("nInserted", 0))
    return len(docs)


async def _put_back(rid: str, coll: str, q: dict) -> None:
    await db[coll].delete_many(q)
    into = {"into": coll, "on": "_id", "whenMatched": "replace", "whenNotMatched": "insert"}
    await db[_old(rid, coll)].aggregate([{"$merge": into}], bypassDocumentValidation=True).to_list(None)


async def _undo(rid: str, touched: list) -> list:
    """Kembalikan koleksi yang sudah tersentuh; -> nama salinan yang gagal dikembalikan."""
    stuck = []
    for coll, q in touched:
        try:
            await _put_back(rid, coll, q)
        except Exception:  # noqa: BLE001 — koleksi lain tetap dicoba
            logger.exception("restore: koleksi %s gagal dikembalikan dari %s", coll, _old(rid, coll))
            stuck.append(_old(rid, coll))
    return stuck


async def replace_all(plan: list) -> dict:
    """plan: [(koleksi, filter milik org, dokumen arsip)] -> {koleksi: (dihapus, masuk, ditolak indeks unik)}.
    Semua koleksi berganti, atau tidak satu pun."""
    rid = uuid.uuid4().hex
    olds = [_old(rid, coll) for coll, _, _ in plan]
    try:
        for coll, _, docs in plan:
            await _check(rid, coll, docs)
        for coll, q, _ in plan:
            await db[coll].aggregate([{"$match": q}, {"$out": _old(rid, coll)}]).to_list(None)
    except BaseException:
        await _drop(olds)
        raise
    out, touched = {}, []
    try:
        for coll, q, docs in plan:
            touched.append((coll, q))
            deleted = (await db[coll].delete_many(q)).deleted_count
            inserted = await _fill(coll, docs)
            out[coll] = (deleted, inserted, len(docs) - inserted)
    except BaseException as e:  # termasuk pembatalan saat server dimatikan
        logger.exception("restore: gagal saat mengisi %s; mengembalikan data lama", touched[-1][0])
        stuck = await _undo(rid, touched)
        await _drop([n for n in olds if n not in stuck])
        if stuck:
            raise RestoreFailed("Restore gagal dan sebagian data lama belum bisa dikembalikan otomatis. Jangan ulangi "
                                f"restore. Salinannya aman di koleksi {', '.join(stuck)}; hubungi admin server.") from e
        if not isinstance(e, Exception):
            raise
        raise RestoreFailed("Restore gagal saat mengisi data. Semua data lama sudah dikembalikan.") from e
    await _drop(olds)
    return out
