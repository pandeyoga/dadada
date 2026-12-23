"""Restore mode ganti (ADR 0017): data lama tidak hilang bila arsip ditolak atau pengisian gagal di tengah."""
import json
import secrets

import pytest
import pytest_asyncio

import data_mgmt_backup as bk
import data_mgmt_swap as swap
import tenant_data as td
from db import db, ORG_ID

A, B = "uji_ganti_a", "uji_ganti_b"
LAIN = "org-uji-lain"


def arsip(**data):
    return {"meta": {"format": bk.FORMAT, "version": bk.VERSION, "org_id": ORG_ID}, "data": data}


def bersarang(n: int) -> dict:
    d = {}
    for _ in range(n):
        d = {"a": d}
    return d


async def ganti(payload):
    return await bk.restore(payload, ORG_ID, "uji", "replace", {})


async def isi(coll):
    return await db[coll].find({}).sort("_id", 1).to_list(None)


async def sementara():
    return [n for n in await db.list_collection_names() if n.startswith(td.RESTORE_PREFIX)]


@pytest_asyncio.fixture
async def lama():
    """Dua koleksi berisi data lama (org uji + org lain). Koleksi B punya validator yang menolak `tolak: true`."""
    for c in (A, B):
        await db[c].drop()
    await db.create_collection(B, validator={"tolak": {"$ne": True}})
    await db[A].create_index([("org_id", 1), ("kode", 1)], unique=True)
    for c in (A, B):
        await db[c].insert_many([{"id": f"{c}-{i}", "org_id": ORG_ID, "kode": i, "nilai": i / 3} for i in range(3)]
                                + [{"id": f"{c}-lain", "org_id": LAIN, "kode": 0}])
    yield {c: await isi(c) for c in (A, B)}
    for c in (A, B, *await sementara()):
        await db[c].drop()
    async for rec in db.data_backups.find({}):
        bk.backup_dir(rec["org_id"]).joinpath(rec["filename"]).unlink(missing_ok=True)
    await db.data_backups.delete_many({})


async def test_success_replaces_only_own_org_and_leaves_no_temp(lama):
    rep = await ganti(arsip(**{A: [{"id": "baru", "org_id": ORG_ID, "kode": 9}], B: []}))
    assert [d["id"] for d in await isi(A)] == [f"{A}-lain", "baru"]
    assert [d["id"] for d in await isi(B)] == [f"{B}-lain"]
    assert (rep["collections"][A]["deleted"], rep["collections"][A]["inserted"]) == (3, 1)
    assert await sementara() == []


@pytest.mark.parametrize("nilai", [2**70, bersarang(200), "\ud800"],
                         ids=["angka di atas int64", "bersarang terlalu dalam", "karakter rusak"])
@pytest.mark.parametrize("koleksi", [A, B])
async def test_archive_the_database_refuses_changes_nothing(lama, koleksi, nilai):
    data = {A: [{"id": "baru", "kode": 1}], B: [{"id": "baru", "kode": 1}]}
    data[koleksi].append({"id": "rusak", "kode": 2, "v": nilai})
    with pytest.raises(ValueError, match=f"{koleksi}.*Data tidak berubah"):
        await ganti(arsip(**data))
    assert {c: await isi(c) for c in (A, B)} == lama
    assert await sementara() == []


async def test_failure_in_second_collection_brings_everything_back(lama):
    """Validator B menolak saat mengisi, sesudah koleksi A selesai diganti."""
    with pytest.raises(swap.RestoreFailed, match="[Dd]ata lama sudah dikembalikan"):
        await ganti(arsip(**{A: [{"id": "baru", "kode": 1}], B: [{"id": "b", "kode": 1, "tolak": True}]}))
    assert {c: await isi(c) for c in (A, B)} == lama   # termasuk _id
    assert await sementara() == []


async def test_secrets_survive_a_failed_restore(lama):
    """Arsip dan snapshot tidak memuat rahasia; salinan lama harus memuatnya."""
    rahasia = secrets.token_hex(8)
    await db.channel_accounts.insert_one({"id": "ch-ganti", "org_id": ORG_ID, "code": "uji_ganti", "token_enc": rahasia})
    sebelum = await db.channel_accounts.find({}).sort("_id", 1).to_list(None)
    try:
        with pytest.raises(swap.RestoreFailed):
            await ganti(arsip(**{"channel_accounts": [], B: [{"id": "b", "kode": 1, "tolak": True}]}))
        assert await db.channel_accounts.find({}).sort("_id", 1).to_list(None) == sebelum
    finally:
        await db.channel_accounts.delete_many({"id": "ch-ganti"})


async def test_unique_duplicates_are_still_only_a_warning(lama):
    rep = await ganti(arsip(**{A: [{"id": "x", "kode": 1}, {"id": "y", "kode": 1}]}))
    assert rep["collections"][A]["inserted"] == 1
    assert rep["collections"]["_warnings"] == [f"{A}: 1 dokumen ditolak indeks unik."]


async def test_only_the_copy_that_could_not_be_put_back_is_kept(lama, monkeypatch):
    asli = swap._put_back

    async def putus_di_a(rid, coll, q):
        if coll == A:
            raise ConnectionError("putus")
        await asli(rid, coll, q)
    monkeypatch.setattr(swap, "_put_back", putus_di_a)
    with pytest.raises(swap.RestoreFailed, match="belum bisa dikembalikan") as e:
        await ganti(arsip(**{A: [{"id": "baru", "kode": 1}], B: [{"id": "b", "kode": 1, "tolak": True}]}))
    [sisa] = await sementara()
    assert sisa.endswith(f"_old_{A}") and sisa in str(e.value)
    assert await isi(sisa) == [d for d in lama[A] if d["org_id"] == ORG_ID]
    assert await isi(B) == lama[B]


async def test_temp_collections_never_enter_backup_or_restore(lama):
    nama = f"{td.RESTORE_PREFIX}abc_old_leads"
    assert not td.is_tenant_collection(nama)
    await db[nama].insert_one({"id": "1", "org_id": ORG_ID})
    assert nama not in (await bk.dump_org(ORG_ID, "uji"))["data"]


async def test_route_explains_both_failures(client, login, auth, lama):
    h = auth(await login("owner@sipro.co.id"))

    async def kirim(payload):
        return await client.post("/api/data-mgmt/restore", headers=h, data={"mode": "replace", "confirm": "RESTORE"},
                                 files={"file": ("b.json", json.dumps(payload).encode(), "application/json")})
    r = await kirim(arsip(**{A: [{"id": "rusak", "v": 2**70}]}))
    assert r.status_code == 400 and "Data tidak berubah" in r.json()["detail"]
    r = await kirim(arsip(**{B: [{"id": "b", "tolak": True}]}))
    assert r.status_code == 500 and "data lama sudah dikembalikan" in r.json()["detail"]
    assert {c: await isi(c) for c in (A, B)} == lama
