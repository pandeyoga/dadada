# R3 — Audit Keamanan Lapisan Data Estora (putaran 2)

| | |
|---|---|
| Tanggal | 2026-12-12 |
| Commit yang diaudit | `0ad7275` (HEAD saat audit, 178 commit dalam riwayat) |
| Cakupan | `backend/` (FastAPI + MongoDB/motor), bagian `frontend/src` yang menyimpan/mengirim token, `deploy/`, riwayat git |
| Sifat | Audit defensif atas permintaan pemilik. Hanya membaca repo. Uji dinamis berjalan in-process di DB buangan yang sudah dihapus. |
| Dokumen putaran 1 | `docs/audit/2026-12-12-audit-skema-data.md` (E-13, E-24, E-30, §3.5, AM-5, P0-1, P1-9, K-09) dan `docs/audit/skema-2026-12/*.md` (A1-09, A1-17) |

> **Kerahasiaan.** Laporan ini sengaja tidak memuat nilai kredensial, OTP, kata sandi, token, atau kunci. Lokasinya hanya ditunjuk dengan `berkas:baris` atau hash commit. Setiap kali disebut "nilai bawaan di kode", nilainya memang tertulis di repo, tetapi tidak disalin ke sini.

---

## 0. Ringkasan eksekutif

### 0.1 Jumlah temuan

| Severity | Jumlah | ID |
|---|---|---|
| **Kritis** | 4 | R3-01, R3-02, R3-03, R3-04 |
| **Tinggi** | 6 | R3-05, R3-06, R3-07, R3-08, R3-09, R3-10 |
| **Sedang** | 5 | R3-11, R3-12, R3-13, R3-14, R3-15 |
| **Rendah** | 3 | R3-16, R3-17, R3-18 |
| **Total** | **18** | 15 terbukti dinamis (seluruhnya atau sebagian), 3 statis atau dugaan (R3-13, R3-15, R3-18) |

### 0.2 Lima temuan teratas

1. **R3-01 (Kritis): siapa pun bisa masuk portal pembeli.** OTP master yang berlaku universal punya nilai bawaan di kode. Bila env-nya kosong, **kode kosong pun diterima**. `dev_code` ikut dikembalikan di respons bila gateway WA masih simulasi, dan deploy bawaan memang membiarkannya simulasi. Percobaan OTP tidak dibatasi. Penyerang lalu bisa membaca NIK, NPWP, dokumen, dan kwitansi pembeli mana pun.
2. **R3-02 (Kritis): owner tenant bisa menaikkan dirinya menjadi `super_admin`.** Ia juga bisa mereset kata sandi user tenant lain lewat `PUT /api/admin/users/{id}`, karena handler mencari user tanpa `org_id`. Rantai lengkapnya terbukti: org-nusa masuk ke org-sipro dan membaca seluruh pelanggannya.
3. **R3-03 (Kritis): matriks RBAC dan peran kustom bersifat global.** Owner satu tenant bisa mengubah izin semua tenant. Terbukti: sales org-sipro tiba-tiba bisa membuka audit log dan daftar user.
4. **R3-04 (Kritis): backup, restore, dan impor merusak batas tenant dan integritas.** Mode merge menimpa dokumen tenant lain berdasarkan `id`. Mode replace menimpa izin global. Audit log bisa dihapus atau ditulis ulang. Backup berisi hash kata sandi dan disimpan tanpa batas waktu.
5. **R3-06/R3-07 (Tinggi): staf biasa bisa mengakses data yang bukan haknya.**
   - Sales bisa membaca OTP pembeli dari log WA lalu masuk ke portal atas nama pembeli itu.
   - Site engineer tanpa izin pelanggan bisa mengunduh KTP.
   - Berkas HTML/SVG unggahan disajikan inline di origin aplikasi (stored XSS), sementara token disimpan di `localStorage`.

### 0.3 Lima akar masalah lintas temuan

| # | Akar masalah | Wujud teknis | Temuan |
|---|---|---|---|
| AR-1 | **Otorisasi objek tersebar di tiap handler, bukan dipaksakan lapisan akses data.** Ini kelanjutan AM-5. | Masih ada 88 handler yang mencari dokumen by-id tanpa `org_id`. `view_own` hanya berlaku bila handler sendiri memanggil `scope_query`. | R3-02, R3-05, R3-06, R3-07, R3-09, R3-18 |
| AR-2 | **Multi-org ditempel di atas desain satu-tenant.** | `permission_settings`/`roles` global. `super_admin` diberikan lewat API tenant. `ORG_ID` dipakai sebagai konstanta. Backup memperlakukan koleksi global sebagai milik tenant. | R3-02, R3-03, R3-04, R3-12 |
| AR-3 | **Default yang "gagal-terbuka" dari masa dev terbawa ke produksi.** | OTP master bawaan, `dev_code` tanpa penjaga `ENV`, sandi super admin bawaan yang direset setiap startup, demo user aktif di compose produksi, CORS `*`, verifikasi tanda tangan WA yang lolos bila secret kosong. | R3-01, R3-08, R3-12, R3-17 |
| AR-4 | **Data pribadi tidak diklasifikasi.** | Tidak ada data map, retensi, enkripsi field, masking proyeksi, maupun audit akses baca. TTL yang ada salah tipe sehingga tidak pernah berjalan. | R3-09, R3-14, R3-15 |
| AR-5 | **Proses rekayasa belum punya gerbang keamanan.** | Tidak ada threat model, tidak ada suite uji isolasi tenant per sumber daya, tidak ada secret scanning (tak ada `.github/`, pre-commit, atau gitleaks). Kredensial ada di pesan commit, README tes, dan PRD. | Semua; paling nyata di R3-08 |

### 0.4 Konteks severity

Severity dinilai untuk model yang **memang didukung kode**: beberapa org dalam satu DB. Buktinya:
- `orgs_router` menyediakan `POST /api/orgs` dan `POST /{org_id}/switch` (`routers/orgs_router.py:67,123`).
- Seed demo membuat dua tenant (`seed.py:126-130`).
- Docstring router berjanji: "Cross-tenant write/switch is super_admin-only" (`orgs_router.py:9`).

`deploy/add_instance.sh` memakai satu DB per domain. Bila produksi benar-benar hanya satu org per DB (pertanyaan K-09 di putaran 1), R3-02, R3-03, R3-04 (sisi lintas tenant), dan R3-05 turun **satu tingkat**. Walau begitu:
- Pembuatan `super_admin` oleh owner tetap merupakan eskalasi ke peran platform.
- R3-01 tetap Kritis dalam model apa pun.

---

## 1. Metode, sampel, dan skala

### 1.1 Statis
- **Pindai AST semua router** dengan `sec-tools/scan_routes.py`. Hasil:
  - **1.070 handler** di **119 berkas router**; 506 di antaranya punya path param.
  - **88 handler** (di 33 berkas) mengandung lookup `find_one({"id": <param>})` tanpa `org_id`.
  - **60 handler** melakukan `$set` dari variabel atau `**dict`.
  - **7 handler** memakai `$regex` non-konstan tanpa `re.escape`.
- **Klasifikasi akses DB pertama** pada path param dengan `sec-tools/first_access.py`. Sebagian besar dari 88 lookup itu adalah ambil-ulang setelah helper yang sudah ber-scope, jadi aman. Akses pertama yang benar-benar tanpa scope ada di: deal (`GET`, `_get_deal_editable`), `PUT /admin/users/{id}`, unduh artefak AI, dan komentar activity.
- **Heuristik `view_own`.** Ada 127 handler GET pada sumber daya tempat sales hanya punya `view_own`. Sebanyak 82 di antaranya tidak menunjukkan row-scope yang kasatmata. Banyak yang berupa konfigurasi atau agregat, jadi hanya yang terverifikasi yang dilaporkan.
- **Cakupan audit log** dengan `sec-tools/audit_cov.py`. Dari 560 handler tulis (POST/PUT/PATCH/DELETE), 291 (52%) memanggil `audit_log` secara langsung, dan 30 dari 113 berkas router tidak punya satu pun. Angka ini heuristik karena modul layanan bisa saja mencatat audit sendiri.
- **Router yang dibaca manual:**
  - auth, admin, orgs, portal, deals, customers, files, financing, wa, webhooks, realtime, public, legal, data_mgmt, ai, ai_kpr
  - enam router yang memakai regex
  - modul `security`, `rbac`, `rbac_matrix`, `db`, `storage`, `notifications`, `portal_security`, `wa_gateway`, `wa_channels`, `doc_share`, `seed`, `force_delete`, `deal_cancel`, `data_mgmt_*`, `ai/pii`, `ai/kpr_precheck`, `slik`
- **Riwayat git** (178 commit) dipindai untuk pola kredensial dan kunci API. Yang dilaporkan hanya fakta dan hash commit.

### 1.2 Dinamis (in-process, aman)
- Aplikasi di-boot lewat app factory dan `httpx.ASGITransport`, sehingga tidak ada port jaringan dan tidak ada sistem eksternal yang disentuh.
- Basis data: `MONGO_URL=mongodb://127.0.0.1:27017`, `DB_NAME=estora_security_audit`. DB ini sudah **di-drop dan diverifikasi hilang**. DB lain tidak disentuh.
- Variabel `ENV`, `PORTAL_MASTER_OTP`, `SUPERADMIN_PASSWORD`, dan `CORS_ORIGINS` sengaja **tidak diset**, supaya yang diuji adalah default di kode. Seed demo memakai dua org: `org-sipro` dan `org-nusa`.
- Ada 30+ probe dalam tiga putaran (`sec-tools/dyn_probe.py`, `dyn_probe2.py`, `dyn_probe3.py`; hasil di `dyn_results*.json`). Daftar lengkapnya ada di §8. Token `auth=` di berkas log sudah disamarkan, dan snapshot backup yang dihasilkan probe sudah dihapus.

### 1.3 Skala severity

Skala mengikuti penalaran CVSS 3.1: vektor serangan, kompleksitas, hak yang dibutuhkan, interaksi pengguna, perubahan lingkup, dan dampak C/I/A. Skornya **perkiraan**, bukan hasil kalkulator resmi.

| Tingkat | Arti |
|---|---|
| Kritis | Penyerang tanpa hak atau dengan hak satu tenant bisa menguasai data/akun **lintas batas kepercayaan** (tenant lain, platform, atau pembeli), atau merusak integritas bukti, dengan kompleksitas rendah. |
| Tinggi | Akses tidak sah ke data spesifik (UU PDP Pasal 4(2)) atau manipulasi transaksi oleh orang dalam dengan hak rendah. |
| Sedang | Kelemahan yang memperbesar dampak temuan lain, atau celah kepatuhan sistemik. |
| Rendah | Hardening, atau dampak terbatas yang butuh prasyarat kuat. |

Semua yang belum dibuktikan ditandai **(dugaan)**.

---

## 2. Temuan

### R3-01 · Bypass OTP portal pembeli: OTP master bawaan, `dev_code` bocor, tanpa batas percobaan — **Kritis**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:L/A:N`, sekitar 8,2. Dinaikkan ke Kritis karena:
- tidak butuh prasyarat apa pun;
- yang terbuka adalah data spesifik (NIK, NPWP, dokumen KPR, kwitansi) **seluruh** pembeli;
- kondisinya terjadi pada konfigurasi deploy bawaan.

**Standar.**
- OWASP API2:2023 Broken Authentication.
- ASVS 4.0.3: 2.2.1 (anti-otomasi, ≤100 gagal per jam), 2.5.4 (tanpa akun/rahasia bawaan), 2.7.2 (OTP kedaluwarsa ≤10 menit), 2.7.3 (sekali pakai), 2.7.5 (OTP disimpan sebagai hash), 2.7.6 (dibuat dengan CSPRNG), 6.3.1 (CSPRNG), 2.10.4 (rahasia bukan di kode).
- UU PDP Pasal 35 dan 39 (wajib mencegah akses tidak sah).

**Bukti statis.**
- **OTP master universal.** `routers/portal_router.py:129` membaca `PORTAL_MASTER_OTP` dengan **nilai bawaan 6 digit di kode**. Nilai yang sama tertulis lagi di docstring baris 6. Kode ini berlaku untuk **semua** pembeli dan diterima tanpa perlu meminta OTP lebih dulu.
- **Deploy bawaan membuka `dev_code`.**
  - `deploy/add_instance.sh:49` memang membangkitkan OTP master acak 6 digit (ruang kunci sekitar 10⁶).
  - Tetapi `deploy/add_instance.sh:56` membiarkan `WHATSAPP_TOKEN` kosong secara bawaan. Akibatnya `notifications.send_whatsapp` tetap di mode `simulation`.
  - Dalam mode itu, `portal_router.py:110` mengembalikan `"dev_code": code if simulated else None` **tanpa penjaga `ENV`**. Siapa pun yang tahu nomor HP atau email pembeli langsung mendapat OTP-nya di respons.
- **OTP master kosong = OTP kosong diterima.** `PortalOtpVerify.code` (`models.py:477-479`) tidak punya `min_length`, dan pemeriksaannya adalah `if code != master`. Bila env `PORTAL_MASTER_OTP` diset ke string kosong, kode kosong diterima. Ini justru yang dihasilkan `deploy/compose.instance.yml:36` (`${PORTAL_MASTER_OTP}` tanpa default dan tanpa `:?`) bila variabel itu tidak ada di `.env` instance, mis. karena `.env` disusun manual dan bukan lewat `add_instance.sh`.
- **Batas percobaan hanya hiasan.** `portal_router.py:100` menyimpan `"attempts": 0`, tetapi field itu tidak pernah dinaikkan, dan tidak ada 429 di `verify-otp`.
- **OTP lemah dan disimpan polos.** OTP dibuat dengan `random.randint` (`notifications.py:12,44-45`), bukan CSPRNG, lalu disimpan apa adanya di `portal_otps.code`.
- **Enumerasi kontak.** `request-otp` menjawab 404 untuk kontak yang tidak dikenal (`portal_router.py:96`).
- **Lookup tanpa tenant.** `_find_portal_user` (`portal_router.py:50-69`) mencari tanpa `org_id`, sejalan dengan E-13.
- **Yang sudah benar:** masa berlaku 10 menit (`:101`, `:135`) dan OTP dihapus setelah berhasil (`:137`).

**Bukti dinamis** (env tidak diset):
- **T12a:** `request-otp` → 200, dan respons memuat `dev_code`.
- **T12b:** 40 OTP salah → semuanya 400, tanpa 429. Field `attempts` tetap 0, dan OTP yang benar sesudahnya tetap → 200.
- **T12c:** kode master bawaan, tanpa meminta OTP → 200.
- **T12d:** kode master dipakai untuk pembeli lain → 200. `/api/portal/me` mengembalikan `name`, `nik`, `npwp`, `address`, dan `kyc_status`.
- **T14:** nomor terdaftar → 200, nomor tak terdaftar → 404 (enumerasi terbukti).
- **T15:** token portal yang dikirim lewat `?auth=` diterima → 200.
- **T28:** dengan `PORTAL_MASTER_OTP=""` (string kosong), kode salah → 400 (kontrol), tetapi **kode kosong → 200**. Token portal terbit, dan `/api/portal/me` → 200 dengan NIK.

**Dampak.**
- Pengambilalihan akun portal semua pembeli, termasuk akses ke dokumen, kwitansi, jadwal, keluhan, dan profil KYC.
- Dengan OTP master acak hasil deploy (10⁶ kemungkinan, tanpa batas percobaan), brute force online realistis. Pada ±50 req/detik, rata-rata sekitar 3 jam.
- Bila terjadi, ini kebocoran data pribadi yang wajib dilaporkan dalam 3×24 jam (UU PDP Pasal 46).

**Akar masalah.**
- **Teknis:** jalur pintas pengujian (OTP master, `dev_code`) tidak dibungkus pemeriksaan lingkungan. Penghitung `attempts` dibuat tetapi tidak pernah dipakai. Pembangkit angkanya non-kriptografis.
- **Desain:** autentikasi portal berbagi rahasia JWT dengan staf, dan identitas pembeli tidak terikat tenant (E-13). Tidak ada konsep "rahasia wajib; aplikasi menolak start bila kosong".
- **Proses:** OTP master dipertahankan demi kemudahan demo atau uji, padahal putaran 1 sudah menandainya (§3.5, P0-1). Tidak ada checklist go-live yang memeriksa mode simulasi.

**Kontrol ideal.**
- Tidak ada kode universal sama sekali di produksi.
- OTP 6–8 digit dari `secrets`, disimpan sebagai HMAC atau hash, berlaku ≤5–10 menit, sekali pakai, maksimal 5 percobaan per OTP.
- Rate limit per kontak dan per IP (mis. 5 permintaan per jam).
- Respons seragam untuk kontak yang ada maupun tidak.
- Token di header saja.
- Aplikasi **menolak start** di `ENV=production` bila gateway OTP masih simulasi atau bila `PORTAL_MASTER_OTP` terset.

**Perbaikan konkret.**
1. Hapus OTP master. Bila tetap dibutuhkan untuk QA, aktifkan hanya bila `ENV != production` dan `PORTAL_MASTER_OTP` diset eksplisit **dan tidak kosong** (mis. minimal 8 karakter), tanpa nilai bawaan. Tambahkan `code: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")`, lalu hapus `PORTAL_MASTER_OTP` dari `compose.instance.yml` dan nilainya dari docstring.
2. Ganti `dev_code` menjadi `code if simulated and ENV != "production" else None`, dan gagalkan `request-otp` dengan 503 bila produksi masih simulasi.
3. Di `verify_otp`, jalankan `find_one_and_update({"portal_user_id":…, "attempts":{"$lt":5}}, {"$inc":{"attempts":1}})`. Hapus OTP saat percobaan ke-5, dan bandingkan dengan `hmac.compare_digest` terhadap hash.
4. Ganti `notifications.gen_otp` ke `secrets.randbelow(10**n)`.
5. `request-otp` selalu menjawab 200 generik. Tambahkan limiter per IP dan per kontak, dengan pola yang sama seperti `public_router`.
6. Tambahkan `org_id` pada `portal_users` dan `portal_otps` beserta indeks unik `(org_id, phone)`, sesuai E-13 dan P0-1.
7. Pisahkan kunci JWT portal dari JWT staf (lihat R3-13).

**Kaitan:** E-13, §3.5, P0-1, A1-09.

---

### R3-02 · Owner tenant → `super_admin`, dan pengambilalihan user lintas tenant — **Kritis**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:H/UI:N/S:C/C:H/I:H/A:H`, sekitar 9,0. Hak yang dibutuhkan memang tinggi (owner satu tenant), tetapi lingkupnya berubah ke seluruh tenant dan ke platform.

**Standar.**
- OWASP API5:2023 BFLA dan API1:2023 BOLA.
- ASVS 4.1.3 (least privilege), 4.2.1 (IDOR), 4.3.1 (antarmuka admin dilindungi dan memakai MFA).
- OWASP Multi-Tenant Security Cheat Sheet: tenant diambil dari identitas, ditegakkan di lapisan data, dan objek tenant lain dijawab 404.

**Bukti statis.**
- `create_user` (`routers/admin_router.py:229-233`) hanya memeriksa `is_known_role(payload.role)`. `super_admin` termasuk peran yang dikenal, dan juga muncul di opsi referensi `reference_groups.py:324`.
- `update_user` (`admin_router.py:253-255`) memanggil `db.users.find_one({"id": user_id})` **tanpa `org_id`**, lalu boleh mengubah `role` (termasuk `super_admin`) dan `password` (`:263` dst.).
- Izin `users` di `rbac_matrix.py` hanya dimiliki `super_admin` dan `owner` lewat FULL_ACCESS. Artinya setiap owner tenant punya kemampuan ini.
- Begitu menjadi `super_admin`, `POST /api/orgs/{id}/switch` (`orgs_router.py:123`) memberi token ber-`active_org_id` ke org mana pun (`security.apply_org_context`).

**Bukti dinamis.**
- **T09:** owner org-nusa `POST /api/admin/users` dengan `role=super_admin` → 200.
- **T08:** owner org-nusa `PUT /api/admin/users/{id user finance org-sipro}` dengan kata sandi baru → 200. Login dengan kata sandi baru itu → 200. Ini pengambilalihan akun tenant lain.
- **T07:** owner org-nusa mengubah rolenya sendiri menjadi `super_admin` → 200, login ulang → 200, `switch` ke org-sipro → 200, lalu `GET /api/customers` → 200 dengan total 8 pelanggan org-sipro.

**Dampak.**
- Satu owner tenant bisa menguasai seluruh platform: semua tenant, semua data pelanggan, keuangan, dan GL.
- Pada model satu org per DB, owner tetap bisa membuat akun platform (`super_admin`) yang tidak semestinya ada di tangannya, dan perubahan itu tidak memerlukan MFA.

**Akar masalah.**
- **Teknis:** lookup by-id tanpa `org_id`, dan validasi peran memakai daftar "dikenal", bukan daftar "boleh diberikan oleh pemberi".
- **Desain:** peran platform (`super_admin`) dan peran tenant (`owner`) tinggal di satu koleksi `users` dan satu daftar peran, tanpa aturan "pemberi hanya boleh memberi peran ≤ dirinya, dan tidak pernah peran platform". Admin tenant dan admin platform tidak dipisah.
- **Proses:** tidak ada uji negatif lintas tenant untuk endpoint admin. Putaran 1 (A1-17) menilai risiko `org_id` sebagai "laten" karena diasumsikan hanya ada satu org.

**Kontrol ideal.**
- `super_admin` adalah peran platform yang **tidak bisa** diberikan lewat API tenant. Ia hanya dibuat lewat CLI atau prosedur operasional, dan wajib MFA.
- Matriks "siapa boleh memberi peran apa" yang **monoton**: pemberi ≥ peran yang diberikan, dan pemberi tidak boleh menaikkan dirinya sendiri.
- Semua operasi user dibatasi `org_id` pemanggil, dengan 404 untuk user tenant lain.
- Reset kata sandi user lain sebaiknya berupa tautan reset sekali pakai, bukan set kata sandi langsung. Setelahnya, sesi target dicabut (ASVS 3.3.3).

**Perbaikan konkret.**
1. `update_user` dan `create_user`: `target = find_one({"id": user_id, "org_id": org_of(user)})`. Kecualikan `super_admin`.
2. Tolak `payload.role == "super_admin"` (dan peran turunan FULL_ACCESS) kecuali pemanggil `super_admin`. Tolak juga perubahan role pada diri sendiri.
3. Buang `super_admin` dari opsi `user_role` di `reference_groups.py`.
4. Catat audit dengan nilai sebelum dan sesudah untuk perubahan peran dan kata sandi, lalu kirim notifikasi ke owner.
5. Tambahkan uji regresi lintas tenant (§7).

**Kaitan:** E-24, AM-5, A1-17, P1-9.

---

### R3-03 · Matriks RBAC dan peran kustom bersifat global lintas tenant — **Kritis**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:H/UI:N/S:C/C:H/I:H/A:N`, sekitar 8,7. Satu tenant bisa mengubah kebijakan akses tenant lain.

**Standar.**
- OWASP API5:2023 BFLA dan API8:2023 Security Misconfiguration.
- ASVS 4.1.1 (aturan akses ditegakkan di server tepercaya) dan 4.1.3.
- Multi-Tenant Cheat Sheet: konfigurasi per tenant harus terisolasi.

**Bukti statis.**
- `rbac.py:256,287` membaca `permission_settings.find_one({"key": "rbac_matrix"})` **tanpa `org_id`**. Akibatnya hanya ada satu matriks untuk semua tenant.
- `PUT /api/admin/permissions` (`admin_router.py:322`) menulis matriks global itu. Pemanggilnya cukup owner tenant mana pun.
- `rbac.load_custom_roles` (`rbac.py:140-142`) memanggil `db.roles.find({"is_active":…})` tanpa `org_id`. Peran kustom satu tenant ikut berlaku di semua tenant, dan PUT/DELETE peran juga bekerja pada koleksi global.

**Bukti dinamis.**
- **T10:** owner org-nusa `PUT /api/admin/permissions` → 200. Sebelumnya sales org-sipro mendapat 403 di `/api/admin/audit-logs`, sesudahnya **200**.
- **T24:** lewat restore (R3-04), sales org-sipro yang tadinya 403 di `/api/admin/users` menjadi **200**.

**Dampak.**
- Tenant mana pun bisa membuka data tenant lain bagi user di tenant itu sendiri, atau sebaliknya mengunci tenant lain (DoS fungsional).
- Kesalahan konfigurasi biasa pun ikut menyebar ke semua tenant.

**Akar masalah.**
- **Teknis:** kunci dokumen `{"key": "rbac_matrix"}` tidak memuat dimensi tenant.
- **Desain:** RBAC dirancang ketika Estora masih satu perusahaan. Saat multi-org ditambahkan, koleksi konfigurasi tidak ikut dipetakan.
- **Proses:** tidak ada inventaris "koleksi global vs koleksi tenant". Putaran 1 menemukan registri manual yang menyimpang (AM-7), dan pola yang sama berlaku di sini.

**Kontrol ideal.** Kebijakan akses punya dua lapis:
- **Matriks bawaan platform**, read-only, hanya bisa diubah lewat rilis.
- **Override per tenant**, disimpan dengan `(org_id, key)`.

Peran kustom bernamespace `org_id`. Perubahan kebijakan diaudit dan bisa diputar balik.

**Perbaikan konkret.**
1. Ubah skema `permission_settings` menjadi `{org_id, key}` dengan indeks unik. `get_matrix(org)` menggabungkan bawaan dengan override org.
2. Tambahkan `org_id` pada `roles`, disertai indeks unik `(org_id, code)`, dan scope semua CRUD.
3. Migrasi: salin matriks global yang sekarang ke setiap org sebagai override, lalu kunci dokumen global.
4. Cache matriks dibuat per org.

**Kaitan:** AM-5, AM-7, E-24.

---

### R3-04 · Backup, restore, dan impor penuh: lintas tenant, rahasia di arsip, audit log bisa dihapus — **Kritis**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:H/UI:N/S:C/C:H/I:H/A:H`, sekitar 9,0. Fitur ini sah untuk owner, tetapi efeknya keluar dari tenant dan menghancurkan bukti.

**Standar.**
- OWASP API1/API5:2023.
- ASVS 7.3.3 (log dilindungi dari perubahan), 8.3.8 (retensi berdasarkan klasifikasi), 8.1.6 (backup dilindungi), 2.4.1 (hash sandi tetap rahasia).
- OWASP Logging Cheat Sheet (tamper detection).
- UU PDP Pasal 35 dan 39.

**Bukti statis.**
- **Pemeriksa akses terlalu lebar.** `data_mgmt_router.require_data_admin` (`:26`) memakai `has_role(FULL_ACCESS)`, sehingga owner tenant dan peran kustom yang mewarisi owner ikut lolos.
- **Isi backup melebihi tenant.** `data_mgmt_backup._org_filter` (`:49`) mengembalikan `{}` untuk `permission_settings`. Akibatnya `dump_org` (`:59`) menyertakan **koleksi global** dan `users` lengkap dengan `password_hash`.
- **Restore:**
  - `org_id` hanya ditulis ulang bila kuncinya ada.
  - **Merge** memakai `_merge_key` (`:141`) yang mencocokkan `_id` atau `id` **tanpa filter org**, sehingga dokumen tenant lain dengan `id` yang sama ikut ditimpa.
  - **Replace** menghapus dengan `_org_filter`, yang untuk `permission_settings` berarti seluruh koleksi global.
  - `audit_logs` termasuk koleksi yang bisa di-restore.
- **Impor penuh.** `data_mgmt_full_session.py:176-220` bisa menyisipkan `users` dengan peran apa pun dan menulis `permission_settings`. `data_mgmt_full_validate.py:187-190` membuat `key_query` untuk `_id` tanpa `org_id` (dugaan: impor lintas tenant lewat `_id`).
- **Snapshot tanpa batas.** Snapshot di `BACKUP_DIR` tidak punya retensi dan tidak dienkripsi. `deploy/backup.sh` menjalankan `mongodump` dengan gzip tanpa enkripsi, retensi 14 hari.

**Bukti dinamis.**
- **T11:** `GET backup.json` oleh owner menghasilkan 116 koleksi, termasuk **12 user beserta `password_hash`**, `permission_settings` global, dan 8 pelanggan dengan NIK.
- **T24:** restore *replace* `permission_settings` dari org-nusa → izin org-sipro ikut berubah (403 → 200).
- **T27:** restore *merge* oleh org-nusa dengan `id` proyek milik org-sipro → proyek itu **pindah ke org-nusa** dan namanya tertimpa.
- **T23:** restore *replace* dengan `audit_logs: []` → entri lama terhapus (`deleted: 1`). Yang tersisa hanya entri baru dari restore itu sendiri.
- **T26:** restore *merge* → `actor` pada entri audit yang sudah ada berubah (`actor_changed: true`).

**Dampak.**
- Pengambilalihan dan perusakan data tenant lain.
- Eskalasi izin global.
- Penghapusan atau pemalsuan jejak audit, yang menghilangkan nilai pembuktian (UU PDP Pasal 31 dan 47; akuntabilitas keuangan).
- Hash kata sandi seluruh user tenant berpindah ke berkas JSON di laptop owner dan bisa di-crack offline. Sandi minimal hanya 6 karakter (R3-11).

**Akar masalah.**
- **Teknis:** filter org bersifat opt-in per koleksi, `_merge_key` tanpa org, dan restore tidak membedakan koleksi tenant, global, dan append-only.
- **Desain:**
  - Backup tenant dan backup platform dicampur dalam satu mekanisme dengan otoritas owner.
  - Audit log diperlakukan seperti data biasa, bukan bukti.
  - Tidak ada klasifikasi koleksi (tenant / global / rahasia / append-only).
- **Proses:** fitur restore diuji dari sisi happy path (round-trip), tidak dari sisi penyalahgunaan.

**Kontrol ideal.**
- Backup tenant hanya berisi koleksi tenant, tanpa rahasia (`password_hash`, kunci API terenkripsi, token). Arsip dienkripsi dengan kunci terpisah dan punya retensi.
- Restore tenant **memaksa** `org_id` pemanggil pada setiap dokumen dan mencocokkan dengan `(org_id, id)`. Restore tidak pernah menyentuh koleksi global atau append-only.
- `audit_logs` bersifat append-only dan dikecualikan dari restore, purge, dan impor. Idealnya dikirim juga ke penyimpanan WORM atau di luar DB.
- Restore memerlukan step-up auth (kata sandi ulang atau MFA) dan persetujuan dua orang untuk mode *replace*.

**Perbaikan konkret.**
1. Buat `COLLECTION_CLASS = {tenant, global, secret, append_only}`. `dump_org` dan `restore` hanya memproses `tenant`.
2. `users` diekspor tanpa `password_hash` dan tidak bisa diimpor dengan peran ≥ owner.
3. `_merge_key` menjadi `{"org_id": org, "id": d["id"]}`. Set `d["org_id"] = org` tanpa syarat.
4. Keluarkan `audit_logs` dari backup dan restore, seperti EXCLUDED di skema penuh. Tambahkan hash-chain (R3-10).
5. `key_query` untuk `_id` diberi `org_id`.
6. Enkripsi snapshot dengan kunci terpisah, terapkan retensi (mis. 30 hari), dan sinkronkan dengan penghapusan data subjek (R3-15).

**Kaitan:** AM-7, E-30, R3-10.

---

### R3-05 · Deal by-id tanpa `org_id`: baca dan batalkan deal tenant lain — **Tinggi**

**Penalaran severity.** Vektornya `AV:N/AC:H/PR:L/UI:N/S:C/C:L/I:H/A:N`, sekitar 7,1. AC:H karena UUID deal harus diketahui (bisa bocor lewat ekspor, notifikasi, atau R3-04). I:H karena pembatalan mengubah status transaksi.

**Standar.**
- OWASP API1:2023 BOLA.
- ASVS 4.2.1.
- Multi-Tenant Cheat Sheet (404 untuk objek tenant lain).

**Bukti statis.**
- `routers/deals_router.py:121-122` (`get_deal`) dan `:395-396` (`_get_deal_editable`) memanggil `db.deals.find_one({"id": deal_id})` tanpa `org_id`.
- `_get_deal_editable` dipakai oleh book, cancel (`:447`), cancel-preview (`:440`), legal, PPJB/AJB, dan DELETE (`:377`).
- `deal_cancel.py:107` menjalankan `update_one({"id": deal["id"]})` tanpa org.
- Sebagai pembanding, `:338` sudah benar: memakai `org_id`.
- Secara umum ada 88 handler di 33 berkas dengan pola lookup by-id tanpa org. Sebagian besar terlindungi oleh helper sebelumnya, tetapi perlindungan itu tidak dijamin oleh struktur (E-24).

**Bukti dinamis.**
- **T05:** owner org-nusa `GET /api/deals/{deal org-sipro}` → 200. Respons memuat `org_id: org-sipro`, `price`, `assigned_to`, dan `customer_id`. **T05b:** cancel-preview → 200.
- **T06:** owner org-nusa `POST /api/deals/{deal booked org-sipro}/cancel` → 200. Deal menjadi `cancelled` dengan `cancelled_by` = owner org-nusa, **sementara unit tetap `booked`**, sehingga state-nya tidak konsisten.
- **C01 (kontrol):** `GET /api/customers/{id org-sipro}` oleh org-nusa → 404, karena router ini sudah benar.

**Dampak.**
- Kebocoran harga dan relasi pelanggan tenant lain.
- Sabotase transaksi: pembatalan, dan dugaan penghapusan lewat DELETE dengan jalur yang sama.
- Inkonsistensi unit dan deal yang merusak laporan.

**Akar masalah.**
- **Teknis:** `find_one` mentah di router.
- **Desain:** tidak ada repository yang memaksa scope (AM-5). Helper `_get_deal_editable` memeriksa status bisnis tetapi tidak memeriksa kepemilikan.
- **Proses:** tidak ada uji BOLA otomatis per route yang punya path param.

**Kontrol ideal.** Setiap baca atau tulis dokumen tenant melewati `TenantRepo(org).get(coll, id)`, yang selalu menambahkan `org_id`. Router dilarang memakai `db.<koleksi>` langsung, dan larangan ini ditegakkan uji AST di CI.

**Perbaikan konkret.**
1. Tambahkan `"org_id": org_of(user)` di `get_deal`, `_get_deal_editable`, `deal_cancel`, dan semua re-fetch di `deals_router.py` (`:362,:435,:532,:562`).
2. Tambahkan juga `assert_project_access` untuk peran ber-scope proyek.
3. Jadikan `sec-tools/scan_routes.py` uji CI yang gagal bila ada `find_one({"id": …})` tanpa `org_id` di router.

**Kaitan:** E-24, AM-5, A1-17, P1-9.

---

### R3-06 · Isi pesan WA, termasuk OTP pembeli, terbaca semua pemegang `inbox:view` — **Tinggi**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:L/UI:N/S:C/C:H/I:L/A:N`, sekitar 8,5. Penyerangnya orang dalam berhak rendah, tetapi lingkupnya berubah ke akun pembeli.

**Standar.**
- OWASP API1/API3:2023.
- ASVS 4.2.1, 8.3.4 (data sensitif diidentifikasi dan dilindungi), 2.7.5 (kode OOB tidak disimpan polos).
- OWASP Logging Cheat Sheet: jangan mencatat token dan kode autentikasi.
- UU PDP Pasal 36 (kerahasiaan).

**Bukti statis.**
- `wa_gateway.send` menyimpan **seluruh isi** pesan keluar ke `db.messages` (`wa_gateway.py:342`), termasuk teks OTP portal.
- `GET /api/wa/messages` (`routers/wa_router.py:334`) hanya mensyaratkan `inbox:view` tanpa scope milik sendiri, padahal matriks memberi sales `inbox: view_own`.

**Bukti dinamis.**
- **T13:** sales `GET /api/wa/messages` → 200. OTP pembeli ditemukan di log, dan login portal dengan OTP itu → 200.

**Dampak.**
- Sales mana pun bisa masuk ke portal pembeli mana pun.
- Sales juga bisa membaca percakapan pelanggan milik sales lain: data pribadi, negosiasi, dan dokumen.

**Akar masalah.**
- **Teknis:** satu fungsi `send` dipakai untuk pesan transaksional rahasia maupun pesan percakapan, dan semuanya dicatat polos. Handler juga tidak menerapkan `scope_query`.
- **Desain:** `view_own` di matriks hanya deklarasi, karena penegakannya bergantung pada kemauan tiap handler (AR-1).
- **Proses:** tidak ada klasifikasi "pesan rahasia".

**Kontrol ideal.**
- Pesan berklasifikasi rahasia (OTP, tautan reset) disimpan hanya dalam bentuk ringkas, mis. "OTP terkirim ke ••••1234", tanpa kode.
- Endpoint daftar menerapkan scope dari matriks secara otomatis lewat dependensi yang sama dengan `require_permission`.

**Perbaikan konkret.**
1. `send(..., sensitive=True)` untuk OTP: simpan `body_redacted`, jangan simpan `body`.
2. Redaksi mundur pada data lama dengan regex OTP di `messages`.
3. Jalankan `scope_query(user, "inbox", base)` di `/wa/messages` dan endpoint percakapan lain, berbasis `assigned_to` pada percakapan atau lead.
4. Ubah `require_permission` agar mengembalikan `scope` dan wajib dipakai, misalnya `Depends(scoped("inbox"))`.

**Kaitan:** R3-01, E-24.

---

### R3-07 · Berkas: KTP/KK/SLIK bisa diunduh semua staf, dan unggahan HTML/SVG menjadi stored XSS — **Tinggi**

**Penalaran severity.**
- Bagian unduhan: `AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N`, sekitar 6,5.
- Bagian XSS: `AV:N/AC:L/PR:L/UI:R/S:C/C:H/I:H/A:N`, sekitar 8,7, karena token disimpan di `localStorage`.
- Gabungannya Tinggi.

**Standar.**
- OWASP API1/API3:2023.
- ASVS 4.2.1, 12.5.2 (berkas unggahan tidak boleh dieksekusi sebagai HTML/JS), 12.1.1 (batas ukuran), 14.4.3 (CSP), 14.4.4 (nosniff), 8.2.2 (data sensitif tidak di `localStorage`).
- UU PDP Pasal 4(2) (data spesifik/keuangan) dan Pasal 39.

**Bukti statis.**
- **Kontrol akses unduhan.** `download_file` (`routers/files_router.py:143`) hanya mensyaratkan autentikasi. Tidak ada `files:view`, tidak ada pemeriksaan pemilik objek (kecuali `kpr_precheck`), dan tidak ada org check selain yang tersirat. Token juga diterima lewat `?auth=` (`:145-146`).
- **Cara berkas disajikan.** Respons memakai `Content-Disposition: inline` dengan content-type yang dikirim klien (`:165`). `storage.guess_content_type` (`:40`) mempercayai tipe dari klien, dan `save_file` (`:132`) tidak punya allowlist tipe.
- **Header keamanan.** `deploy/Caddyfile:17` memang memasang `nosniff`, tetapi nosniff tidak mencegah `text/html` dirender. Tidak ada CSP.
- **Token di `localStorage`.** Token staf disimpan di `localStorage` (`frontend/src/services/apiClient.js:19`), begitu juga token portal (`services/portalClient.js:19`).
- **Berkas SLIK.** Bukti iDeb SLIK dilampirkan sebagai berkas ke lead (`slik.py`), dan matriks memberi `files: view_all` ke banyak peran.

**Bukti dinamis.**
- **T18:** site engineer (tanpa izin `customers`) mengunduh berkas KTP pelanggan → 200, baik lewat header maupun lewat `?auth=`.
- **T19:** sales mengunggah `.html` → disajikan sebagai `text/html` dengan `inline`, tanpa CSP. Unggahan `.svg` disajikan sebagai `image/svg+xml`.

**Dampak.**
- Pegawai mana pun bisa mengoleksi KTP, KK, slip gaji, rekening koran, dan iDeb SLIK (data keuangan pribadi).
- Satu berkas HTML atau SVG berbahaya yang dibuka admin bisa mencuri token `localStorage` dan mengambil alih sesi admin.

**Akar masalah.**
- **Teknis:** endpoint unduhan generik tanpa otorisasi objek, dan tipe MIME dari klien dipercaya.
- **Desain:**
  - Berkas tidak mewarisi izin dari objek induk (pelanggan, lead, deal).
  - Berkas disajikan dari origin yang sama dengan aplikasi.
  - Token disimpan di `localStorage` agar `<img>` dan `<a>` bisa memakai `?auth=`.
- **Proses:** tidak ada klasifikasi dokumen (KYC vs foto progres).

**Kontrol ideal.**
- Otorisasi berkas = otorisasi objek pemilik + izin per `doc_type` (KYC/SLIK hanya untuk peran yang memerlukannya), dan setiap unduhan dokumen identitas dicatat di audit (ASVS 8.3.5).
- Hanya tipe yang diizinkan (PDF, JPG, PNG, …) dengan deteksi tipe dari isi (magic bytes). Selain itu `attachment` dan `application/octet-stream`.
- Disajikan dari domain terpisah atau dengan `Content-Security-Policy: sandbox`.
- Pakai tautan unduh bertanda tangan berumur pendek alih-alih token sesi di URL.

**Perbaikan konkret.**
1. Di `download_file`, ambil `rec.owner_type/owner_id` dan panggil pemeriksa akses objek induk. Tambahkan `require_permission("files","view")` dan aturan per `doc_type` (`ktp`, `kk`, `slip`, `slik`, `rekening`).
2. Allowlist MIME + `python-magic` di `save_file`. Untuk tipe di luar gambar/PDF, sajikan dengan `attachment` dan tambahkan header `Content-Security-Policy: sandbox; default-src 'none'`.
3. Ganti `?auth=` dengan URL bertanda tangan (HMAC, `exp` ≤ 5 menit, terikat `file_id` dan user).
4. Pindahkan token akses ke cookie `HttpOnly; Secure; SameSite`. Cookie sudah didukung `db.py`, tinggal berhenti menyimpan token di `localStorage`.
5. Tambahkan CSP global di Caddy.

**Kaitan:** R3-11, R3-15.

---

### R3-08 · Kredensial bawaan/demo dan rahasia di repo, deploy, dan riwayat git — **Tinggi**

Temuan ini **menjadi Kritis bila instance produksi memakai default** (dugaan; produksi tidak diperiksa).

**Penalaran severity.** Bila sebuah instance memakai sandi super admin bawaan: `AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H`. Saat ini paparannya terbatas pada orang yang punya akses repo dan riwayatnya.

**Standar.**
- ASVS 2.5.4 (tanpa akun atau kata sandi bawaan), 2.10.4 (rahasia tidak di kode), 6.4.1 (secret manager), 14.1.x (build dan deploy aman).
- OWASP API8:2023.

**Bukti statis** (nilai sengaja tidak disalin):

| Lokasi | Fakta |
|---|---|
| `backend/seed.py:28` | Kata sandi semua akun demo berupa **literal di kode**. |
| `backend/seed.py:32` | `SUPERADMIN_PASSWORD` dibaca dari env dengan **nilai bawaan literal**. |
| `backend/seed.py:55-73` | `ensure_superadmin` **mereset** sandi super admin ke nilai env/bawaan **setiap startup** bila berbeda. Rotasi lewat UI pun akan dibatalkan. |
| `deploy/compose.instance.yml:37` dan `deploy/add_instance.sh:15,52` | `SEED_DEMO_USERS` bawaannya **true** di jalur deploy produksi, sedangkan bawaan di kode adalah false (`seed.py:37`). Akun demo dengan sandi bersama ikut terbuat di produksi. |
| `deploy/add_instance.sh:51` | Sandi super admin jatuh ke nilai bawaan bila tidak diberikan. |
| `deploy/add_instance.sh:78-82` | Kredensial dan OTP master **dicetak ke konsol** (riwayat terminal atau log CI). |
| `deploy/set_superadmin.sh:4,10` | Nilai bawaan sandi super admin. |
| `memory/PRD.md` (bagian akun, sekitar baris 105-108) dan `backend/tests_ai/README.md:6` | Dokumentasi memuat kredensial. |
| `backend/routers/portal_router.py:6,129` | Nilai bawaan OTP master (R3-01). |
| `memory/.wa_verify_token` | **Dilacak git** (token verifikasi webhook WA, 51 karakter). Ditambahkan atau diubah di commit `3917079` (2026-09-12) dan `7c4ef86` (2026-10-01). |
| Pesan commit `6baef81e46` (2026-10-02) | Memuat sandi demo dan sandi bawaan super admin. |
| Pesan commit `262525f340` (2026-10-02), `027eb900f0` (2026-10-01), `34fbe8aef5` (2026-09-21) | Memuat sandi demo. |
| Commit `9ef4b2a` (2026-09-21) | Menambahkan `memory/test_credentials.md` (180 baris) berisi login demo **proyek lain**. Berkas itu tidak ada lagi di HEAD, tetapi tetap ada di riwayat. |
| Commit `3917079` | Pesan commit merujuk `/app/memory/test_credentials.md` dan `backend/.env`. |

Pemindaian pola kunci API nyata (`sk-ant-`, `EAA…`, `AKIA…`) di seluruh riwayat hanya menemukan placeholder tes dan base64 di `pdf.worker` yang sudah diminifikasi. **Tidak ada kunci API nyata yang ditemukan.**

**Bukti dinamis.**
- **T02:** env tidak diset, login super admin memakai sandi bawaan di kode → 200.
- **T01:** login tanpa lockout (R3-11) memperbesar risiko akun demo atau bawaan.

**Dampak.**
- Siapa pun yang pernah melihat repo, riwayat commit, PRD, atau log deploy bisa masuk sebagai super admin atau akun demo di instance yang memakai default.
- Super admin berarti akses ke semua tenant (R3-02).

**Akar masalah.**
- **Teknis:** fallback literal pada `os.environ.get`, dan seed yang menulis ulang sandi.
- **Desain:** konfigurasi demo dan produksi tidak dipisahkan. Tidak ada mode "fail closed": aplikasi tetap start walau rahasia wajib kosong.
- **Proses:**
  - Kredensial ditulis di pesan commit dan dokumen kerja (memory/PRD) sebagai catatan untuk agen atau penguji.
  - Tidak ada secret scanning (pre-commit atau CI).
  - Tidak ada `.github/` atau pipeline yang bisa menegakkannya.

**Kontrol ideal.**
- Tidak ada nilai bawaan untuk rahasia. Bila `ENV=production`, aplikasi menolak start kalau `SUPERADMIN_PASSWORD`, `JWT_SECRET`, dan kunci lain kosong atau masih bernilai contoh.
- Super admin pertama dibuat sekali lewat CLI dengan sandi acak satu kali dan wajib diganti saat login pertama, lalu MFA.
- Seed demo tidak bisa diaktifkan bila `ENV=production`.
- Rahasia disimpan di secret manager atau berkas `.env` di luar repo dengan izin 600, dan tidak pernah dicetak.
- Gitleaks atau trufflehog di pre-commit dan CI. Kebocoran historis ditangani dengan rotasi, bukan sekadar penghapusan.

**Perbaikan konkret.**
1. **Rotasi sekarang:** sandi super admin dan semua akun demo di setiap instance, token verifikasi WA, `PORTAL_MASTER_OTP`, lalu cabut sesi (R3-11).
2. Hapus fallback literal di `seed.py:28,32`, `add_instance.sh:51`, dan `set_superadmin.sh`. Ubah `ensure_superadmin` agar hanya **membuat bila belum ada**, bukan mereset.
3. Ubah `SEED_DEMO_USERS` menjadi `false` di `compose.instance.yml` dan `add_instance.sh`, dan tambahkan guard `ENV=production → abaikan`.
4. Jangan mencetak kredensial di `add_instance.sh`. Tulis ke berkas 600 dan beri tahu path-nya saja.
5. `git rm --cached memory/.wa_verify_token`, tambahkan ke `.gitignore`, lalu bersihkan kredensial dari `memory/PRD.md` dan `tests_ai/README.md` (gunakan referensi env).
6. Riwayat: setelah rotasi, nilai lama tidak lagi berguna. Penulisan ulang riwayat (filter-repo) opsional dan perlu koordinasi semua klon.
7. Tambahkan `gitleaks` ke pre-commit dan CI.

**Kaitan:** P0-1, §3.5.

---

### R3-09 · Paparan PII berlebih dan mass assignment pada data pelanggan/KPR — **Tinggi**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:L/A:N`, sekitar 7,1. Data yang terbuka termasuk data spesifik menurut UU PDP.

**Standar.**
- OWASP API3:2023 BOPLA (paparan properti dan mass assignment).
- ASVS 5.1.2 (perlindungan mass assignment), 8.3.4, 4.2.1.
- OWASP Mass Assignment Cheat Sheet (DTO/allow-list).
- UU PDP Pasal 4(2) huruf f (data keuangan pribadi), Pasal 16(2) (terbatas dan spesifik), Pasal 35-39.

**Bukti statis.**
- **Daftar pelanggan tanpa row scope.** `GET /api/customers` (`routers/customers_router.py:76`) hanya difilter org dan mengembalikan **dokumen penuh**: `nik`, `npwp`, `spouse_nik`, `monthly_income`, `address`, dan `kyc_files`. Matriks memberi sales `customers: view_all`, jadi tidak ada pembatasan di level data maupun proyeksi.
- **Mass assignment `kyc_status`.** `CustomerUpdate` (`models.py:428`) memuat `kyc_status` (`:441`). `PUT /api/customers/{cid}` (`customers_router.py:304-311`) menjalankan `$set` dari dump model, sehingga sales bisa menandai KYC terverifikasi.
- **Pengajuan KPR.** `GET /api/financing` (`routers/financing_router.py:27`) hanya difilter org, sehingga sales dengan `view_own` melihat semua pengajuan KPR.
- **Portal.** `/api/portal/me` mengembalikan NIK dan NPWP. Bersama R3-01, data ini terbuka bagi siapa saja.
- **Pola yang lebih luas.** Ada 60 handler dengan `$set` dari variabel atau `**`. Sebagian besar memakai model Pydantic, tetapi model `*Update` mencampur field status dan field isian.

**Bukti dinamis.**
- **T17:** sales `GET /api/customers` → 8 dari 8 pelanggan, 8 di antaranya dengan NIK, beserta kunci sensitif lengkap.
- **T16:** sales `PUT /api/customers/{id}` dengan `{"kyc_status": "verified"}` → 200 (`submitted` → `verified`).

**Dampak.**
- Pelanggaran minimisasi data. Sales yang keluar dari perusahaan bisa membawa seluruh basis NIK, NPWP, dan penghasilan.
- Kontrol KYC (pemisahan tugas antara sales dan legal/finance) bisa dilewati.

**Akar masalah.**
- **Teknis:** handler mengembalikan dokumen Mongo mentah tanpa response model. DTO update dibuat dari "semua field yang bisa diedit di form".
- **Desain:** tidak ada klasifikasi field (umum / pribadi / spesifik) dan tidak ada proyeksi per peran. `view_own` dan `view_all` hanya mengatur baris, tidak kolom.
- **Proses:** tidak ada DPIA (UU PDP Pasal 34), padahal pemrosesan data keuangan dan identitas berskala besar termasuk berisiko tinggi.

**Kontrol ideal.**
- Response model per peran: daftar hanya memuat ringkasan (nama, kontak bermasker, status), dan detail sensitif hanya lewat endpoint detail yang diaudit.
- Field sensitif disamarkan secara bawaan (NIK `••••••••••••0001`), dengan "tampilkan" eksplisit yang dicatat.
- Field status KYC hanya bisa diubah lewat endpoint transisi khusus dengan izin `kyc:verify`.

**Perbaikan konkret.**
1. Keluarkan `kyc_status` dari `CustomerUpdate`, lalu buat `POST /customers/{id}/kyc/verify` (peran legal/finance, diaudit).
2. Tambahkan `response_model=CustomerListItem` untuk daftar, dengan proyeksi `{"nik":0,"npwp":0,"spouse_nik":0,"monthly_income":0,"kyc_files":0}` kecuali peran tertentu.
3. Terapkan `scope_query` di `/financing`, dan tinjau ulang `customers: view_all` untuk sales menjadi `view_own` (via deal atau lead `assigned_to`).
4. Portal `/me` cukup mengembalikan NIK dan NPWP bermasker.
5. Catat audit untuk setiap akses detail data spesifik (R3-10).

**Kaitan:** C-B11 (UU PDP belum dimodelkan).

---

### R3-10 · Force delete menghapus permanen catatan keuangan dan pajak; cakupan audit log tidak merata dan tidak tahan rusak — **Tinggi**

**Penalaran severity.** Secara CVSS (`PR:H/I:H/A:H`) sekitar 6,5. Dinaikkan ke Tinggi karena dampak regulasi: catatan pembukuan wajib disimpan 10 tahun, dan jejak audit tidak bisa dipercaya.

**Standar.**
- ASVS 7.1.3 (mencatat event keamanan dan transaksi bernilai tinggi), 7.2.2 (kegagalan authz dicatat), 7.3.3 (log tahan perubahan), 8.3.5 (akses data sensitif diaudit).
- OWASP Logging Cheat Sheet.
- UU PDP Pasal 31 (rekam seluruh kegiatan pemrosesan).
- UU KUP Pasal 28 ayat (11) dan UU 8/1997 (dokumen pembukuan disimpan 10 tahun).

**Bukti statis.**
- **Force delete.** `force_delete.delete_deal_cascade` (`force_delete.py:74-121`) melakukan **hard delete** atas `journal_entries`, `receipts`, `tax_records`, `contracts`, `contract_liabilities`, `ar_invoices`, `unit_handovers`, `activities`, dan `events` (difilter org).
- **Audit log biasa.** `rbac.audit_log` (`rbac.py:496-497`) hanyalah `insert_one` biasa ke `audit_logs`, tanpa hash-chain, tanpa koleksi append-only, dan tanpa penyalinan ke luar DB. Koleksi ini bisa di-restore atau ditimpa (R3-04).
- **Cakupan audit langsung** (heuristik, `audit_cov.py`):

  | Router | Handler tulis yang memanggil `audit_log` |
  |---|---|
  | `documents_router` | 0/3 |
  | `commissions_router` | 0/3 |
  | `financing_router` | 0/4 |
  | `portal_router` | 0/7 |
  | `files_router` | 0/1 |
  | `leads_router` | 1/11 |
  | `customers_router` | 1/4 |
  | `ar_router` | 2/8 |
  | **Total** | **291/560** |

- **Akses baca tidak dicatat.** Tidak ada audit untuk akses baca data sensitif (unduh KTP, daftar NIK, ekspor), dan tidak ada audit untuk kegagalan otorisasi.

**Bukti dinamis.**
- **T25:** force-delete deal oleh owner → terhapus permanen `journal_entries` 1, `contracts` 1, `ar_invoices` 1, `receipts` 1, `contract_liabilities` 1, `tax_records` 3, `unit_handovers` 1, `tasks` 1, `notifications` 13, `events` 3, `deals` 1. Yang tersisa hanya **satu** entri audit `force_delete`.
- **T23/T26:** audit log bisa dihapus dan ditulis ulang lewat restore.

**Dampak.**
- Jejak transaksi dan pajak hilang, sehingga kepatuhan perpajakan terancam (pemeriksaan bukti permulaan bila pembukuan tidak disimpan).
- Penyalahgunaan oleh orang dalam tidak bisa dibuktikan.
- Kewajiban UU PDP (rekam pemrosesan dan respons insiden) tidak bisa dipenuhi.

**Akar masalah.**
- **Teknis:** cascade delete fisik, dan audit dipanggil manual per handler.
- **Desain:** model akuntansi tidak memakai pola *reversal/void* untuk catatan yang sudah diposting. Audit diperlakukan sebagai fitur opsional, bukan efek samping wajib lapisan data.
- **Proses:** tidak ada kebijakan retensi catatan keuangan dalam desain fitur "hapus paksa".

**Kontrol ideal.**
- Catatan yang sudah diposting (jurnal, kwitansi, faktur pajak) **tidak pernah dihapus**. Pembatalan dilakukan dengan jurnal pembalik dan status `void`, dengan alasan dan persetujuan.
- Audit dibuat otomatis di lapisan data untuk setiap tulis koleksi bernilai, dan untuk baca data spesifik.
- Log append-only: koleksi dengan validator yang menolak update/delete bagi user aplikasi, hash-chain `prev_hash`, dan ekspor berkala ke penyimpanan WORM.

**Perbaikan konkret.**
1. Ubah `delete_deal_cascade` agar menolak deal yang sudah memiliki jurnal, kwitansi, atau pajak terposting. Sediakan `void` + reversal (pola `deal_cancel` + jurnal balik).
2. Buat `audit_logs` append-only:
   - user DB aplikasi tanpa hak `remove`/`update` pada koleksi itu (Mongo RBAC), atau
   - koleksi terpisah di DB lain;
   - tambahkan `seq` dan `hash = sha256(prev_hash + entri)`, lalu verifikasi harian.
3. Buat dekorator atau middleware audit untuk semua handler tulis, plus event `data_access` untuk unduhan KYC/SLIK, ekspor, dan backup.
4. Catat 401/403 dan percobaan OTP gagal.

**Kaitan:** E-30, AM-7, R3-04.

---

### R3-11 · Manajemen sesi: tanpa pencabutan token, token di URL dan `localStorage`, sandi minimal 6, tanpa lockout — **Sedang**

**Penalaran severity.** Sekitar 5,x per butir. Sedang karena memperbesar dampak R3-07 dan R3-08.

**Standar.**
- OWASP API2:2023.
- ASVS 2.1.1 (≥12 karakter), 2.2.1, 3.1.1 (token tidak di URL), 3.3.1 (logout membatalkan sesi), 3.3.3 (sesi lain dihentikan setelah ganti sandi), 3.5.2, 8.2.2, 8.3.1 (data sensitif di body atau header, bukan query).

**Bukti statis.**
- **Masa berlaku dan pencabutan.** `security.py:40-41`: access token 24 jam dan refresh 7 hari. Tidak ada `jti` atau daftar pencabutan.
  - Logout (`routers/auth_router.py:174`) hanya menghapus cookie.
  - Ganti sandi tidak mencabut token.
- **Kekuatan sandi dan lockout.** `new_password` minimal 6 karakter (`auth_router.py:132`). Login (`:94`) tanpa rate limit atau lockout.
- **Token di URL.** Token diterima lewat query di:
  - `files_router` (`?auth=`);
  - `portal_security.py:52` (`?auth=`);
  - SSE dan WebSocket (`routers/realtime_router.py:44,81`, `token=`);
  - enam tempat di frontend (`utils/portalDownload.js`, `DocChecklist.js`, `CustomerSummaryTab.js`, dll.).
- **Log Caddy.** Caddy mencatat URI lengkap ke `/data/access.log` (`deploy/Caddyfile:22-23`), jadi token di query ikut tercatat. Ini dugaan kuat: secara bawaan Caddy hanya menyamarkan header kredensial, tidak query.

**Bukti dinamis.**
- **T01:** 25 login salah → semuanya 401 tanpa 429, dan login benar sesudahnya tetap → 200.
- **T03:** token tetap berlaku setelah logout (`/auth/me` 200).
- **T04:** token lama tetap berlaku setelah ganti sandi (200).
- **T15/T18:** token di `?auth=` diterima, dan log httpx in-process mencatat URL beserta tokennya.

**Dampak.**
- Token yang bocor (lewat log, riwayat browser, header `Referer`, atau XSS) tetap berlaku hingga 24 jam atau 7 hari dan tidak bisa dicabut.
- Brute force atau credential stuffing pada login staf tidak dihambat.

**Akar masalah.**
- **Teknis:** JWT stateless tanpa daftar pencabutan.
- **Desain:** `<img>` dan `<a>` butuh autentikasi, dan solusinya token di URL, bukan URL bertanda tangan atau cookie.
- **Proses:** tidak ada standar sesi tertulis.

**Kontrol ideal.**
- Access token pendek (≤15 menit) di cookie `HttpOnly`, dengan refresh token berotasi yang disimpan server-side dan bisa dicabut.
- `token_version` per user, dinaikkan saat logout-all atau ganti sandi.
- Lockout bertahap, MFA untuk peran admin, dan sandi ≥12 karakter yang dicek terhadap daftar sandi bocor.

**Perbaikan konkret.**
1. Tambahkan `users.token_version` dan klaim `tv` di JWT. `get_current_user` menolak bila tidak cocok. Naikkan versi saat logout, ganti sandi, dan reset oleh admin.
2. Limiter login per akun dan IP (mis. 10 per 15 menit, lalu backoff).
3. Ubah `min_length` menjadi 12.
4. SSE/WS memakai tiket sekali pakai berumur 30 detik, bukan token sesi.
5. Konfigurasi Caddy: `log { format filter { request>uri query { delete auth delete token } } }`, atau hilangkan kebutuhan token di query sama sekali (R3-07).

**Kaitan:** R3-07, R3-08.

---

### R3-12 · Webhook lead tanpa autentikasi, verifikasi WA "gagal-terbuka", `ORG_ID` hardcoded, dan formula injection pada ekspor — **Sedang**

**Penalaran severity.** Vektornya `AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:L/A:L`, sekitar 6,5.

**Standar.**
- OWASP API4:2023 (konsumsi sumber daya tak terbatas), API6:2023 (alur bisnis sensitif), API8:2023.
- ASVS 1.14.x dan 13.1.x (autentikasi antar-layanan), 5.3.x (encoding keluaran).
- OWASP CSV Injection guidance.
- UU PDP Pasal 16(2) dan 38 (data masuk tanpa dasar).

**Bukti statis.**
- **Webhook lead terbuka.** `POST /api/webhooks/meta-lead` (`routers/webhooks_router.py:94`), `/google-lead` (`:162`), `/tiktok-lead` (`:167`), dan `/web` tidak memakai tanda tangan, token, maupun rate limit. Semuanya ditulis ke `ORG_ID` konstanta (`:37,58,84,…`).
- **Verifikasi WA gagal-terbuka.**
  - `/webhooks/wa`: `wa_inbound.verify_signature` mengembalikan `None` bila `app_secret` kosong (`wa_inbound.py:37-38`). Router hanya menolak bila hasilnya `False` (`webhooks_router.py:127`), sehingga payload tanpa tanda tangan diterima.
  - Payload non-Meta jatuh ke `_capture` tanpa autentikasi (`:122-123`).
- **Ekspor Excel.** `data_mgmt_full_schema.to_cell` (`:117-135`) tidak menetralkan nilai yang diawali `=`, `+`, `-`, atau `@`. Telah diverifikasi bahwa openpyxl menyimpan string berawalan `=` sebagai formula (`data_type 'f'`).
- **Pembanding yang benar.** `public_router` dan `legal_router` punya limiter 429, dan webhook partner memakai token.

**Bukti dinamis.**
- **T20:** tanpa autentikasi, `POST /webhooks/web` dan `/webhooks/meta-lead` → 200, dan 2 lead tercipta.

**Dampak.**
- Spam atau peracunan pipeline lead, termasuk data pribadi pihak ketiga tanpa persetujuan.
- Pemborosan kuota WA atau AI bila lead memicu otomasi.
- Pada multi-org, semua lead masuk ke org default (E-24).
- Ekspor yang dibuka di Excel bisa mengeksekusi formula, termasuk DDE atau eksfiltrasi via `HYPERLINK`.

**Akar masalah.**
- **Teknis:** verifikasi bersifat opsional.
- **Desain:** webhook tidak dipetakan ke tenant (tidak ada endpoint atau secret per org).
- **Proses:** tidak ada checklist integrasi pihak ketiga.

**Kontrol ideal.**
- Setiap webhook diverifikasi: HMAC penyedia (Meta `X-Hub-Signature-256`, token Google Ads lead form) atau secret path per org. Gagal-tertutup bila secret belum diset.
- Rate limit dan ukuran body maksimal.
- Ekspor menetralkan sel berawalan karakter formula.

**Perbaikan konkret.**
1. Ubah menjadi `if sig_ok is not True: 403` (kecuali mode dev eksplisit).
2. Untuk meta-lead, google-lead, tiktok-lead, dan web: buat `/webhooks/{provider}/{org_token}` dengan token acak per org (hash disimpan), plus verifikasi tanda tangan penyedia bila tersedia.
3. Terapkan limiter yang sama dengan `public_router`.
4. `to_cell`: bila `str` diawali `('=','+','-','@','\t','\r')`, tambahkan prefiks `'`.

**Kaitan:** E-24.

---

### R3-13 · Manajemen kunci: satu `JWT_SECRET` untuk tiga fungsi, kunci Fernet diturunkan dari situ, dekripsi gagal senyap — **Sedang**

**Penalaran severity.** Bersifat amplifier: satu kebocoran `JWT_SECRET` berarti bisa memalsukan token staf dan portal **sekaligus** mendekripsi kredensial pihak ketiga yang tersimpan.

**Standar.**
- ASVS 6.4.1 (secret manager), 6.4.2 (material kunci tidak terekspos), 6.2.1 (modul kripto gagal dengan aman), 2.9.x.
- NIST SP 800-57 Part 1 Rev. 5 §5.2 (satu kunci untuk satu tujuan) dan pengaturan kriptoperiode atau rotasi.

**Bukti statis.**
- **Kunci Fernet turunan JWT.** `wa_gateway._fernet` (`wa_gateway.py:36-38`) membentuk kunci dari `base64(sha256(JWT_SECRET))`. Kunci ini dipakai mengenkripsi token WA Cloud dan kredensial channel.
- **Satu rahasia untuk tiga fungsi.** `security.get_jwt_secret()` dipakai untuk JWT staf, dan `portal_security` memakai rahasia yang sama untuk JWT portal (dibedakan hanya lewat klaim `type`).
- **Dekripsi gagal senyap.** `decrypt` mengembalikan `""` saat gagal (`:45-54`), sehingga kesalahan kunci terlihat seperti kredensial kosong. Ini bisa memicu fallback ke mode simulasi, yang lalu memunculkan `dev_code` (R3-01).
- **Tanpa rotasi.** Tidak ada `kid` atau rotasi kunci.
- **Positif:** `JWT_SECRET` tanpa fallback (`os.environ[...]`), algoritma dikunci ke HS256, dan secret webhook disimpan sebagai sha256.

**Dampak.**
- Rotasi `JWT_SECRET` (mis. setelah insiden) membuat semua kredensial terenkripsi tidak bisa dibaca lagi. Akibatnya tim cenderung **tidak merotasi**.
- Kompromi satu nilai berarti kompromi total.

**Akar masalah.**
- **Teknis:** "pakai rahasia yang sudah ada" demi kemudahan.
- **Desain:** tidak ada hierarki kunci (KEK/DEK).
- **Proses:** tidak ada prosedur rotasi.

**Kontrol ideal.**
- Kunci terpisah: `JWT_STAFF_KEY`, `JWT_PORTAL_KEY`, `DATA_ENCRYPTION_KEY` (DEK dibungkus KEK dari KMS atau env).
- Fernet atau MultiFernet dengan `kid` untuk rotasi.
- Kegagalan dekripsi dicatat sebagai error dan memblokir operasi, bukan berubah diam-diam menjadi simulasi.

**Perbaikan konkret.**
1. Tambahkan env `DATA_ENCRYPTION_KEYS` (daftar, untuk MultiFernet), lalu migrasikan: dekripsi dengan kunci lama dan enkripsi ulang dengan kunci baru.
2. Tambahkan `PORTAL_JWT_SECRET` dan header `kid` pada JWT.
3. `decrypt` melempar `DecryptionError`, dan pemanggilnya menandai channel `misconfigured`.
4. Saat startup di produksi, tolak bila kunci-kunci itu kosong atau sama.

**Kaitan:** R3-01, R3-15.

---

### R3-14 · AI (Claude API): masking PII tidak lengkap, prapemeriksaan KPR tanpa cek persetujuan di jalur staf, transfer lintas negara, artefak AI lintas org — **Sedang**

**Penalaran severity.** Sedang. Yang dikirim adalah data spesifik ke pemroses pihak ketiga di luar negeri. Dampak langsungnya bergantung pada kontrak pemroses, tetapi kewajiban UU PDP tetap berlaku.

**Standar.**
- UU PDP Pasal 16(2) (minimisasi), 20(2) (persetujuan eksplisit), 34 (DPIA), 51 (pemroses mengikuti instruksi pengendali), 56 (transfer lintas negara hanya ke tingkat pelindungan setara atau lebih tinggi, atau dengan pengaman yang memadai).
- OWASP API10:2023 (konsumsi API pihak ketiga) dan ASVS 8.3.x.

**Bukti statis.**
- **Masking tidak lengkap.** `ai/pii.py:10` memasker berdasarkan kunci `nik|rekening|no_rek|account|^va$|va_number|virtual` ditambah pola teks UUID, email, telepon (hanya bila `mask_phone=True`), dan deret 10–18 digit. `ai/tools/registry.py:187` hanya memanggil `mask(..., mask_phone=ctx.web_research)`, sehingga telepon **tidak** dimasker pada mode normal.
- **Prapemeriksaan KPR tanpa cek persetujuan.** `ai/kpr_precheck.py` mengirim **gambar** KTP, KK, slip gaji, dan rekening koran ke Claude. Jalur staf `routers/ai_kpr_router.py:42` tidak memeriksa persetujuan, sedangkan jalur WA memakai `ai/consent.py` (opt-in dokumen). Hasil disimpan dengan NIK 4 digit terakhir dan nomor rekening bermasker, dan ini sudah baik.
- **Retensi.** Koleksi `ai_*` (percakapan, identitas, consent) tidak punya retensi, dan purge melewatkannya (E-30). Hanya `ai_jobs` yang ber-TTL dengan tipe Date yang benar (`ai/indexes.py:15`).
- **Artefak AI lintas org (dugaan).** `GET /api/ai/artifacts/{id}/{kind}` (`routers/ai_router.py:232-236`) mencari `ai_artifacts` by-id tanpa `org_id`, dan `owner`/`super_admin` (EXEMPT_ROLES) dibebaskan dari cek pembuat. Owner org lain bisa mengunduh laporan AI bila tahu id-nya. Belum diuji dinamis.
- **Positif.** `ai/web_research.py` punya detektor PII sebelum kueri keluar, dan `internal_api` memanggil endpoint dengan token user (tidak melebihi hak user).

**Bukti dinamis (uji unit sintetis).** `pii.mask` pada record sintetis:
- `nik`, `spouse_nik`, `npwp` tanpa format, dan email dimasker.
- `npwp` berformat titik/strip, `monthly_income`, `address`, `phone`, dan `name` **lolos apa adanya**.

**Dampak.**
- NPWP, penghasilan, alamat, dan telepon pelanggan terkirim ke penyedia AI di luar negeri tanpa dasar persetujuan yang terdokumentasi pada jalur staf.
- Data AI menumpuk tanpa batas waktu.

**Akar masalah.**
- **Teknis:** masking berbasis daftar kunci (deny-list), bukan berbasis klasifikasi.
- **Desain:** tidak ada katalog field PII yang bisa dipakai bersama oleh AI, ekspor, dan log.
- **Proses:** belum ada DPIA atau perjanjian pemrosesan (DPA) dan dokumentasi transfer lintas negara.

**Kontrol ideal.**
- Allow-list field yang boleh dikirim ke LLM per tool, dan sisanya dimasker.
- Persetujuan eksplisit per tujuan (prapemeriksaan KPR) yang dicatat dan dicek di **semua** jalur.
- DPA dengan penyedia, catatan transfer lintas negara (Pasal 56), retensi `ai_*` (mis. 90 hari) dengan TTL Date, dan penghapusan ikut dalam erasure subjek.

**Perbaikan konkret.**
1. Perluas `_KEY_RX` dengan `npwp|income|gaji|penghasilan|address|alamat|phone|hp|wa|tanggal_lahir|birth`, normalisasi NPWP berformat, dan `mask_phone=True` sebagai bawaan.
2. Di `ai_kpr_router`, wajibkan `consent.has(customer_id, "kpr_docs")` sebelum mengirim gambar.
3. Tambahkan TTL Date untuk `ai_messages` dan `ai_conversations`, lalu masukkan ke purge (E-30).
4. `download_artifact`: tambahkan `"org_id": org_of(user)`.

**Kaitan:** E-30, C-B11.

---

### R3-15 · Siklus hidup data pribadi belum memenuhi UU PDP: tanpa enkripsi field, retensi, eksekusi penghapusan, dan prosedur insiden — **Sedang**

Risiko kepatuhannya **tinggi**: Pasal 57 mengatur sanksi administratif hingga 2% pendapatan tahunan.

**Penalaran severity.** Bukan celah yang langsung bisa dieksploitasi, melainkan ketiadaan kontrol yang memperbesar dampak setiap temuan di atas dan menimbulkan pelanggaran kewajiban hukum.

**Standar.**
- UU PDP Pasal 16(2) (penghapusan setelah retensi), 31 (rekam pemrosesan), 35 dan 39 (keamanan), 43 (penghapusan atas permintaan atau bila tidak lagi diperlukan), 44 (pemusnahan setelah retensi), 46(1) (notifikasi kegagalan pelindungan ≤3×24 jam kepada subjek dan lembaga), 47 (akuntabilitas), 53 (DPO), 56 (transfer lintas negara).
- ASVS 8.1.x, 8.3.8, 6.1.1 (data teregulasi dienkripsi saat disimpan).

**Bukti statis.**
- **Tanpa enkripsi tingkat field.** NIK, NPWP, `monthly_income`, rekening (agen/mitra `bank_account`, vendor, subkon, `bank_accounts`), dan berkas KYC/SLIK (`file_blobs` base64) disimpan polos. Untuk prototipe, lihat juga C-A14.
- **Infrastruktur (dugaan).** Mongo di jaringan docker internal tanpa autentikasi atau TLS. Enkripsi disk tidak bisa diverifikasi dari repo.
- **TTL yang tidak berfungsi.** `server.py:205` membuat TTL 30 hari di `wa_webhook_events.received_at`, tetapi `received_at` diisi `now_iso()` yang berupa **string** (`webhooks_router.py:135`, `core_utils.py:14`). Menurut dokumentasi MongoDB, dokumen dengan field TTL non-Date **tidak pernah kedaluwarsa**. Payload WA mentah (nomor, isi pesan) di koleksi ini tersimpan selamanya.
- **Retensi kosong di tempat lain.** `messages`, `portal_otps` (OTP kedaluwarsa tetap tersimpan sampai diminta ulang), `audit_logs`, snapshot backup, dan `ai_*` tidak punya kebijakan retensi.
- **Penghapusan atas permintaan hanya tiket.** `POST /api/legal/public/deletion-requests` dan `PATCH /deletion-requests/{rid}` (`routers/legal_router.py:68,108`) hanya mencatat dan mengubah status. Tidak ada eksekusi penghapusan atau anonimisasi lintas koleksi, berkas, backup, dan `ai_*`.
- **Penyimpanan berkas pihak ketiga.** `STORAGE_PROVIDER` alternatif (object store Emergent) adalah pihak ketiga, sehingga perlu perjanjian pemroses (Pasal 51) dan kajian lokasi data (Pasal 56).
- **Log.** `wa_gateway` mencatat nomor telepon di log aplikasi, dan Caddy mencatat URI lengkap (R3-11).
- **Tidak ada runbook insiden** di `docs/` atau `deploy/` untuk deteksi, triase, dan notifikasi 3×24 jam.

**Bukti dinamis.** Tidak dijalankan untuk TTL, karena tugas latar TTL berjalan setiap 60 detik dan perilakunya terdokumentasi resmi (lihat sumber). Statusnya: terbukti dari kode dan dokumentasi.

**Akar masalah.**
- **Teknis:** tipe tanggal disimpan sebagai string, dan tidak ada lapisan enkripsi.
- **Desain:** tidak ada data inventory atau klasifikasi (AR-4), sehingga retensi dan penghapusan tidak bisa diotomasi.
- **Proses:** belum ada fungsi DPO, ROPA (rekam pemrosesan), DPIA, atau runbook insiden.

**Kontrol ideal.**
- Katalog data pribadi per koleksi dan field: kategori, dasar hukum, tujuan, retensi, dan pemroses.
- Enkripsi field untuk data spesifik, dengan blind index untuk pencarian NIK. Pilihannya MongoDB CSFLE/Queryable Encryption, atau Fernet aplikasi dengan DEK terpisah.
- TTL bertipe Date dan job retensi.
- Alur erasure yang menyentuh semua koleksi, berkas, dan `ai_*`, dengan pengecualian legal (pembukuan 10 tahun → pseudonimisasi, bukan hapus). Backup kedaluwarsa sesuai retensi.
- Runbook insiden dengan jam mulai, penanggung jawab, templat notifikasi ke subjek dan lembaga, serta latihan berkala.

**Perbaikan konkret.**
1. Simpan `received_at_dt: datetime` dan pindahkan TTL ke field itu. Lakukan backfill dan hapus event lama.
2. TTL Date untuk `portal_otps` (`expires_dt`), `messages` sensitif, `ai_*`, dan `data_backups`.
3. Buat modul `pdp_erasure.py` yang memakai katalog koleksi (gabungkan dengan perbaikan AM-7 dan E-30), dipicu dari deletion request yang disetujui.
4. Enkripsi `nik`, `npwp`, `spouse_nik`, `monthly_income`, dan nomor rekening, dengan `nik_hash` HMAC untuk pencarian.
5. Aktifkan autentikasi Mongo (user aplikasi dengan hak minimum) dan TLS internal.
6. Tulis ROPA, DPIA, runbook insiden 3×24 jam, dan tunjuk DPO bila memenuhi kriteria Pasal 53.

**Kaitan:** C-B11, C-A14, E-30.

---

### R3-16 · `$regex` dari input tanpa escape di enam router — **Rendah**

**Standar.** ASVS 5.3.4 (kueri NoSQL diparameterisasi), OWASP WSTG-INPV-05.6 (NoSQL injection), API4:2023 (ReDoS).

**Bukti statis.** Parameter `q` diteruskan langsung ke `$regex` di:
- `routers/gl_router.py:70`
- `fund_request_router.py:42`
- `permits_router.py:92`
- `subcon_router.py:56`
- `bank_router.py:132`
- `vendors_router.py:44`

Sebagai pembanding, `listing.apply_search` (`listing.py:58`) dan `activity_router` sudah memakai `re.escape`.

**Bukti dinamis.**
- **T21:** GL `q=.*` mengembalikan 47 jurnal, sedangkan literal `.*` mengembalikan 0. Semantik regex bocor ke input.
- Pola metakarakter selesai dalam 5 ms pada data kecil. **ReDoS (dugaan)** di data besar.
- **Kontrol:** objek operator (`{"$ne":…}`) di login staf dan portal ditolak Pydantic (400). Injeksi operator **tidak** terbukti.

**Dampak.** Pencarian melebar dalam tenant dan potensi beban CPU. Tidak ada bypass lintas tenant karena filter org tetap ada.

**Akar masalah.** Helper aman (`apply_search`) sudah ada, tetapi tidak diwajibkan.

**Perbaikan.** Pakai `listing.apply_search` di keenam router, set `maxTimeMS` pada kueri pencarian (saat ini tidak ada pemakaian `max_time_ms` sama sekali), dan tambahkan uji AST.

---

### R3-17 · Default CORS `*` dengan kredensial, dan header keamanan belum lengkap — **Rendah**

**Standar.** ASVS 14.5.3 (allow-list origin ketat), 14.4.3 (CSP), API8:2023.

**Bukti.**
- `server.py:590-592` memakai `allow_origins=os.environ.get("CORS_ORIGINS","*")` dengan `allow_credentials=True`. Starlette lalu **memantulkan** origin apa pun.
- **T22:** origin jahat dipantulkan, dengan `Access-Control-Allow-Credentials: true`.
- Produksi lewat `compose.instance.yml:39-40` sudah menyetel origin domain dan `COOKIE_SECURE`, sehingga dampaknya hanya pada instance yang lupa diset.
- Caddy belum memasang CSP atau HSTS eksplisit.

**Perbaikan.** Tanpa `CORS_ORIGINS`, aplikasi menolak start di produksi. Bawaan dev adalah `http://localhost:3000`. Tambahkan CSP (`default-src 'self'`; sesuaikan untuk aset) dan HSTS di Caddy.

---

### R3-18 · Hardening lain: SSRF gateway tidak resmi, token `doc_share` polos, komentar activity lintas org — **Rendah**

**Standar.** API7:2023 SSRF, ASVS 12.6.1, 2.10.x, 4.2.1.

**Bukti dan perbaikan.**
- **SSRF (admin saja, dugaan).** `wa_channels` menerima `base_url` gateway WA tidak resmi berupa http(s) apa pun, sehingga admin tenant bisa membuat server memanggil alamat internal, mis. `http://mongo:27017` atau metadata cloud. **Perbaikan:** allow-list skema dan host, tolak IP privat, link-local, dan loopback setelah resolusi DNS.
- **Token `doc_share` polos.** `doc_share.py` membuat token dengan `secrets.token_urlsafe(24)`, TTL 14 hari, dan bisa dicabut (baik), tetapi token disimpan **polos**. Bila DB bocor, semua tautan aktif bisa dipakai. **Perbaikan:** simpan `sha256(token)` saja.
- **Komentar activity (dugaan).** Handler komentar activity mengakses activity by-id tanpa scope pada akses pertama (`first_access.py`). **Perbaikan:** tambahkan filter `org_id` dan scope pemilik.

---

## 3. Inventaris data pribadi dan pemetaan UU PDP

Kategori mengikuti UU PDP Pasal 4: **U** = umum, **S** = spesifik (termasuk data keuangan pribadi). "Enkripsi" berarti enkripsi tingkat aplikasi atau field.

| Koleksi / lokasi | Field pribadi | Kat. | Enkripsi | Retensi saat ini | Siapa yang bisa baca (temuan) | Ke pihak ketiga |
|---|---|---|---|---|---|---|
| `customers` | nama, telepon, email, alamat, `nik`, `npwp`, `spouse_nik`, `monthly_income`, `kyc_files` | U+S | Tidak | Tanpa batas | Semua sales di org (R3-09) | AI (sebagian tidak dimasker, R3-14) |
| `leads` (+ bukti SLIK iDeb sebagai berkas) | kontak, kebutuhan, skor, **iDeb SLIK** | U+S | Tidak | Tanpa batas | `files:view_all` banyak peran (R3-07) | Meta/Google/TikTok (sumber) |
| `financing_apps` / KPR | penghasilan, status bank, dokumen | S | Tidak | Tanpa batas | Sales tanpa scope (R3-09) | Bank (manual), AI precheck |
| `files` / `file_blobs` / object store | KTP, KK, slip gaji, rekening koran, iDeb | S | Tidak | Tanpa batas | Semua staf terautentikasi (R3-07) | Emergent (bila dipakai) |
| `portal_users` | telepon, email, `customer_id` | U | Tidak | Tanpa batas | Via R3-01 | – |
| `portal_otps` | kode OTP **polos** | Rahasia | Tidak | Hingga ditimpa | – | WA |
| `messages`, `conversations`, `wa_contacts` | isi pesan, nomor, **OTP** | U (+rahasia) | Tidak | Tanpa batas | `inbox:view` tanpa scope (R3-06) | WA Cloud/gateway |
| `wa_webhook_events` | payload WA mentah | U | Tidak | **TTL rusak, selamanya** (R3-15) | Admin | – |
| `agents`/`partners`, `vendors`, `subcontractors`, `bank_accounts` | NIK, NPWP, rekening | S | Tidak | Tanpa batas | Sesuai matriks | – |
| `users` | nama, email, `password_hash` | U | Hash bcrypt | Tanpa batas | Owner via backup (R3-04) | – |
| `ai_conversations`, `ai_messages`, `ai_identity`, `ai_consents`, `ai_kpr_*` | percakapan, ringkasan dokumen, consent | U+S | Tidak | Tanpa batas (E-30) | Peran AI | **Anthropic (luar negeri)**, Pasal 56 |
| `audit_logs` | aktor, entitas, meta | U | Tidak | Tanpa batas, bisa dihapus (R3-04) | owner, legal_admin, finance | – |
| `data_backups` + berkas di `BACKUP_DIR` + `mongodump` | **semua di atas**, termasuk hash sandi | U+S | Tidak | Snapshot tanpa batas; dump 14 hari | Owner (unduh JSON) | – |
| `doc_share` | token tautan polos | Rahasia | Tidak | 14 hari | – | Penerima tautan |
| Log Caddy dan aplikasi | URI dengan token, nomor telepon | U+rahasia | Tidak | Tidak diatur | Operator | – |

**Kewajiban UU PDP yang belum didukung sistem:**
- Rekam pemrosesan / ROPA (Pasal 31).
- Hak akses dan salinan data dalam 3×24 jam (Pasal 32). Belum ada ekspor per subjek.
- Perbaikan data dalam 3×24 jam (Pasal 30). Bisa dilakukan manual.
- Penghapusan dan pemusnahan (Pasal 43-44). Baru berupa tiket.
- Notifikasi kegagalan pelindungan 3×24 jam (Pasal 46). Belum ada runbook atau deteksi.
- DPIA untuk pemrosesan data spesifik berskala besar dan otomatis (Pasal 34).
- DPO (Pasal 53).
- Pengawasan pemroses (Pasal 37, 51), yaitu Anthropic, Emergent, dan penyedia WA.
- Transfer lintas negara (Pasal 56).

---

## 4. Kontrol yang sudah baik

- **Tenant diambil dari identitas di DB, bukan dari request.** `org_id` dibaca dari rekaman user, dan `active_org_id` hanya berlaku untuk `super_admin` (`security.apply_org_context`). Ini sesuai Multi-Tenant Cheat Sheet.
- **`customers_router` sudah menjawab 404 untuk objek tenant lain** (kontrol C01). Daftar orgs juga ber-scope benar.
- **Pydantic menolak objek operator NoSQL** di login staf dan portal (T21). `listing.apply_search` dan `activity_router` sudah melakukan escape regex.
- **Pagination dibatasi 200** lewat `parse_pagination` (3 handler tanpa batas kasatmata).
- **`JWT_SECRET` tanpa fallback**, algoritma HS256 dikunci, dan secret webhook disimpan sebagai sha256.
- **Token `doc_share` kuat** (`secrets.token_urlsafe(24)`), dengan TTL 14 hari dan bisa dicabut.
- **Portal setelah login sudah ber-scope pemilik** (dokumen, kwitansi, deal pembeli sendiri), dan OTP sekali pakai dengan kedaluwarsa 10 menit.
- **AI cukup terkendali.** `internal_api` memakai token user (tidak melebihi hak), `web_research` punya detektor PII, KPR precheck menyimpan NIK 4 digit dan rekening bermasker, dan jalur WA meminta opt-in dokumen.
- **Compose produksi sudah benar di beberapa hal:** `ENV=production`, CORS ke domain, `COOKIE_SECURE=true`, dan `/docs` dimatikan. Caddy memasang `nosniff` dan `Referrer-Policy`.
- **Endpoint publik dan legal punya limiter 429**, dan webhook partner memakai token.
- **Batas unggahan 15 MB** (`storage.MAX_FILE_BYTES`).

---

## 5. Penerapan regulasi OJK/BI

- **Estora tidak memproses pembayaran** (bukan PJP atau penerbit uang elektronik). Pembayaran dicatat dari bukti transfer atau rekonsiliasi bank. **PBI 22/23/2020 (Sistem Pembayaran) dan POJK terkait PJP tidak berlaku langsung saat ini.**
- Meski begitu, data berikut adalah **data keuangan pribadi** (UU PDP Pasal 4(2) huruf f), sehingga berlaku kewajiban data spesifik: DPIA, keamanan, dan akses minimal:
  - bukti bayar
  - nomor rekening pembeli, agen, dan vendor
  - slip gaji dan rekening koran
  - **iDeb SLIK**
- **SLIK.** POJK 18/POJK.03/2017 (diubah POJK 64/POJK.03/2020 dan POJK 11 Tahun 2024) membatasi penggunaan informasi debitur. Pemakaian iDeb oleh pengembang (diperoleh dari calon pembeli sendiri) dan penyimpanannya di CRM **perlu verifikasi hukum**, khususnya ketentuan persetujuan dan tujuan penggunaan. Pasal persisnya belum dikonfirmasi dalam audit ini. Secara teknis, iDeb harus diperlakukan sebagai dokumen KYC paling sensitif (R3-07).
- **Dompet atau saldo di prototipe** (C-A14/C-B) bisa masuk rezim izin BI bila menyimpan dana (dugaan, di luar cakupan).

---

## 6. Akar masalah lintas temuan dan arsitektur target

| Lapis | Kondisi sekarang | Target (standar) |
|---|---|---|
| **Akses data** | `db.<koleksi>` langsung dari 119 router, dan `org_id` per pemanggil (AM-5) | `TenantRepo(org)` sebagai satu-satunya pintu. `org_id` diinjeksi ke setiap filter dan setiap dokumen baru. Router dilarang mengimpor `db`, dan ini ditegakkan uji AST. Objek tenant lain dijawab 404. |
| **Otorisasi** | `require_permission(resource, action)` hanya di level fungsi; `view_own` opsional | `Depends(authorize(resource, action))` mengembalikan scope yang **wajib** dipakai repo. Ditambah kebijakan objek (pemilik, proyek) dan proyeksi field per peran (DTO respons). |
| **Peran** | `super_admin` dan peran tenant dalam satu daftar; matriks global | Peran platform terpisah (CLI + MFA). Matriks bawaan platform ditambah override per org. Pemberian peran bersifat monoton. |
| **Konfigurasi** | Fallback literal; mode simulasi diam-diam | `settings.validate()` saat startup: di produksi aplikasi menolak start bila rahasia kosong atau bernilai contoh, bila demo aktif, atau bila gateway OTP masih simulasi. |
| **Kunci** | Satu `JWT_SECRET` untuk semuanya | KEK di KMS/env, beberapa DEK dengan `kid`, MultiFernet, dan kunci JWT terpisah untuk staf dan portal. |
| **Audit** | `insert_one` opsional dan bisa dihapus | Audit otomatis di repo (tulis + baca data spesifik + gagal authz), append-only, hash-chain, dan ekspor ke WORM. |
| **Data pribadi** | Tidak diklasifikasi | Katalog field (kategori, retensi, masking), dipakai bersama oleh API (proyeksi), AI (masking), ekspor, log, retensi, dan erasure. |
| **Proses** | Tanpa gerbang keamanan | Threat model per fitur yang menyentuh data. Suite uji isolasi tenant otomatis untuk setiap route ber-path-param (dibangkitkan dari daftar route). Gitleaks di pre-commit dan CI. Checklist go-live. DPIA dan ROPA. |

---

## 7. Rencana perbaikan berurutan

| Prioritas | Tindakan | Temuan | Upaya |
|---|---|---|---|
| **P0 (≤ 1 minggu)** | Matikan OTP master dan `dev_code` di produksi. Batasi percobaan OTP. Rotasi semua kredensial bawaan dan demo. `SEED_DEMO_USERS=false`. | R3-01, R3-08 | S |
| **P0** | Larang pemberian dan perubahan ke `super_admin` lewat API tenant. Tambahkan `org_id` di `update_user` dan deals by-id. | R3-02, R3-05 | S |
| **P0** | Batasi restore dan backup ke koleksi tenant, kecualikan `audit_logs`, dan hapus `password_hash` dari ekspor. | R3-04 | M |
| **P0** | Redaksi OTP dari `messages`, dan terapkan scope di `/wa/messages`. | R3-06 | S |
| **P1 (≤ 1 bulan)** | Matriks RBAC dan peran per org. | R3-03 | M |
| **P1** | Otorisasi berkas per objek dan `doc_type`, allow-list MIME, `attachment` + CSP sandbox, URL bertanda tangan, token di cookie HttpOnly. | R3-07, R3-11 | M |
| **P1** | Proyeksi PII per peran, `kyc_status` lewat endpoint transisi, scope financing. | R3-09 | M |
| **P1** | Larang force delete atas catatan terposting (ganti void/reversal), audit append-only + hash-chain. | R3-10 | M |
| **P1** | Pencabutan token (`token_version`), lockout login, sandi ≥12 karakter. | R3-11 | S |
| **P1** | Verifikasi webhook (gagal-tertutup) dan endpoint per org, netralisasi formula di ekspor. | R3-12 | S |
| **P2 (≤ 1 kuartal)** | Pemisahan kunci dan rotasi. | R3-13 | M |
| **P2** | Masking AI berbasis katalog, consent di jalur staf, retensi `ai_*`. | R3-14 | M |
| **P2** | TTL Date yang benar, enkripsi field, erasure, Mongo auth/TLS, runbook insiden, DPIA/ROPA/DPO. | R3-15 | L |
| **P2** | `TenantRepo` + uji AST (menuntaskan AR-1, P1-9). | Semua BOLA | L |
| **P3** | Regex, CORS, CSP/HSTS, SSRF, hash token `doc_share`. | R3-16..18 | S |

**Uji regresi yang disarankan** (bisa diangkat dari `sec-tools/dyn_probe*.py`): setiap probe T-xx di §8 dijadikan tes pytest dengan **ekspektasi terbalik** (403/404/429). Ini menjadi gerbang CI.

---

## 8. Lampiran: daftar uji dinamis

Lingkungan: in-process, DB `estora_security_audit` (sudah di-drop), env keamanan tidak diset, dan dua org demo.

| ID | Uji | Hasil | Temuan |
|---|---|---|---|
| T01 | 25 login salah, lalu login benar | 401 ×25, tanpa 429; benar → 200 | R3-11 |
| T02 | Login super admin dengan sandi bawaan di kode | 200 | R3-08 |
| T03 | Token setelah logout | Masih 200 | R3-11 |
| T04 | Token lama setelah ganti sandi | Masih 200 | R3-11 |
| T05 / T05b | Owner org-nusa membaca deal org-sipro / cancel-preview | 200 / 200 | R3-05 |
| T06 | Owner org-nusa membatalkan deal booked org-sipro | 200, deal `cancelled`, unit tetap `booked` | R3-05 |
| T07 | Owner menaikkan diri ke `super_admin` → switch → baca pelanggan org lain | 200 di setiap langkah, 8 pelanggan | R3-02 |
| T08 | Owner org-nusa mereset sandi user org-sipro, lalu login | 200 / 200 | R3-02 |
| T09 | Owner membuat user `super_admin` | 200 | R3-02 |
| T10 | Owner org-nusa mengubah matriks global | Sales org-sipro audit-logs 403 → 200 | R3-03 |
| T11 | Isi `backup.json` owner | 116 koleksi, 12 `password_hash`, matriks global, 8 NIK | R3-04 |
| T12a | `request-otp` | 200, `dev_code` di respons | R3-01 |
| T12b | 40 OTP salah, lalu yang benar | 400 ×40, `attempts` = 0; benar → 200 | R3-01 |
| T12c | OTP master bawaan tanpa meminta OTP | 200 | R3-01 |
| T12d | OTP master untuk pembeli lain + `/me` | 200; NIK, NPWP, alamat | R3-01, R3-09 |
| T13 | Sales membaca log WA, mengambil OTP, login portal | 200 / ditemukan / 200 | R3-06 |
| T14 | Enumerasi kontak portal | 200 vs 404 | R3-01 |
| T15 | Token portal di `?auth=` | 200 | R3-11 |
| T16 | Sales `PUT kyc_status=verified` | 200 | R3-09 |
| T17 | Sales membuka daftar pelanggan | 8/8, semua dengan NIK, NPWP, penghasilan | R3-09 |
| T18 | Site engineer mengunduh KTP (header dan `?auth=`) | 200 / 200 | R3-07 |
| T19 | Unggah HTML/SVG lalu unduh | `text/html` inline, tanpa CSP; `image/svg+xml` | R3-07 |
| T20 | Webhook lead tanpa autentikasi | 200 ×2, 2 lead | R3-12 |
| T21 | Objek operator / regex | Operator 400 (aman); GL `.*` 47 vs 0 | R3-16 |
| T22 | CORS bawaan | Origin jahat dipantulkan + kredensial | R3-17 |
| T23 | Restore *replace* `audit_logs: []` | Entri lama terhapus | R3-04, R3-10 |
| T24 | Restore *replace* `permission_settings` | Sales org-sipro `/admin/users` 403 → 200 | R3-03, R3-04 |
| T25 | Force delete deal | Jurnal, kwitansi, pajak (3), kontrak, dll. terhapus permanen | R3-10 |
| T26 | Restore *merge* audit log | `actor` berubah | R3-04, R3-10 |
| T27 | Restore *merge* lintas tenant | Proyek org-sipro pindah ke org-nusa, nama tertimpa | R3-04 |
| T28 | `PORTAL_MASTER_OTP=""`: verify dengan kode kosong | Kode salah 400 (kontrol); kode kosong **200**, token terbit, `/me` dengan NIK | R3-01 |
| C01 | Kontrol: pelanggan org lain by-id | 404 (benar) | – |
| U1 | Uji unit `pii.mask` sintetis | NPWP berformat, penghasilan, alamat, telepon, nama lolos | R3-14 |
| U2 | openpyxl dengan string berawalan `=` | Disimpan sebagai formula | R3-12 |

**Artefak** di `/tmp/claude-0/-home-user-dadada/4c43c2dd-1aa7-553c-9e9f-59508645de56/scratchpad/audit-skema/round2/sec-tools/`:
- `scan_routes.py`, `routes.json`
- `first_access.py`, `audit_cov.py`
- `dyn_probe.py`, `dyn_probe2.py`
- `dyn_probe3.py`
- `dyn_results.json`, `dyn_results2.json`, `dyn_results3.json` (token sudah disamarkan)

---

## 9. Sumber

**OWASP API Security Top 10 (2023)**
- Daftar: https://owasp.org/API-Security/editions/2023/en/0x11-t10/
- API1 BOLA: https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
- API2 Broken Authentication: https://owasp.org/API-Security/editions/2023/en/0xa2-broken-authentication/
- API3 BOPLA: https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/
- API4 Unrestricted Resource Consumption: https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/
- API5 BFLA: https://owasp.org/API-Security/editions/2023/en/0xa5-broken-function-level-authorization/
- API8 Security Misconfiguration: https://owasp.org/API-Security/editions/2023/en/0xa8-security-misconfiguration/

**OWASP ASVS 4.0.3**
- V2 Authentication: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x11-V2-Authentication.md
- V3 Session Management: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x12-V3-Session-management.md
- V4 Access Control: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x12-V4-Access-Control.md
- V5 Validation, Sanitization and Encoding: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x13-V5-Validation-Sanitization-Encoding.md
- V6 Cryptography: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x14-V6-Cryptography.md
- V7 Error Handling and Logging: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x15-V7-Error-Logging.md
- V8 Data Protection: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x16-V8-Data-Protection.md
- V12 Files and Resources: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x20-V12-Files-Resources.md
- V14 Configuration: https://raw.githubusercontent.com/OWASP/ASVS/v4.0.3/4.0/en/0x22-V14-Config.md

**OWASP Cheat Sheets dan WSTG**
- Multi-Tenant Security: https://cheatsheetseries.owasp.org/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.html
- Logging: https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- Mass Assignment: https://cheatsheetseries.owasp.org/cheatsheets/Mass_Assignment_Cheat_Sheet.html
- WSTG-INPV-05.6 Testing for NoSQL Injection: https://owasp.org/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/07-Input_Validation_Testing/05.6-Testing_for_NoSQL_Injection

**Regulasi Indonesia**
- UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi:
  - teks: https://id.wikisource.org/wiki/Undang-Undang_Republik_Indonesia_Nomor_27_Tahun_2022
  - JDIH Komdigi: https://jdih.komdigi.go.id/produk_hukum/view/id/832/t/crc32/
  - JDIH Kemenkeu (PDF): https://jdih.kemenkeu.go.id/download/46c17b53-4a45-411c-9b76-c6799e5769fc/UU_Nomor_27_Tahun_2022
- Pasal 56 (transfer lintas negara), ulasan:
  - https://www.hukumonline.com/berita/a/cara-cerdas-menyusun-cross-border-personal-data-transfer-agreement-lt64708c6688e55
  - https://www.hukumonline.com/berita/a/ahli-minta-mk-pertahankan-pasal-56-uu-pdp--keberlakuan-hukum-indonesia-secara-ekstrateritorial-lt69089fb06524b
- UU KUP (UU 28/2007), Pasal 28 ayat (11), retensi pembukuan 10 tahun:
  - https://jdih.kemenkeu.go.id/dok/uu-28-tahun-2007/view
  - ulasan: https://news.ddtc.co.id/berita/nasional/1805429/alasan-dokumen-dasar-pembukuan-wajib-disimpan-selama-10-tahun
- UU No. 8 Tahun 1997 tentang Dokumen Perusahaan: https://id.wikisource.org/wiki/Undang-Undang_Republik_Indonesia_Nomor_8_Tahun_1997
- POJK SLIK (POJK 18/2017 dan perubahannya), perlu verifikasi hukum untuk pasal persetujuan:
  - POJK 64/POJK.03/2020: https://ojk.go.id/id/regulasi/Pages/Perubahan-Atas-Peraturan-Otoritas-Jasa-Keuangan-Nomor-18-tentang-Pelaporan-dan-Permintaan-Informasi-Debitur.aspx
  - POJK 11 Tahun 2024: https://ojk.go.id/id/regulasi/Pages/Perubahan-Kedua-POJK-Nomor-18-2017-tentang-Pelaporan-dan-Permintaan-Informasi-Debitur-melalui-SLIK.aspx

**Teknis lain**
- NIST SP 800-57 Part 1 Rev. 5, Recommendation for Key Management: https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final
- MongoDB TTL Indexes (dokumen dengan field non-Date tidak kedaluwarsa; tugas TTL berjalan setiap 60 detik): https://www.mongodb.com/docs/manual/core/index-ttl/
- OWASP CSV Injection: https://owasp.org/www-community/attacks/CSV_Injection

**Dokumen internal**
- `docs/audit/2026-12-12-audit-skema-data.md` (E-13, E-24, E-30, §3.5, AM-5, AM-7, P0-1, P1-9, K-09, C-A14, C-B11)
- `docs/audit/skema-2026-12/*.md` (A1-09, A1-17)
