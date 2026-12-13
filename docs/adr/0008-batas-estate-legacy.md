# 0008. Batas estate–legacy: adapter, daftar izin, daftar tertutup perubahan

## Status

Diterima — 2026-12-12

## Konteks

- PK-02: login, unit, BAST, dan pelanggan dipakai ulang lewat adapter sempit, dalam satu deploy. Gerbang
  otomatis melarang modul baru menyentuh kode atau koleksi legacy secara langsung.
- Legacy punya ratusan titik akses `db` langsung di router. Estate tidak boleh menambah pola itu.
- Legacy juga tidak boleh tergantung pada internal estate. Bila estate rusak, legacy tetap jalan.

## Keputusan

- Lapisan (spec §5.1): router `estate/api/*_v1.py` → `estate/<konteks>/service.py` → `platform_data` dan
  `estate/adapters`.
- Batas impor (G2):
  - `platform_data` tidak pernah mengimpor `estate` atau legacy, kecuali `db` (malas, hanya di `collections.py`).
  - `estate` di luar `adapters/` hanya mengimpor stdlib, fastapi/starlette/pydantic/apscheduler,
    `platform_data.*`, dan `estate.*`.
- Adapter (`backend/estate/adapters/`) adalah satu-satunya jalan ke legacy. Impor modul dan nama koleksinya
  harus tercantum di `adapters/ALLOWLIST` (G19). F1: `staff_auth` (`security`, `rbac`) dan `units` (`db`,
  koleksi `projects`).
- Router tidak mengimpor atau memakai `db`/motor/koleksi (G1).
- Legacy hanya mengimpor `estate.public_api`, dan hanya dari `backend/server.py`, `backend/tenant_data.py`,
  `backend/estate_refs.py` (R25, G3). Importir baru butuh ADR.
- Permukaan `public_api` di F1 (R1): `register(app)`, `startup()`, `register_jobs(scheduler)`, `ready()`,
  `owned_collections()`, `is_referenced(kind, id, *, org_id)`, `referenced_ids(kind, org_id)`. Semua
  menangkap galatnya sendiri. Satu-satunya pengecualian adalah kontrak gagal-tertutup rujukan
  (`is_referenced` → `True`, `referenced_ids` → `None`). `record_handover_event` milik F2 (perubahan #2).
- Daftar tertutup perubahan legacy = spec §5.4 (8 butir). Perubahan di luar daftar itu butuh ADR baru. F1
  mengerjakan #1 (`server.py`: `startup`, `register_jobs`, `register` dalam `try`), #6 (berkas deploy,
  ADR 0002), dan #8 (alat data, ADR 0012). Butir lain menyusul di fasenya.
- Galat estate: `application/problem+json` (`estate/api/errors.py`). Validasi pydantic di rute estate tetap
  400 lewat handler global `server.py` (R22).

## Akibat

- Estate tidak pernah menulis koleksi legacy. Bila suatu fitur perlu menulis legacy (mis. `portal_users` saat
  undangan, DD-29), adapter dan `ALLOWLIST` diubah lewat ADR dan ulasan penjaga data.
- Kegagalan memuat estate dicatat di log legacy; aplikasi legacy tetap melayani.
- `ALLOWLIST`, `public_api.py`, dan `adapters/` dijaga penjaga data (`.github/CODEOWNERS`).

## Gerbang

- G1, G2, G3, G19 (`scripts/gates/`).
- `backend/tests_estate/test_estate_boot.py`: `test_server_hooks_are_guarded`, `test_register_survives_bad_router`,
  `test_public_api_never_raises`, `test_problem_response_shape`.
