# Kartu desain: konteks compliance

Kartu ini milik paket `backend/estate/compliance`. Sumber kebenaran skema adalah model di
`backend/estate/compliance/models.py`; snapshotnya ada di `quality/schema-snapshot.json` (G16).

## Koleksi `access_audit_logs`

### Pemilik
`estate.compliance.service.record_access` adalah satu-satunya penulis. Ia hanya menyisipkan, di sesi
transaksi pemanggil, sehingga baris log ikut batal bila efek yang dicatatnya batal.

Pemanggil di F2: rute `POST /api/manager/v1/households/{hid}/members/{mid}/login-code`
(`action=staff_login_code`, target `household_member`). Kode masuk diterbitkan lewat adapter
`estate.adapters.identity` sebelum transaksi. Di transaksi yang sama, baris log dicatat dan catatan
idempotensi diselesaikan tanpa kode (R16).

Belum ada pembaca. Rute baca untuk pengelola/DPO menyusul (F6, `data_subject_requests`). Koleksi org-level
(tanpa `estate_id`).

### Penulis status
Tanpa field status dan tanpa transisi. Koleksi *append-only*: `patchable` kosong, jadi `repo.patch`
menolak perubahan apa pun.

### Invarian
- Satu baris per akses yang benar-benar terjadi. Baris kode masuk hanya ada bila transaksinya (log +
  idempotensi) commit.
- `actor` = aktor `ctx` (staf: `{type: staff, id: user_id}`).
- `reason` wajib diisi. Untuk kode masuk: alasan staf, atau `login` bila kode `login` tanpa alasan.
- Kode masuk polos tidak pernah tersimpan di sini, di `pd_idempotency_keys`, di `pd_outbox_events`, maupun
  di `resident_notifications`.
- `purge_after` = `at` + 730 hari (2 tahun).
- `ip_hash` boleh kosong. Rute kode masuk F2 belum mengisinya.

### Indeks
- `uq_access_audit` `(org_id, actor.id, action, at)`, unik, kunci bisnis. Aktor yang sama tidak mencatat
  aksi yang sama dua kali pada milidetik yang sama (`Duplicate`).
- `ix_access_target` `(org_id, target.id, at)`. Melayani riwayat akses per objek (mis. per anggota).
- `ttl_access_purge` `(purge_after)`, TTL 0 detik (satu field, tanpa awalan `org_id`).

### Retensi
`retention="2y"`: TTL menghapus baris setelah `purge_after` (2 tahun, N-26: log keamanan dihapus sesuai
retensi). Bukan dokumen uang. Alat data legacy tidak menyentuh koleksi ini (`tenant_data._ESTATE_FALLBACK`,
G20).

### PII
- `actor.id` (id staf), `target.id` (id anggota), dan `reason` (teks bebas staf, bisa memuat konteks
  pribadi).
- `ip_hash` hanya berupa hash, tanpa IP polos.
- Tanpa nomor HP dan tanpa kode.
- Belum ada DTO yang mengeluarkan koleksi ini.
- Dampak insiden: bocornya baris membuka siapa staf yang mengakses data warga mana, beserta alasannya.

### Uji wajib
`backend/tests_estate/test_notifications_audit.py`:
- validator dan indeks unik: `test_validator_rejects_stray_field[access_audit_logs]`,
  `test_access_audit_append_only_and_unique` (kunci bisnis duplikat → `Duplicate`, patch ditolak);
- rute kode masuk: `test_login_code_audited_without_plain_code` (satu baris + alasan; kode tidak ada di
  koleksi mana pun), `test_login_code_replay_has_no_code`, `test_step_up_code_requires_reason`,
  `test_login_code_target_rules` (tanpa baris log saat ditolak),
  `test_login_code_for_unlinked_invitee_creates_login`;
- lintas tenant otomatis lewat G10 (`test_g10_cross_tenant.py`).
