# Tenancy dan otorisasi

ADR 0001 (tenancy) dan ADR 0010 (auth aplikasi penghuni). Gerbang: G10, G1, G5.

## Tenancy

- Setiap dokumen estate membawa `org_id`. Koleksi berscope kawasan juga membawa `estate_id`.
- Scope selalu datang dari identitas atau path, tidak pernah dari body. Model memakai `extra="forbid"`,
  jadi body yang membawa `org_id` ditolak.
- Akses hanya lewat `repo.scoped(spec, ctx)`. Repo menambah `org_id` (dan `estate_id`) ke setiap
  find/update secara otomatis. Lihat `data-layer.md`.
- `get(id)` di luar scope mengembalikan `None`. Router menjawab **404**, bukan 403. Penyerang tidak bisa
  membedakan "tidak ada" dan "milik orang lain".
- Indeks diawali `("org_id", 1)`. Pengecualian hanya TTL satu field dan `global_scope=True`
  (`dedup_key` outbox dan indeks klaim dispatcher).
- `pd_instance_flags` disimpan per org (`id = org_id`, R3). Produksi satu org per instance; dev punya
  beberapa org.

## Identitas di F1

F1 hanya punya identitas staf legacy, lewat adapter `backend/estate/adapters/staff_auth.py`:

| Fungsi | Isi |
|---|---|
| `current_staff(request)` | Sesi staf legacy (`security.get_current_user`). Header `Authorization: Bearer` atau cookie `access_token`. Galat sesi 401/403 diteruskan apa adanya |
| `has_org_role(user, "owner"/"admin")` | R4: `rbac.has_role(user, "owner")` dan peran bukan `PLATFORM_ROLES`. `admin` diperlakukan sama dengan owner |
| `ctx_of(user)` | `Ctx(org_id, actor=ActorRef(type="staff", id=user_id))` |
| `audit(user, action, resource, entity_id, meta)` | Tulis `audit_logs` legacy lewat `rbac.audit_log` |

Dependensi rute (`backend/estate/api/deps.py`):
- `require_org_owner`: 403 `forbidden` bila bukan owner org.
- `gate(write=True|False, require_enabled=True)`: urutan R7. Rute baca hanya diperiksa `estate_disabled`.
  Rute tulis: `replica_set_required` → `estate_not_ready` → `estate_disabled`. Rute *enable* memakai
  `require_enabled=False`.
- `require_idempotency(route)`: baca header `Idempotency-Key` dan hash body. Lihat
  `outbox-and-idempotency.md`.

Identitas warga, satpam, perangkat gerbang, dan mitra (spec §5.7) belum dibangun. Itu bagian F2 ke atas
(ADR 0010).

## Deklarasi rute: `openapi_extra`

Setiap rute estate wajib mendeklarasikan:
- `x-authz`: siapa yang boleh. Nilai yang dikenal F1: `public`, `org_owner`
  (`platform_data/testing/contracts.py`, `KNOWN_AUTHZ`). F2 menambah peran baru beserta probe walker-nya.
- `x-money`: `true` untuk rute uang (G9).
- `x-scope: "estate"`: path membawa `{eid}`. Walker G10 lalu menguji akses lintas org.

## CSRF (ADR 0014)

- `estate.public_api.register` memasang `estate.api.deps.require_same_origin` di semua router estate. Router
  baru tidak perlu menambahkannya sendiri.
- Semua metode kecuali `GET`/`HEAD`/`OPTIONS` ditolak `403 cross_origin_rejected` bila `Origin` (atau
  `Referer`) menunjuk situs lain. Lolos: tanpa `Origin`/`Referer` (curl, skrip) selama `Sec-Fetch-Site`
  tidak lintas situs, origin `https://<Host>` (`http://<Host>` hanya bila `COOKIE_SECURE` mati), atau origin
  terdaftar di `CORS_ORIGINS`/`ESTATE_TRUSTED_ORIGINS`. `*` dan `null` tidak pernah dipercaya.
- Dev dengan frontend di port lain: setel `CORS_ORIGINS=http://localhost:3000` (atau
  `ESTATE_TRUSTED_ORIGINS`), kalau tidak tulis estate dari peramban ditolak.
- Uji: `backend/tests_estate/test_estate_csrf.py` menelusuri semua rute tulis estate.

## G10: uji lintas tenant otomatis

`tests_estate/test_g10_cross_tenant.py` memakai *route walker* (`platform_data/testing/route_walker.py`).
- Setiap rute di `public_api.ROUTE_PREFIXES` wajib punya `x-authz` yang dikenal.
- Untuk `org_owner`: staf biasa org A → 403. Owner org B ke kawasan org A (`x-scope: estate`) → 404.
- `x-authz` baru tanpa probe walker membuat uji gagal dengan pesan "tambahkan probe walker".

Uji per endpoint tetap wajib: BOLA rumah tangga lain → 404, dan DTO tidak membocorkan field terlarang
(spec §10.8).

## DTO keluar

- Model keluar terpisah per audiens. Contoh: `EstateOut` di `backend/estate/api/manager_v1.py`.
- Tidak ada `_id`, hash, atau field `*_enc` di respons.
- Model keluar juga `ConfigDict(extra="forbid", strict=True)`.
