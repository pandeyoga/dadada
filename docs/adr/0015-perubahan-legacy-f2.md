# 0015. Perubahan legacy F2: hook BAST (#2) dan API fungsi OTP (#4)

## Status

Diterima — 2026-12-14

## Konteks

- Fase F2 (identitas dan rumah tangga) menyentuh dua titik legacy dari daftar tertutup spec §5.4: hook BAST
  (#2, `backend/handover_engine.py`) dan API fungsi OTP P0 (#4, `backend/portal_otp.py`). Aturan dasarnya
  ada di ADR 0008 (batas estate-legacy) dan ADR 0013 (estate tidak boleh membuat legacy gagal).
- Login warga memakai ulang OTP dan kode staf P0. Fungsi lama (`issue_otp`, `verify`, `issue_staff_code`) hanya
  cocok untuk login portal pembeli: tanpa tujuan (`purpose`), tanpa alasan untuk kode staf, dan `find_portal_user`
  membuat akun dari `customers`/`leads`.
- `handover_engine` perlu memanggil `estate.public_api` setelah BAST terbit, dan perlu batas hari yang tidak
  bergantung pada UTC.

## Keputusan

### Importir baru `estate.public_api`

- `backend/handover_engine.py` menjadi importir keempat `estate.public_api` (setelah `server.py`,
  `tenant_data.py`, `estate_refs.py`; R25, G3). Impor lambat dan terjaga: kegagalan estate tidak pernah
  menggagalkan BAST (ADR 0013).

### R5: OTP dan kode staf ber-`purpose` (perubahan #4)

- `portal_otp.PURPOSES = ("login", "step_up")`. Satu dokumen `portal_otps` per `portal_user_id`; indeks unik
  lama tidak berubah. Permintaan baru (purpose apa pun) menggantikan yang lama.
- Verifikasi wajib purpose sama. Dokumen tanpa `purpose` dianggap `login`, jadi data lama tetap berlaku.
- OTP master (`PORTAL_MASTER_OTP`, hanya bila `DEMO_MODE` atau bukan produksi) tidak pernah memenuhi `step_up`.
- `portal_login_codes` mendapat `purpose` dan `reason`. Kode staf `step_up` wajib alasan minimal
  `STEP_UP_REASON_MIN` (10) karakter, bila tidak `ValueError`. Alasan dikembalikan ke pemanggil verifikasi
  (`ChallengeResult.reason`) untuk dicatat estate (`step_up.staff_code_used`). Audit legacy `use portal_login_code`
  tetap; meta menambah `purpose`.
- API fungsi baru: `find_login` (hanya login aktif, tanpa provisi), `issue_challenge`, `verify_challenge`
  (mengembalikan `ChallengeResult(method, record_id, reason)`, `method` ∈ `otp`/`staff`/`master`),
  `issue_staff_code(pu, actor, purpose="login", reason=None)`.
- `issue_otp`, `verify`, dan `issue_staff_code` tanpa argumen tambahan berperilaku seperti sebelumnya. Respons
  gagal tetap satu `GENERIC_FAIL` (400); tidak ada mode gagal baru yang terlihat klien.

### R6: penulisan `portal_users` lewat fungsi legacy

- Estate tidak menulis koleksi legacy. Undangan anggota memerlukan identitas login untuk nomor penerima, jadi
  `portal_otp.ensure_portal_user_for_invite(org_id, phone, name)` mencari `(org_id, phone)` (nomor dinormalkan
  ke E.164 sehingga `0812-…`, `62812…`, dan `+62 812 …` menjadi satu baris) dan membuat baris
  `source="estate_invite"` tanpa `customer_id`/`lead_id` bila belum ada. Portal user pembeli yang sudah ada dipakai
  apa adanya. Balapan `DuplicateKeyError` pada `uq_portal_phone` dibaca ulang.
- Dua jalur pemanggil, keduanya di luar transaksi estate:
  1. Router undangan memanggilnya sebelum membuka transaksi estate.
  2. Handler outbox `member.invited` memanggilnya untuk pemilik yang diundang otomatis setelah BAST, sehingga
     mereka punya identitas login.
- Bila transaksi estate batal, identitas tanpa keanggotaan tertinggal. Itu aman: login hanya melihat daftar
  kosong.
- Urutan di adapter (`estate/adapters/identity.py`, `ensure_login_for_invite`): adapter memanggil
  `portal_otp.find_portal_user(phone, org_id)` lebih dulu, lalu `ensure_portal_user_for_invite` hanya bila
  hasilnya kosong. Dengan begitu nomor pembeli atau pemegang reservasi mendapat baris `portal_users` yang
  tertaut `customer_id`/`lead_id` lewat provisi legacy sendiri, dan portal pembeli legacy tetap menampilkan
  unitnya. Baris `source="estate_invite"` hanya untuk nomor yang bukan pembeli. Baris nonaktif tetap ditolak.
- Akibatnya adapter membaca `leads` legacy secara tidak langsung, lewat fungsi legacy `find_portal_user`
  (yang juga membaca `customers` dan `deals`). `leads` tidak masuk `estate/adapters/ALLOWLIST`, karena G19
  hanya memeriksa pemakaian `db` langsung oleh adapter, bukan koleksi yang dibaca fungsi legacy yang
  dipanggilnya.

### Perubahan #2 (hook BAST) yang dicakup ADR ini

- Indeks unik parsial `uq_handover_unit_issued`: satu BAST berstatus terbit per unit.
- `today_str` memakai zona `Asia/Jakarta` (konstanta `BUSINESS_TZ`, R17), bukan tanggal UTC; legacy tidak
  mengenal zona kawasan.
- `cancel()` memakai CAS pada status, sehingga pembatalan ganda atau balapan dengan penerbitan ulang tidak
  menulis dua kali.

## Akibat

- Portal pembeli tidak berubah; suite `tests_security` dan `tests_ai` tetap hijau.
- Adapter estate `identity` (Task 10) membungkus fungsi ini; estate tidak mengimpor `portal_otp` langsung.
- Kolom `purpose` (di `portal_otps` dan `portal_login_codes`) dan `reason` (hanya di `portal_login_codes`)
  bersifat tambahan; tidak ada migrasi.
- Satu baris `portal_users` baru dapat muncul tanpa keanggotaan (lihat R6).

## Gerbang

- `backend/tests_security/test_portal_otp_purpose.py` (purpose, alasan staf, master, `find_login`,
  `ensure_portal_user_for_invite`) dan suite portal yang ada (`test_portal_otp.py`, `test_staff_login_code.py`).
- G3 (importir `estate.public_api`) dan G19 (daftar izin adapter).
- Ratchet legacy (`quality/ratchet-baseline.json`) tidak boleh naik.
