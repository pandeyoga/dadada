"""Penjaga rujukan estate untuk alat data legacy (perubahan #8, R11).

Hapus tunggal, purge, restore `replace`, dan impor penuh `replace` ditolak (409 di router) bila akan
membuang data legacy yang masih dirujuk koleksi estate. Gagal-tertutup: bila daftar rujukan tak bisa
dibaca, penghapusan juga ditolak (`CHECK_FAILED`).

Hanya mengimpor stdlib, `db`, dan `estate.public_api`. `estate.public_api` diimpor malas di dalam
fungsi supaya legacy tetap bisa dimuat walau estate rusak (sama seperti `server.py`).
"""
from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from db import db

logger = logging.getLogger("sipro.estate_refs")

REF_COLLECTIONS = {"units": "unit", "customers": "customer", "projects": "project", "unit_handovers": "handover"}
CHECK_FAILED = "(pemeriksaan rujukan gagal)"
LABELS = {"project": "proyek", "unit": "unit", "customer": "pelanggan", "handover": "BAST"}
MAX_IDS = 50  # id per jenis yang dibawa EstateReferenced
MAX_SHOWN = 10  # id per jenis yang ditulis di pesan


class EstateReferenced(Exception):
    """Data legacy masih dirujuk estate. `refs`: jenis -> id terurut (maks 50 per jenis)."""

    def __init__(self, refs: Mapping[str, Iterable[str]]):
        full = {k: sorted({str(i) for i in v}) for k, v in refs.items()}
        full = {k: v for k, v in full.items() if v}
        self.refs: dict[str, list[str]] = {k: v[:MAX_IDS] for k, v in full.items()}
        self.totals: dict[str, int] = {k: len(v) for k, v in full.items()}
        super().__init__(message(self))


def _clean(ids: Iterable[Any]) -> set[str]:
    return {str(i) for i in ids if i not in (None, "")}


async def referenced(org: str, kind: str) -> set[str] | None:
    """Id legacy jenis `kind` yang dirujuk estate di `org`; None bila tak bisa dibaca (gagal-tertutup)."""
    try:
        from estate import public_api

        ids = await public_api.referenced_ids(kind, org)
        return None if ids is None else _clean(ids)
    except Exception:  # noqa: BLE001 — kontrak: galat apa pun = tidak diketahui = tolak
        logger.exception("estate_refs: rujukan %s org %s tak terbaca (gagal-tertutup)", kind, org)
        return None


async def _hits(org: str, kind: str, ids: Iterable[Any]) -> set[str]:
    wanted = _clean(ids)
    if not wanted:
        return set()
    refd = await referenced(org, kind)
    if refd is None:
        return {CHECK_FAILED}
    return wanted & refd


async def check_ids(org: str, kind: str, ids: Iterable[str]) -> None:
    """Tolak bila salah satu `ids` (yang akan dihapus) dirujuk estate. Daftar kosong = tak ada yang dicek."""
    hit = await _hits(org, kind, ids)
    if hit:
        raise EstateReferenced({kind: hit})


async def check_wipe(org: str, collection: str, keep_ids: Collection[str] = ()) -> None:
    """Koleksi `collection` milik org akan dikosongkan kecuali `keep_ids`: tolak bila ada rujukan tersisa."""
    kind = REF_COLLECTIONS.get(collection)
    if kind is None:
        return
    refd = await referenced(org, kind)
    if refd is None:
        raise EstateReferenced({kind: [CHECK_FAILED]})
    left = refd - _clean(keep_ids)
    if left:
        raise EstateReferenced({kind: left})


async def _ids(collection: str, q: Mapping[str, Any]) -> set[str]:
    return _clean([d.get("id") async for d in db[collection].find(dict(q), {"_id": 0, "id": 1})])


async def check_delete(org: str, *, projects: Iterable[str] = (), units: Iterable[str] = (),
                       customers: Iterable[str] = (), handover_filter: Mapping[str, Any] | None = None,
                       unit_filter: Mapping[str, Any] | None = None,
                       deal_filter: Mapping[str, Any] | None = None) -> None:
    """Hapus tunggal (dan cascade-nya): kumpulkan semua id yang ikut terhapus, cek keempat jenis, lempar sekali.

    Filter meniru cascade paksa legacy (`force_delete`): deal yang terhapus membawa BAST-nya (`deal_id`).
    - `unit_filter`: unit yang ikut terhapus, beserta BAST-nya (`unit_id`) dan deal di atas unit itu
      (`delete_deals_of(unit_id ∈ …)`) beserta BAST deal itu.
    - `deal_filter`: deal yang ikut terhapus (filter sama dengan `delete_deals_of`), beserta BAST-nya.
    - `handover_filter`: BAST yang ikut terhapus langsung.
    Pencarian id turunan ada di sini (bukan di router) supaya router tak menambah akses `db` (G1).
    """
    want = {"project": _clean(projects), "unit": _clean(units), "customer": _clean(customers), "handover": set()}
    dids: set[str] = set()
    if unit_filter is not None:
        uids = await _ids("units", {**unit_filter, "org_id": org})
        want["unit"] |= uids
        if uids:
            in_units = {"$in": sorted(uids)}
            want["handover"] |= await _ids("unit_handovers", {"unit_id": in_units, "org_id": org})
            dids |= await _ids("deals", {"unit_id": in_units, "org_id": org})
    if deal_filter is not None:
        dids |= await _ids("deals", {**deal_filter, "org_id": org})
    if dids:
        want["handover"] |= await _ids("unit_handovers", {"deal_id": {"$in": sorted(dids)}, "org_id": org})
    if handover_filter is not None:
        want["handover"] |= await _ids("unit_handovers", {**handover_filter, "org_id": org})
    found = {}
    for kind, ids in want.items():
        hit = await _hits(org, kind, ids)
        if hit:
            found[kind] = hit
    if found:
        raise EstateReferenced(found)


async def preview_refs(org: str, collections: Iterable[str]) -> dict[str, list[str]]:
    """Rujukan estate per jenis untuk koleksi yang akan dihapus (tampilan pratinjau). Tidak melempar."""
    out: dict[str, list[str]] = {}
    for coll in collections:
        kind = REF_COLLECTIONS.get(coll)
        if kind is None or kind in out:
            continue
        refd = await referenced(org, kind)
        if refd is None:
            out[kind] = [CHECK_FAILED]
        elif refd:
            out[kind] = sorted(refd)[:MAX_IDS]
    return out


def message(err: EstateReferenced) -> str:
    parts = []
    for kind in sorted(err.refs, key=lambda k: (list(LABELS).index(k) if k in LABELS else len(LABELS), k)):
        ids = err.refs[kind]
        shown = ids[:MAX_SHOWN]
        more = err.totals.get(kind, len(ids)) - len(shown)
        parts.append(f"{LABELS.get(kind, kind)}: {', '.join(shown)}" + (f" (+{more} lagi)" if more > 0 else ""))
    return ("Ditolak: data ini masih dipakai modul kawasan (estate) — " + "; ".join(parts)
            + ". Lepaskan rujukannya di modul kawasan dulu.")
