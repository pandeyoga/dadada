# Tindak lanjut F2

Temuan F2 (identitas dan rumah tangga) yang ditunda. Sumbernya tinjauan per tugas F2 dan ruling rencana
`docs/superpowers/plans/2026-12-13-penghuni-f2-identitas.md`. Temuan F1 ada di `f1-follow-ups.md`.

Format tiap butir: **apa**, lalu di mana, kenapa, dan saran.
Nomor baris mengacu ke kode saat daftar ini dibuat. Cek ulang sebelum mengerjakan.
Hapus butirnya di PR yang menyelesaikannya.

## Sebelum pilot

- **Admin kawasan bukan owner org tidak punya daftar kawasan.** `backend/estate/api/manager_setup_v1.py:253`
  (`GET /manager/v1/estates` hanya `org_owner`), `frontend/src/prototype/surfaces/live/manager/HouseholdsAdmin.js:204-221`.
  Layar rumah tangga jatuh ke `?kawasan=<eid>` dari tautan owner org, atau ID kawasan yang ditempel. Saran:
  `GET /manager/v1/me/estates` yang mendaftar kawasan tempat pemanggil punya penugasan `active` (owner org
  melihat semua). Rute baru wajib penanda R14, probe G10, dan snapshot G17.
- **Setup kawasan memakai ID proyek dan cluster yang diketik.** `frontend/src/prototype/surfaces/live/manager/EstateSetup.js:30-55`
  (`project_id`), `:118` (`cluster_id`). Belum ada rute yang mendaftar proyek dan cluster legacy, jadi salah
  ketik baru ketahuan sebagai 404 umum. Saran: rute baca proyek dan cluster org lewat adapter `units`
  (`x-authz: org_owner`, `x-scope: none`), lalu pilihan di layar.
- **Pengelola yang menangguhkan rumah tangga `pending_activation` masuk jalan buntu.**
  `backend/estate/identity/household_service.py:636-653` mengizinkan `pending_activation → suspended`.
  `reinstate_household` (`:656`) mensyaratkan anggota pemilik `active`, padahal pemilik rumah tangga yang
  belum aktif masih `invited`, dan undangan tidak bisa diterima selama `suspended` (`ACCEPTING`,
  `backend/estate/identity/queries.py:25`). Jalan keluarnya hanya `ended` lewat pembatalan BAST atau terbit
  ulang (R13). Saran: tolak *suspend* dari `pending_activation`, atau izinkan `reinstate` kembali ke
  `pending_activation` bila belum ada pemilik aktif. Pilihan kedua mengubah tabel transisi spec §6.4 dan
  butuh persetujuan penjaga data.
- **`access_audit_logs.ip_hash` selalu kosong.** `backend/estate/api/manager_households_v1.py:383`
  (`ip_hash=None`), `backend/estate/compliance/models.py:36`. Belum ada helper hash IP bergaram, jadi log
  akses kode masuk tidak membawa asal permintaan. Saran: helper di `estate/compliance` yang menghitung
  HMAC-SHA256 IP dengan rahasia env baru tanpa nilai bawaan (aturan #8), lalu isi di semua pemanggil
  `record_access`.
- **`estate-enable` saat estate sudah menyala menimpa `enabled_at`.** `backend/platform_data/flags.py:50-60`
  (`flags.enable` selalu menulis `enabled_at = now_utc()`), dipakai `onboarding_source`
  (`backend/estate/identity/household_service.py:94`, R12). *Enable* ulang, atau *disable* lalu *enable*,
  membuat BAST yang belum diproses dan terbit sebelum waktu baru itu menjadi `bast_backfill` tanpa undangan
  otomatis. Runbook pilot melarang *enable* ulang. Saran: biarkan `enabled_at` bila sudah `enabled: true`,
  dan putuskan (ADR) apakah *re-enable* setelah *disable* memakai waktu pertama.
- **Tidak ada rute "coba lagi" untuk satu tautan tertunda.** `backend/estate/api/manager_households_v1.py:254`
  (hanya `GET /estates/{eid}/pending-links`). Tautan `no_party_phone` dan `conflict` diproses ulang hanya saat
  cakupan baru dibuat (`scope.created`, R20) atau BAST di unit yang sama dibatalkan. Setelah data legacy
  diperbaiki, pengelola tidak bisa memicu proses ulang. Saran: `POST /estates/{eid}/pending-links/{lid}/retry`
  (`x-authz: estate_admin`, `x-scope: estate`) yang memanggil ulang pemrosesan BAST lewat outbox.
- **Pengelola tidak bisa mengakhiri sesi warga.** `backend/estate/api/resident_auth_v1.py:302` (hanya warga
  sendiri: `DELETE /me/devices/{did}`). Token refresh disimpan sebagai sha256 tanpa `APP_TOKEN_SECRET`, jadi
  rotasi rahasia itu hanya mematikan token akses; cookie refresh tetap berlaku. Saat insiden (perangkat hilang,
  akun diambil alih) tidak ada pencabutan perangkat oleh pengelola atau pencabutan massal. Pencabutan oleh
  pengelola sudah ditunda ke F6 (rencana F2 R1, N-19); butir ini mencatat bahwa rotasi rahasia bukan
  penggantinya. Saran: rute pengelola untuk mencabut perangkat anggota dan alat ops untuk mencabut semua
  perangkat org (`reason` tercatat, `access_audit_logs`).

## Sebelum F3

- **`ESTATE_FIELD_KEY` tidak bisa dirotasi.** `backend/platform_data/crypto.py` memakai satu kunci Fernet.
  Data terenkripsi: `estate_operators.bank_accounts[].number_enc` dan `tax_profile.npwp_enc`
  (`backend/estate/identity/setup_service.py:153-170`). Mengganti kunci membuat data lama tidak bisa
  didekripsi. Saran: alat enkripsi ulang (mis. `MultiFernet` dengan kunci lama sementara, pola
  `manage_security.py rekey-secrets` legacy) sebelum F3 membaca field `*_enc`. Sampai alat itu ada, jangan
  rotasi kunci ini (`runbooks/estate-f2-pilot.md`).
- **`crypto.decrypt` memetakan token rusak ke `config_missing`.** `backend/platform_data/crypto.py:34-40`.
  Ciphertext yang rusak atau dienkripsi kunci lain menjawab 503 `config_missing`, padahal konfigurasinya
  ada. Saran: kode galat terpisah sebelum F3 membaca field terenkripsi.

## Sebelum F4

- **Kartu tamu tidak dicabut saat anggota kedaluwarsa.** `backend/estate/identity/member_service.py:586`
  (`sweep_validity`), job `estate_member_validity_sweep` (`backend/estate/jobs.py`). F2 belum punya kartu
  tamu. Saran: saat F4 menambah kartu tamu, cabut kartu yang diterbitkan anggota yang `expired` atau
  `revoked`, lewat event outbox dari penyapu dan pencabutan anggota.

## Sebelum P1/F6 (pengelola mencabut atau memindahkan pemilik)

- **Pemilik terakhir bisa hilang saat balapan.** `backend/estate/identity/member_service.py`. Di F2 warga
  tidak bisa mencabut peran `owner` (`roles.can_manage`), jadi balapan ini belum terjangkau. Begitu pengelola
  bisa mencabut atau memindahkan pemilik, dua pencabutan bersamaan bisa mengosongkan pemilik aktif. Saran:
  CAS `version` rumah tangga pada setiap pencabutan peran pemilik.

## Lainnya

- **Batas undangan tertunda bisa terlampaui saat bersamaan.** `backend/estate/identity/member_service.py:239`.
  Hitung lalu sisip di transaksi snapshot: dua undangan bersamaan di rumah tangga dengan 9 undangan sama-sama
  lolos (*write skew*), jadi batas 10 bisa jadi 11. Saran: naikkan `version` rumah tangga (CAS) di setiap
  undangan, atau dokumen kunci per rumah tangga.
- **Penghapusan cluster legacy tidak dicegah oleh cakupan aktif.** `backend/estate/identity/models.py:116`
  (`estate_scopes.legacy_refs` hanya `project`). Kind `legacy_refs` belum mengenal `cluster`, jadi
  `estate_refs` tidak menolak hapus cluster yang dipakai cakupan `active`. Saran: kind `cluster` di
  `legacy_refs` dan `estate_refs` (perubahan legacy #8, cek daftar tertutup spec §5.4).
- **Ambil alih kunci idempotensi memfilter `id` saja.** `backend/platform_data/idempotency.py:82-84`.
  `complete` dan `abandon` sudah memakai kunci `uq_idem` (`begun.scope`), tetapi ambil alih lease yang basi
  belum, jadi jalur itu memindai koleksi. Saran: tambah `scope` ke filter ambil alih.
- **Alat tangkapan layar prototipe berhenti di layar "Coba lagi".** `frontend/scripts/prototype-screens.js`.
  Server statis skrip tidak menjawab `GET /api/resident/v1/app-config`, jadi `PrototypeApp.js:228` menampilkan
  galat konfigurasi dan `/app/demo` tidak pernah tampil. Saran: *stub* `app-config`
  (`demo_allowed: true`, `estate_enabled: false`, `estate: null`) di server skrip, lalu pilih mode demo.
