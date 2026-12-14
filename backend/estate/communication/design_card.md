# Kartu desain: konteks communication

Kartu ini milik paket `backend/estate/communication`. Sumber kebenaran skema adalah model di
`backend/estate/communication/models.py`; snapshotnya ada di `quality/schema-snapshot.json` (G16).

## Koleksi `resident_notifications`

### Pemilik
`estate.communication.service` adalah satu-satunya penulis: `notify`, `mark_read`, `mark_all_read`, dan dua
handler outbox in-app F2:
- `step_up.staff_code_used` / `communication.step_up_notice` (DD-31);
- `member.invited` / `communication.member_invited_inapp` (R21). Berjalan sesudah
  `identity.ensure_invitee_login` (urutan impor, dikunci `test_estate_boot.py`), sehingga login penerima
  undangan baru sudah ada saat dicek.

Pembaca: `estate.communication.queries.list_notifications` (rute `GET /api/resident/v1/me/notifications`).
Koleksi org-level (tanpa `estate_id`), karena satu login bisa menjadi warga di beberapa kawasan org.
Penerima dan login dibaca lewat adapter `estate.adapters.identity` (`get_login`, `find_login`); data rumah
tangga lewat `estate.identity.queries` (`step_up_households`, `owner_logins`, `member_with_context`).
Pengiriman WA menyusul di F5.

### Penulis status
Tanpa field status (`status_field = None`), tanpa transisi. Satu-satunya field yang berubah adalah
`read_at` (`patchable = {read_at}`): `None` → waktu dibaca, sekali. `mark_read` mempertahankan `read_at`
pertama; `mark_all_read` paling banyak 10 × 100 baris per transaksi. Fan-out pengumuman
(`announcement.published`) dan `household_status` menyusul di fase lain.

### Invarian
- Satu notifikasi per `(org_id, dedup_key)`. Handler memakai `dedup_key = {event.id}:{portal_user_id}`,
  jadi event yang dikirim ulang tidak menggandakan notifikasi (cek di sesi, lalu indeks unik).
- Penerima selalu login aktif. Anak (`persons.is_minor`) dan orang tergabung tidak pernah menjadi penerima
  (I-04).
- `step_up_notice`: penerimanya setiap `owner`/`co_owner` `active` yang jendela berlakunya memuat hari ini
  (zona kawasan) dan sudah tertaut login, di setiap rumah tangga yang belum `ended` (juga `suspended`)
  tempat pemilik akun step-up anggota `active`. Satu notifikasi per penerima per event.
- `member_invited`: hanya bila anggota masih `invited`, undangan belum kedaluwarsa, rumah tangga
  `pending_activation`/`active`, dan penerima sudah punya login. Isi hanya unit dan kawasan (N-24).
- Judul dan isi tidak pernah memuat kode masuk, token, atau nomor HP polos.
- `purge_after` = waktu tulis + 180 hari.

### Indeks
- `uq_notif_dedup` `(org_id, dedup_key)`, unik, kunci bisnis. Melayani dedup `notify`.
- `ix_notif_user` `(org_id, portal_user_id, read_at, created_at)`. Melayani daftar notifikasi login dan
  `mark_all_read` (belum dibaca).
- `ttl_notif_purge` `(purge_after)`, TTL 0 detik (satu field, tanpa awalan `org_id`).

### Retensi
`retention="180d"`: TTL menghapus baris setelah `purge_after` (180 hari sejak ditulis). Bukan dokumen uang,
tanpa *legal hold*. Alat data legacy tidak menyentuh koleksi ini (`tenant_data._ESTATE_FALLBACK`, G20).

### PII
- `portal_user_id` (id login) dan isi notifikasi: nama orang di rumah tangga (yang sudah dilihat pemilik),
  alasan staf untuk kode step-up, kode unit, dan nama kawasan.
- Tanpa nomor HP, tanpa kode, tanpa field `*_enc`.
- DTO warga (`NotificationOut`) hanya `id`, `kind`, `title`, `body`, `ref`, `read_at`, `created_at`, untuk
  pemilik notifikasi saja (milik warga lain → 404). `portal_user_id`, `household_id`, `dedup_key`, dan
  `purge_after` tidak keluar.
- Dampak insiden: bocornya isi notifikasi membuka nama anggota rumah tangga dan alasan verifikasi.

### Uji wajib
`backend/tests_estate/test_notifications_audit.py`:
- validator dan indeks unik: `test_validator_rejects_stray_field[resident_notifications]`,
  `test_notify_dedup_on_redelivery` (handler dua kali → satu notifikasi; `notify` duplikat → `False`);
- handler: `test_step_up_staff_code_notifies_all_owners`, `test_step_up_notice_reaches_suspended_household`,
  `test_otp_step_up_does_not_notify`, `test_member_invited_inapp_when_login_exists`,
  `test_bast_owner_invite_notifies_in_app`;
- endpoint dan BOLA: `test_notifications_read_and_bola`; lintas tenant otomatis lewat G10
  (`test_g10_cross_tenant.py`, nilai `nid` di `g10_probes.fill_values`).
