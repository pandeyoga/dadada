# 0012. Alat data legacy (backup/restore/impor/ekspor/purge/force-delete) mengecualikan koleksi estate; `is_referenced` menolak hapus (DD-27)

## Status

Diterima — 2026-12-12

## Konteks

- Legacy punya alat data di dalam aplikasi (P0 D8): backup JSON, snapshot, restore `replace`/`merge`, impor
  xlsx, impor/ekspor "Semua Data", purge massal, dan hapus paksa (force-delete).
- Tanpa pengecualian, restore `replace` legacy bisa menimpa data estate, dan purge proyek bisa memutus
  `estates.project_id`. Ledger dan rumah tangga lalu menggantung.
- DD-27 dan spec §5.4 #8 menetapkan:
  - alat data mengecualikan `estate.public_api.owned_collections()`, ditambah awalan `estate_*`/`pd_*`
    sebagai pengaman;
  - purge dan `backend/force_delete.py` menolak 409 untuk `units`/`customers`/`projects`/`unit_handovers` yang
    dirujuk estate;
  - purge massal ditolak seluruhnya bila satu rekaman saja dirujuk, dan pratinjau purge menampilkannya.
- Daftar berkas di spec §5.4 #8 (`B/` = `backend/`) adalah `B/data_mgmt_backup.py`, `B/data_mgmt_full_*`, `B/data_mgmt_import.py`,
  `B/data_mgmt_purge.py`, dan `B/force_delete.py`. Implementasi (Task 14) menyimpang dari daftar itu; deviasinya
  dicatat di bagian Akibat. Maksud spec tetap terjaga: tidak ada rujukan estate yang menggantung, dan
  purge/force-delete atas data yang dirujuk menjawab 409.

## Keputusan

**Daftar tertutup perubahan legacy #8** (persis yang dikerjakan Task 14):

- Helper:
  - `backend/estate_refs.py` (baru);
  - `backend/tenant_data.py`.
- Alat data:
  - `backend/data_mgmt_full_schema.py`;
  - `backend/data_mgmt_full_session.py`;
  - `backend/data_mgmt_purge.py`;
  - `backend/data_mgmt_backup.py`.
- Router:
  - `backend/routers/data_mgmt_router.py`;
  - `backend/routers/data_mgmt_full_router.py`;
  - `backend/routers/customers_router.py`;
  - `backend/routers/projects_router.py`;
  - `backend/routers/deals_router.py`;
  - `backend/routers/leads_router.py`.

Aturan:
1. **Pengecualian koleksi** (R12). `tenant_data` mengecualikan awalan `estate_`/`pd_` dan
   `owned_collections()`. Bila panggilan itu gagal, dipakai `_ESTATE_FALLBACK` statis. Berlaku untuk backup,
   snapshot, restore, dan daftar ekspor/impor penuh.
2. **Rujukan** (R11). `CollectionSpec.legacy_refs = {kind: field}`, kind ∈ `unit`/`customer`/`project`/`handover`.
   `estates` merujuk `project` lewat `project_id`. `public_api.referenced_ids(kind, org_id)` dan
   `is_referenced(kind, id, *, org_id)` gagal-tertutup: galat → `None` / `True`, dan penghapusan ditolak.
3. **Helper `estate_refs`**: `check_ids`, `check_wipe`, `check_delete`, `preview_refs`, galat `EstateReferenced`,
   dan `message`. Router memetakan `EstateReferenced` ke `HTTPException(status_code=409,
   detail=estate_refs.message(e))`.
4. **Purge** ditolak utuh bila satu rekaman saja dirujuk. Pratinjau `GET /api/data-mgmt/purge/preview` menambah
   `estate_refs` (per jenis) dan `blocked`.
5. **Restore dan impor penuh mode `replace`** ditolak 409 bila akan membuang baris yang dirujuk estate.
6. **Hapus tunggal** proyek, unit, pelanggan, deal, dan lead (termasuk cascade-nya ke BAST) diperiksa sebelum
   cabang `force`. Otorisasi tetap lebih dulu (403/400 sebelum 409).
7. Purge oleh aktor `system:start_empty` melewati cek rujukan (R11): DB yang baru di-seed tidak mungkin berisi
   data estate.
8. Importir `estate.public_api` tetap dibatasi R25/G3: `server.py`, `tenant_data.py`, `estate_refs.py`.
   `estate_refs` mengimpornya secara malas, di dalam fungsi.

## Akibat

Deviasi dari spec §5.4 #8 dan DD-27:
- **Lebih ketat:** hapus **non-force** atas baris yang dirujuk estate juga ditolak 409, bukan hanya purge dan
  force-delete.
- `backend/force_delete.py` **tidak diubah**. Router memeriksa rujukan (`estate_refs.check_delete`) sebelum
  memanggilnya.
- `backend/data_mgmt_import.py` **tidak diubah**. Ia hanya meng-*upsert* koleksi `ENTITIES` legacy. Hal itu
  dijaga `test_static_tool_lists_disjoint_from_estate`.
- Berkas di luar daftar §5.4 #8 (`tenant_data.py`, `estate_refs.py`, dan enam router di atas) adalah bagian dari
  daftar tertutup ini. Perubahan legacy lain untuk alat data butuh ADR baru.

Celah yang diketahui (belum ditangani):
- **Frontend legacy belum menampilkan respons rujukan estate.** `frontend/src/components/datamgmt/PurgePanel.js`
  tidak merender `estate_refs` maupun `blocked` dari pratinjau purge. Respons 409 hanya terlihat sebagai pesan
  `detail` di tempat UI sudah menampilkan galat (mis. toast di
  `frontend/src/components/patterns/DeleteEntityButton.js`). Pemeriksaan "bisa dihapus" (`can_delete` dari
  router pelanggan/deal/lead) tidak tahu rujukan estate.
- Respons 409 memakai bentuk legacy `{"detail": "<pesan>"}`, bukan `problem+json`, dan tidak membawa kode mesin.
- Restore `replace` legacy tetap hapus-lalu-sisip tanpa transaksi (perilaku lama).

Lainnya:
- Data estate hanya dibackup lewat `mongodump --oplog` (`deploy/backup.sh`, spec §9.4). Runbook:
  `docs/engineering/runbooks/restore.md`.

## Gerbang

- G20 (`backend/tests_estate/test_g20_legacy_tools.py`), antara lain:
  - `test_static_tool_lists_disjoint_from_estate`, `test_dump_and_full_list_exclude_estate`;
  - `test_restore_ignores_estate_collections`, `test_restore_replace_refuses_to_drop_referenced`;
  - `test_purge_rejected_whole_when_project_referenced`, `test_start_empty_purge_survives_ref_check_failure`;
  - `test_delete_project_referenced_409_even_with_force`, `test_single_deletes_blocked_for_unit_customer_handover`;
  - `test_full_import_replace_refuses_to_drop_referenced`, `test_ref_check_failure_blocks_delete`;
  - `test_fallback_covers_unprefixed_owned` (isi `_ESTATE_FALLBACK`).
- G3 (`scripts/gates/g03_legacy_touch_estate.py`): importir `estate.public_api` tertutup.
- `backend/tests_estate_standalone/test_standalone_boot.py::test_legacy_data_tools_work`: alat data tetap jalan
  tanpa replica set.
