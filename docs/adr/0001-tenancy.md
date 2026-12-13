# 0001. Tenancy: `org_id`/`estate_id` otomatis lewat repository; 404 untuk milik orang lain

## Status

Diterima — 2026-12-12

## Konteks

- Satu kode melayani banyak org. Produksi satu org per instance, tetapi dev punya beberapa org (R3).
- Legacy menyaring `org_id` secara manual di setiap kueri. Satu filter yang terlupa membocorkan data.
- Aplikasi penghuni membuka data ke warga. Akses ke objek milik orang lain (BOLA) adalah risiko utama
  (R5 §4.2).
- PK-01 mewajibkan repository tenant dengan `org_id` otomatis untuk semua kode baru. DD-07: otorisasi
  dievaluasi dari DB setiap permintaan.

## Keputusan

- Kode baru membaca dan menulis hanya lewat `platform_data.repo.scoped(spec, ctx)`, dengan
  `Ctx(org_id, actor, estate_id=None)`.
- Repo menambah `org_id` ke setiap baca dan tulis, dan `estate_id` untuk koleksi `estate_scoped`. Konteks
  kosong ditolak `ScopeError`.
- Scope datang dari identitas atau path, tidak pernah dari body. Model memakai `extra="forbid"`.
- `get(id)` di luar scope mengembalikan `None`. Rute menjawab **404**, bukan 403.
- Indeks diawali `("org_id", 1)`. Pengecualian hanya TTL satu field dan indeks `global_scope=True`
  (`dedup_key` outbox dan indeks klaim dispatcher).
- "Owner/admin org" = `rbac.has_role(user, "owner")` dengan peran di luar `PLATFORM_ROLES` (R4).
- Aktor transisi diambil dari `repo.ctx`, bukan parameter terpisah (R21).
- Setiap rute estate mendeklarasikan `x-authz`, dan `x-scope: "estate"` bila path membawa `{eid}`.

## Akibat

- Lupa filter org tidak mungkin terjadi lewat repo. Jalan pintas ke koleksi mentah ditolak G5, dan router
  yang menyentuh `db` ditolak G1.
- 404 menyamarkan keberadaan data milik org lain.
- `find` dibatasi 100 dokumen. Daftar panjang wajib memakai kursor (spec §5.5).
- Koleksi dengan indeks `global_scope` tetap wajib menyaring `org_id` di kueri bisnisnya.
- F1 hanya mengenal `x-authz` `public` dan `org_owner`. Peran baru (warga, satpam, mitra) wajib membawa probe
  walker baru untuk G10.

## Gerbang

- G10: `backend/tests_estate/test_g10_cross_tenant.py` (route walker lintas org).
- G5 (akses koleksi lewat registry) dan G1 (router tanpa `db`).
- `backend/tests_estate/test_pd_repo.py`: `test_get_and_find_never_cross_org`, `test_never_cross_estate`,
  `test_scope_required`.
- `schema.register` menolak indeks tanpa awalan `org_id`.
