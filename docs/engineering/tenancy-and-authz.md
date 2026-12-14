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

## Identitas staf

Staf memakai sesi legacy, lewat adapter `backend/estate/adapters/staff_auth.py`:

| Fungsi | Isi |
|---|---|
| `current_staff(request)` | Sesi staf legacy (`security.get_current_user`). Header `Authorization: Bearer` atau cookie `access_token`. Galat sesi 401/403 diteruskan apa adanya |
| `has_org_role(user, "owner"/"admin")` | R4: `rbac.has_role(user, "owner")` dan peran bukan `PLATFORM_ROLES`. `admin` diperlakukan sama dengan owner |
| `ctx_of(user)` | `Ctx(org_id, actor=ActorRef(type="staff", id=user_id))` |
| `audit(user, action, resource, entity_id, meta)` | Tulis `audit_logs` legacy lewat `rbac.audit_log` |

Dependensi rute staf (`backend/estate/api/deps.py`):
- `require_org_owner`: 403 `forbidden` bila bukan owner org.
- `gate(write=True|False, require_enabled=True)`: urutan R7. Rute baca hanya diperiksa `estate_disabled`.
  Rute tulis: `replica_set_required` → `estate_not_ready` → `estate_disabled`. Rute *enable* memakai
  `require_enabled=False`.
- `owned_estate`, `owned_operator`: gerbang kesiapan dulu (503), lalu owner org dan `{eid}`/`{oid}` milik org.
  Org lain atau tidak ada → 404.
- `require_estate_role(*roles, write=...)` (path `{eid}`) dan `require_household_staff(*roles, write=...)`
  (path `/households/{hid}`, kawasan dicari dari rumah tangganya). Urutan: gerbang kesiapan (503), lalu
  kawasan atau rumah tangga org ini (404), lalu peran kawasan (403).
- R10: owner org lolos semua cek peran kawasan. Staf lain butuh penugasan `estate_staff_assignments` yang
  `active`, berlaku hari ini di zona kawasan (`valid_from ≤ hari ini ≤ valid_until`), dengan irisan peran.
  Rute pengelola rumah tangga F2 meminta `pengelola_admin`.
- R10: `PUT /estates/{eid}/staff` hanya untuk owner org. Pengelola tidak bisa memberi peran ke dirinya
  sendiri, dan bootstrap kawasan baru selalu dimulai owner org.
- `require_idempotency(route)`: baca header `Idempotency-Key` dan hash body. Lihat
  `outbox-and-idempotency.md`.

## Identitas warga (F2)

ADR 0010, spec §5.7 dan §8.3. Org login warga adalah org instance (`db.ORG_ID`, R3). Token membawa
`org_id`, jadi rute warga membaca org dari token, bukan dari body.

Login (`backend/estate/api/resident_auth_v1.py`, lewat adapter `estate/adapters/identity.py`, ADR 0015):
- `POST /auth/otp/request`: jawaban sama untuk nomor terdaftar dan tidak terdaftar (`masked` hanya
  memantulkan nomor yang dikirim). Pengiriman WA berjalan setelah respons.
  Login hanya untuk `portal_users` aktif yang sudah ada (`portal_otp.find_login`, tanpa provisi dari
  `customers`/`leads`). Identitas lahir dari undangan (DD-29, R6).
- `POST /auth/otp/verify`: OTP WA **atau** kode staf `purpose=login`. Berhasil → perangkat `app_devices`
  (satu perangkat aktif per login dan `device_id`; login ulang memutar refresh dan menghapus *step-up*),
  token akses, dan cookie refresh.
- Token akses: JWT HS256 bertipe `resident_app`, 900 detik, klaim `sub` (portal user), `org_id`, `did`
  (dokumen perangkat). Kunci env `APP_TOKEN_SECRET` (≥ 32 karakter, tanpa nilai bawaan; R4). Kunci hilang
  atau terlalu pendek → 503 `config_missing`, diperiksa sebelum kode dipakai. Dekode ketat di
  `estate/identity/tokens.py` (header kanonik, HMAC atas segmen mentah, `exp` wajib).
- Refresh (R9): token opak `<device_doc_id>.<rahasia urlsafe 32 byte>` di cookie `rdg_refresh`
  (`HttpOnly`, `SameSite=Strict`, `Path=/api/resident/v1/auth`, `Secure` bila `COOKIE_SECURE=true`,
  `Max-Age` 30 hari). Yang disimpan hanya sha256 hex di `app_devices.refresh_hash`.
  - Setiap refresh memutar rahasia lewat CAS `version`.
  - Hash tidak cocok atau kalah CAS = pakai ulang. Perangkat dicabut (`revoked_by="refresh_reuse"`) dan
    cookie dihapus. Klien jujur yang berbalapan ikut terkena, jadi klien wajib *single-flight*, juga
    antartab (klien live: kunci Web Locks `rdg-refresh`, `services/live/http.js`).
  - Perangkat tidak aktif 30 hari kedaluwarsa (`idle_expires_at`).
- `POST /auth/logout` mencabut perangkat milik cookie. `DELETE /me/devices/{did}` mencabut perangkat sendiri
  (perangkat login lain → 404).

Dependensi rute warga (`backend/estate/api/deps_resident.py`):
- `require_resident`: hanya header `Authorization: Bearer` (bukan cookie atau query). Otorisasi dibaca dari
  DB setiap permintaan (DD-07): perangkat `active`, milik `sub`, `idle_expires_at > now`, dan login portal
  masih aktif. Gagal apa pun → 401 `unauthenticated` dengan `WWW-Authenticate: Bearer`. Perangkat yang
  dicabut langsung mematikan token akses yang belum kedaluwarsa.
- `resident_gate(write=...)`: sesi dulu, lalu gerbang kesiapan org token (503). `public_gate(write=...)`:
  gerbang kesiapan org instance untuk rute `public`.
- `require_member(permission=None, *, write=False, step_up=False)` untuk path `{hid}`. Urutan:
  1. sesi (401) dan kesiapan org (503);
  2. rumah tangga org ini yang belum `ended`, dengan keanggotaan `active` login ini yang berlaku hari ini di
     zona kawasan. Selain itu 404, jadi rumah tangga lain dan org lain tidak dibedakan;
  3. `permission` harus ada di `roles.effective_permissions(member, bill_to.type)`, yaitu
     `member.permissions` ∩ batas peran (`roles.role_bounds`). Selain itu 403;
  4. *step-up* bila diminta (403 `step_up_required`).
- Izin dievaluasi per `hid`. Orang yang sama bisa pemilik di rumah A dan penyewa di rumah B; izin di A
  tidak berlaku di B.
- `require_resident_idempotency(route)`: seperti `require_idempotency`, dengan aktor
  `resident:<portal_user_id>`. Path ikut di hash.

*Step-up* (DD-05, DD-31):
- `POST /auth/step-up/request` mengirim OTP `purpose=step_up`. OTP master tidak pernah memenuhi `step_up`.
- `POST /auth/step-up/verify` menerima OTP itu atau kode staf `purpose=step_up`, lalu mengisi
  `app_devices.step_up_at`. Berlaku 300 detik di perangkat itu saja (`require_step_up`).
- Kode staf (`POST /manager/v1/households/{hid}/members/{mid}/login-code`): 8 digit, 10 menit. Kode
  `step_up` wajib alasan ≥ 10 karakter. Respons memuat kode sekali saja (R16): catatan idempotensinya
  tanpa `code`, dan putar ulang menjawab `replayed: true` tanpa kode. Setiap penerbitan dicatat di
  `access_audit_logs`.
- Kode staf yang dipakai untuk *step-up* menerbitkan `step_up.staff_code_used`. Handler-nya memberi
  notifikasi in-app ke setiap pemilik (`owner`/`co_owner` aktif yang punya login) di rumah tangga
  tempat warga itu anggota aktif.
- Rute yang wajib *step-up* di F2: undang, ubah, dan cabut anggota (`members.manage`). Kontak darurat
  hanya butuh `members.manage`.

Peran dan izin anggota (`backend/estate/identity/roles.py`, spec R5 §4.1): izin `bills.view`, `bills.pay`,
`members.manage`, `guests.invite`, `sos.send`. Batas per peran bergantung pada `resides` dan `bill_to.type`.
Pemilik mengelola semua peran kecuali `owner`; ketua penyewa mengelola anggota penyewa dan ART. Izin
tersimpan di luar batas peran tidak berlaku.

## Deklarasi rute: `openapi_extra`

Setiap rute estate wajib mendeklarasikan ketiga penanda secara eksplisit (R14). Penanda hilang adalah
pelanggaran (`platform_data/testing/contracts.py`, `marker_violations` dan `money_violations`).
- `x-authz` ∈ `public`, `org_owner`, `estate_admin`, `resident`, `household_member`, `device_cookie`
  (`KNOWN_AUTHZ`). Arti tiap label ada di tabel rute `AGENTS.md` bagian 1.
- `x-money`: bool. `true` untuk rute uang (G9). Bukan bool → pelanggaran G9.
- `x-scope` ∈ `none`, `org`, `account`, `estate`, `household`. Path dengan `{eid}` atau
  `/api/manager/v1/households/{hid}` wajib `estate`. Path `/api/resident/v1/households/{hid}` wajib
  `household`.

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
- Setiap rute di `public_api.ROUTE_PREFIXES` wajib punya penanda sah (lihat di atas). Rute non-`APIRoute`
  di bawah awalan estate ditolak (`foreign_routes`).
- Setiap label `x-authz` punya fungsi probe di `PROBES` (`tests_estate/g10_probes.py`). Label tanpa probe
  gagal di `test_every_authz_label_has_probe`. Param path baru ditambah di `fill_values`.
- Kontrak probe (ringkas):
  - `org_owner`: staf org A tanpa peran owner → 403. Path berid org A (`estate`/`org`), owner org B → 404.
  - `estate_admin`: staf org A tanpa penugasan → 403. Owner org B dengan id org A → 404.
  - `resident`: tanpa token → 401. Path berid org A, token warga org B → 404.
  - `device_cookie`: tanpa cookie `rdg_refresh` → 401.
  - `household_member`: tanpa token → 401. Pemilik rumah tangga 2 org A pada `hid` rumah tangga 1 → 404.
    Warga org B → 404.

Uji per endpoint tetap wajib: BOLA rumah tangga lain → 404, dan DTO tidak membocorkan field terlarang
(spec §10.8).

## DTO keluar

- Model keluar terpisah per audiens. Contoh: `EstateOut` di `backend/estate/api/manager_v1.py`.
- Tidak ada `_id`, `*_enc`, `*_hash`, atau `*_hmac` di respons.
- Nomor HP warga di DTO pengelola dan anggota lain di-*mask* (`crypto.mask_phone`, `+62812****7890`).
  Nomor rekening dan NPWP operator hanya tampil sebagai `•••• 1234` (`crypto.mask_tail`).
- Model keluar juga `ConfigDict(extra="forbid", strict=True)`.
