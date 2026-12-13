# 0007. Skema dulu: `CollectionSpec` → validator, indeks, snapshot

## Status

Diterima — 2026-12-12

## Konteks

- Koleksi legacy tanpa skema. Field liar, tipe campur, dan indeks yang hilang baru ketahuan di produksi
  (audit skema 2026-12).
- PK-01: model skema yang sekaligus menghasilkan validator `$jsonSchema`, dan registry indeks wajib.
- Perubahan skema harus terlihat dan diulas, bukan terjadi diam-diam.

## Keputusan

- Setiap koleksi kode baru dideklarasikan dengan `platform_data.schema.CollectionSpec` dan
  `register(...)`. Koleksi tanpa spec tidak bisa diakses repo.
- Model pydantic wajib `ConfigDict(extra="forbid", strict=True)`. Validator `$jsonSchema` diturunkan dari model
  (`additionalProperties: false`, `validationLevel: strict`, `validationAction: error`).
- `register` menolak spec tanpa indeks `unique=True, business_key=True`, indeks tanpa awalan `("org_id", 1)`
  (kecuali TTL satu field dan `global_scope`), status non-`Literal`, `patchable`/`legacy_refs` yang salah, dan
  field dasar milik repo di model.
- Koleksi platform berawalan `pd_` (DD-01).
- Registry eksplisit (R10): `SPEC_MODULES` di `platform_data/registry.py` (hanya `platform_data.*`) dan di
  `backend/estate/spec_modules.py` (hanya literal). `estate.public_api` memuat modul estate, jadi
  `platform_data` tidak pernah bergantung pada `estate`.
- Pemasangan skema (R5): `indexes.install_all` saat startup, apa pun topologinya. Galat dicatat, startup jalan
  terus. `indexes.verify` melaporkan penyimpangan ke kesiapan.
- Mengubah opsi indeks wajib memakai nama indeks baru. Benturan nama menjadi masalah kesiapan, bukan *drop*
  otomatis (R5).
- Setiap paket konteks punya satu `design_card.md`; setiap koleksi punya bagian dengan tujuh subjudul tetap (R9).
- Snapshot: `quality/schema-snapshot.json` (G16) dan `quality/openapi-estate.json` (G17, dari `app.openapi()`;
  R19). Setiap beda membuat uji gagal, kecuali dijalankan dengan `UPDATE_SNAPSHOTS=1`. Perubahan yang memutus
  kompatibilitas pada path `/vN` tetap gagal, kecuali `OPENAPI_ALLOW_BREAKING=<alasan>`.

## Akibat

- Koleksi baru selalu melewati urutan: kartu desain → spec → indeks → uji wajib → snapshot → ulasan penjaga
  data (AGENTS.md bagian 3 dan 6).
- Penyimpangan skema di server terlihat di `/api/estate/ready` (`validator_*`, `index_*`) dan memblokir tulis
  estate, tetapi tidak pernah memblokir legacy.
- Pemeriksaan tipe klien live terhadap OpenAPI menyusul di F2, karena klien live belum ada (R19).

## Gerbang

- G5 (`scripts/gates/g05_collection_registry.py`): koleksi hanya lewat registry; `CollectionSpec(` hanya di modul
  spec terdaftar.
- G16 (`backend/tests_estate/test_g16_schema_snapshot.py`) dan G17 (`test_g17_openapi_snapshot.py`,
  `test_pd_openapi_diff.py`).
- G18 (`scripts/gates/g18_design_card.py`): kartu desain lengkap.
- `backend/tests_estate/test_pd_schema.py` dan `test_pd_install.py`.
