# Kartu desain: konteks identitas kawasan

Kartu ini milik paket `backend/estate/identity`. Sumber kebenaran skema adalah model di
`backend/estate/identity/models.py`; snapshotnya ada di `quality/schema-snapshot.json` (G16).

## Koleksi `estates`

### Pemilik
`estate.identity.service`.

### Penulis status
`platform_data.transitions`, dari `service.activate_estate`.

| Dari | Ke | Pemicu |
|---|---|---|
| `setup` | `active` | `activate_estate`; dibuka di F2 setelah syarat DD-30 terpenuhi: ketentuan operator aktif, buku aktif, `go_live_period`, dan ≥ 1 kontak eskalasi. Kurang → `InvalidRequest` dengan `missing=[...]` |
| `active` | `archived` | Menyusul di fase lain |

`go_live_period` hanya bisa diubah selama `setup`.

### Invarian
- Kode kawasan unik per org.
- Satu kawasan per proyek.
- `settings` dan `escalation_contacts` tervalidasi oleh model (field liar ditolak validator).

### Indeks
- `uq_estates_code` (org_id, code), unik, kunci bisnis.
- `uq_estates_project` (org_id, project_id), unik.

### Retensi
Permanen.

### PII
`escalation_contacts.phone_e164` (nomor telepon petugas).

### Uji wajib
Sesuai §10.8 "Koleksi baru" dan "Endpoint baru": `tests_estate/test_estate_manager.py`,
`test_g10_cross_tenant.py`, `test_g09_money_idempotency.py`.

## Koleksi `estate_scopes`

### Pemilik
`estate.identity.setup_service` (`create_scope`, `end_scope`). Dibaca lewat `queries.list_scopes`. Proyek
diambil dari `estates.project_id` (D-10). Cluster dicek lewat adapter `units.cluster_exists`
(koleksi legacy `clusters`).

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `active` | `create_scope` |
| `active` | `ended` | `end_scope`; mengisi `valid_to` |

### Invarian
- Satu cluster, atau satu proyek utuh (`cluster_key = "*"`), masuk paling banyak satu cakupan aktif (DD-33, I-23).
- Proyek utuh dan cluster tidak boleh aktif bersamaan di proyek yang sama (`ScopeConflict`, 422).
- Setiap penulisan menaikkan versi dokumen kunci per proyek di `estate_scope_locks`, sehingga dua penulis
  bersamaan saling konflik dan satu menang.
- `create_scope` menerbitkan `scope.created` (dedup `scope.created:{scope_id}`).

### Indeks
- `uq_scopes_active` (org_id, project_id, cluster_key), unik, kunci bisnis, parsial `status = active`.
- `ix_scopes_estate` (org_id, estate_id, status).

### Retensi
Permanen. Cakupan yang berakhir tetap tersimpan (`status = ended`).

### PII
Tidak ada.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`,
`test_scope_same_cluster_twice_conflicts`, `test_whole_project_vs_cluster_conflict`,
`test_concurrent_scope_writes_one_wins`, `test_scope_for_unknown_cluster_404`.

## Koleksi `estate_scope_locks`

### Pemilik
`estate.identity.setup_service.create_scope`. Tidak dibaca di luar penulis itu.

### Penulis status
Tidak ada status. Hanya `touched_at` yang di-patch (CAS menurut `version`).

### Invarian
Satu dokumen per proyek per org. Dokumen dibuat pada cakupan pertama proyek itu, lalu `touched_at` dan
`version` naik di setiap `create_scope`. Dokumen ini hanya penyekat konkurensi.

### Indeks
`uq_scope_locks_project` (org_id, project_id), unik, kunci bisnis.

### Retensi
Permanen (satu dokumen kecil per proyek).

### PII
Tidak ada.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`,
`test_concurrent_scope_writes_one_wins`.

## Koleksi `estate_operators`

### Pemilik
`estate.identity.setup_service` (`create_operator`, `add_bank_account`). Tingkat org, tanpa `estate_id`:
satu operator bisa melayani beberapa kawasan lewat `operator_terms`.

### Penulis status
Tidak ada status.

### Invarian
- Kunci bisnis `(org_id, legal_name)` (R8). Indeks `(kind)` tidak unik, sehingga satu org boleh punya dua
  paguyuban untuk dua kawasan.
- Rekening ≤ 10 per operator (`LimitReached` bila lebih).
- Nomor rekening dan NPWP tidak pernah tersimpan polos.

### Indeks
- `uq_operators_legal_name` (org_id, legal_name), unik, kunci bisnis.
- `ix_operators_kind` (org_id, kind).

### Retensi
Permanen.

### PII
`bank_accounts[].number_enc` dan `tax_profile.npwp_enc` dienkripsi Fernet (`ESTATE_FIELD_KEY`).
`number_masked` (`•••• 7890`) dan `npwp_masked` boleh tampil ke pengelola. Nomor lengkap hanya didekripsi
untuk instruksi transfer. `holder_name` adalah nama pemilik rekening. DTO keluar tidak memuat `*_enc`.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`,
`test_bank_account_stored_encrypted`, `test_operator_legal_name_unique`.

## Koleksi `operator_terms`

### Pemilik
`estate.identity.setup_service.create_term`. Satu ketentuan menghubungkan satu kawasan, satu operator, dan
satu buku (buku wajib milik operator yang sama).

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `active` | `create_term` |
| `active` | `ended` | Menyusul (penggantian operator) |

### Invarian
- Satu ketentuan aktif per kawasan (satu operator aktif per kawasan).
- `valid_to`, bila ada, tidak sebelum `valid_from`.
- Ketentuan aktif adalah syarat aktivasi kawasan (DD-30).

### Indeks
`uq_terms_active` (org_id, estate_id), unik, kunci bisnis, parsial `status = active` (R7: field status
eksplisit, bukan kesamaan `null` pada `valid_to`).

### Retensi
Permanen (dasar hukum penagihan).

### PII
Tidak ada. `basis_doc.ref` merujuk dokumen dasar, bukan isinya.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`,
`test_one_active_term_per_estate`, `test_term_rejects_book_of_other_operator`,
`test_activate_refuses_incomplete`.

## Koleksi `ledger_books`

### Pemilik
`estate.identity.setup_service.create_book`. Buku IPL terpisah per operator dan kawasan (D-01/D-02).

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `active` | `create_book` |
| `active` | `closed` | Menyusul (F3, penutupan buku) |

### Invarian
- Kode buku unik per org, `^[A-Z0-9-]{2,24}$`, mata uang `IDR`.
- `tax_settings` bawaan dari `tax_profile.is_pkp` operator: PKP → `ppn_rate_bp = 1200`, selain itu 0;
  `price_includes_ppn = false`; `dpp_method = nilai_lain_11_12`; `effective_from` = `go_live_period` atau
  periode berjalan di zona kawasan.
- `ppn_rate_bp` dalam basis poin (0..10000), bukan persen desimal.

### Indeks
`uq_books_code` (org_id, code), unik, kunci bisnis.

### Retensi
Permanen.

### PII
Tidak ada.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`,
`test_book_defaults_from_operator_pkp`, `test_activate_refuses_incomplete`.

## Koleksi `estate_staff_assignments`

### Pemilik
`estate.identity.setup_service.put_staff`, hanya dipanggil pemilik org (R10). Dibaca lewat
`queries.list_staff`. Adapter `staff_auth.staff_user_exists` membaca `users` legacy (hanya baca).

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `active` | `put_staff` (staf baru) |
| `active` | `ended` | `put_staff` (staf tidak ada di himpunan baru); mengisi `valid_until` bila kosong |

### Invarian
- Semantik ganti-himpunan dalam satu transaksi: yang tidak disebut berakhir, yang disebut dibuat atau
  diperbarui peran dan masa berlakunya.
- Satu penugasan aktif per (kawasan, user). User wajib staf aktif org itu, bukan peran platform; user asing
  membatalkan seluruh perubahan (`NotFound`).
- `roles` 1..4, tanpa duplikat.

### Indeks
- `uq_staff_active` (org_id, estate_id, user_id), unik, kunci bisnis, parsial `status = active`.
- `ix_staff_user` (org_id, user_id, status).

### Retensi
Permanen (jejak siapa memegang peran kapan).

### PII
`user_id` merujuk akun staf legacy. Tidak ada nama atau nomor di koleksi ini.

### Uji wajib
`tests_estate/test_identity_setup.py`: `test_validator_rejects_stray_field`, `test_put_staff_replaces_set`,
`test_put_staff_rejects_foreign_user`.

## Koleksi `persons`

### Pemilik
`estate.identity.household_service` (penulis menyusul di Task 8-11). Org-level: satu orang satu baris untuk semua kawasan. Dibaca lewat `queries`. Rujukan legacy: `customer_id` (koleksi `customers`).

### Penulis status
Tidak ada field status.

### Invarian
- `is_minor` mengharuskan `guardian_person_ids` tidak kosong (validator model; penulis juga memeriksa, tidak ada di `$jsonSchema`).
- Nomor HP E.164 unik per org hanya bila bertipe string; orang tanpa nomor boleh banyak.
- Patchable hanya `portal_user_id` dan `customer_id`; penulis yang mengubahnya wajib memeriksa ulang `is_minor` ⇒ wali tidak kosong (validator model tidak berjalan pada patch).
- Penggabungan orang (P1) wajib mengosongkan `phone_e164` orang yang digabung (R22).

### Indeks
- `uq_persons_phone` (org_id, phone_e164), unik, kunci bisnis, parsial `phone_e164 $type string`.
- `uq_persons_customer` (org_id, customer_id), unik, parsial `customer_id $type string`.

### Retensi
Permanen selama ada hubungan kependudukan. Dihapus/di-anonim lewat alur PDP di fase lain.

### PII
`phone_e164`, `email`, `full_name`, `birth_year`, status anak (`is_minor`). Di DTO pengelola dan anggota lain nomor dimasker.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`, `test_person_minor_requires_guardian`, `test_person_phone_pattern`, `test_persons_phone_unique_only_when_string`.

## Koleksi `unit_ownerships`

### Pemilik
`estate.identity.household_service`. Berscope kawasan. Rujukan legacy: `unit_id`, `handover_id`.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `pending_verification` atau `active` | BAST terbit (`active`) atau pencatatan manual (`pending_verification`) |
| `pending_verification` | `active` | Verifikasi pengelola |
| `active` | `ended` | Kepemilikan berpindah |
| `active` | `disputed` | Sengketa |
| `disputed` | `active` | Sengketa selesai |

### Invarian
- Satu kepemilikan terbuka (`active`/`disputed`) per unit.
- Satu kepemilikan per BAST.
- Minimal satu pihak; `share_bp` dalam basis poin (aturan #6).

### Indeks
- `uq_ownership_unit_open` (org_id, unit_id), unik, parsial `status $in [active, disputed]`.
- `uq_ownership_handover` (org_id, handover_id), unik, kunci bisnis, parsial `handover_id $type string`.

### Retensi
Permanen (riwayat kepemilikan).

### PII
Hanya `person_id`; nama dan nomor ada di `persons`. `evidence_file_ids` merujuk berkas bukti.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`, `test_models_are_strict`.

## Koleksi `households`

### Pemilik
`estate.identity.household_service`. Berscope kawasan. Rujukan legacy: `unit_id`.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `pending_activation` | BAST terbit / pembuatan manual |
| `pending_activation` | `active` | Aktivasi oleh pemilik pertama |
| `pending_activation` | `suspended`, `ended` | Pembatalan BAST / penutupan |
| `active` | `suspended` | BAST dibatalkan / pengelola menangguhkan (hanya dari `active`) |
| `active` | `ended` | Rumah tangga berakhir |
| `suspended` | `active` | BAST terbit ulang, pemilik sama (R13) |
| `suspended` | `ended` | BAST terbit ulang, pembeli lain (R13) |

Field yang bisa diubah langsung (patchable): `ownership_id`, `occupancy`, `emergency_contacts`, `onboarding`.

### Invarian
- Satu rumah tangga terbuka (`pending_activation`/`active`/`suspended`) per unit.
- `emergency_contacts` ≤ 10.
- `ipl_start_period` = bulan setelah tanggal BAST lokal kawasan.

### Indeks
- `uq_households_unit_open` (org_id, unit_id), unik, kunci bisnis, parsial `status $in [pending_activation, active, suspended]`.
- `ix_households_estate_status` (org_id, estate_id, status).

### Retensi
Permanen (riwayat hunian).

### PII
`emergency_contacts` (nama, `phone_e164`, hubungan), `bill_to.name_snapshot`.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`, `test_one_open_household_per_unit`, `test_insert_status_must_be_initial`.

## Koleksi `invite_batches`

### Pemilik
`estate.identity.household_service`. Berscope kawasan. Satu batch = satu permintaan kirim undangan massal.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `draft` | Pengelola membuat batch |
| `draft` | `sending` | Pengiriman dimulai |
| `sending` | `sent` | Semua undangan terkirim |

### Invarian
- 1..500 rumah tangga per batch.
- Rumah tangga batch: milik kawasan, `pending_activation`, tanpa anggota pemilik terbuka (`invited`/`active`),
  sumber apa pun. Undangan pemilik yang kedaluwarsa diulang lewat batch baru.
- `sent_count` tidak negatif.

### Indeks
- `uq_invite_batches_id` (org_id, id), unik, kunci bisnis.
- `ix_invite_batches_status` (org_id, estate_id, status).

### Retensi
Permanen (jejak siapa mengundang kapan).

### PII
Tidak ada. `requested_by` hanya merujuk aktor.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`.

## Koleksi `household_members`

### Pemilik
`estate.identity.member_service`. Berscope kawasan.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `invited` | Undangan dibuat |
| `invited` | `active` | Penerima login dan menerima |
| `invited` | `expired`, `revoked` | Kedaluwarsa 72 jam / dicabut |
| `active` | `revoked` | Dicabut pemilik atau pengelola |
| `active` | `expired` | `valid_until` lewat |

Patchable: `permissions`, `valid_until`, `valid_from`, `invite`, `revoked_reason`, `purge_after`, `revoked_at`, `revoked_by`.

### Invarian
- Satu keanggotaan terbuka (`invited`/`active`) per (rumah tangga, orang).
- `permissions` himpunan bagian `roles.PERMISSIONS`, dan penulis membatasinya dengan `roles.role_bounds`.
- Peran berbatas waktu (`roles.TIME_BOUND_ROLES`) wajib punya `valid_until`.

### Indeks
- `uq_members_open` (org_id, household_id, person_id), unik, kunci bisnis, parsial `status $in [invited, active]`.
- `ix_members_person` (org_id, person_id, status).
- `ttl_members_purge` (purge_after), TTL 0 detik.

### Retensi
Anggota penyewa/ART yang dicabut atau kedaluwarsa dihapus 1 tahun kemudian lewat `purge_after` (TTL). Anggota pemilik permanen.

### PII
`person_id`, dan `invite.name`: nama yang diketik pengundang (pemilik: nama tagihan). `lease_ref` bisa memuat
nomor perjanjian sewa. Selama undangan belum diterima, warga hanya melihat `invite.name`, bukan
`persons.full_name`, agar undangan tidak menjadi pencarian nomor -> nama (T11-b).

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`, `test_one_open_membership_per_person`.

## Koleksi `occupancy_periods`

### Pemilik
`estate.identity.household_service` (field `owner` spec). Penulisnya `estate.identity.occupancy_service`
(T11-c). Berscope kawasan.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `open` | Pemilik yang tinggal di unit menerima undangan (hari ini, zona kawasan) |
| `open` | `closed` | Rumah tangga berakhir (R13): `ends_on = ended_on`. Jaring pengaman: hunian rumah tangga lain yang masih terbuka ditutup saat pemilik baru menerima |

### Invarian
Satu masa hunian terbuka per unit.

### Indeks
- `uq_occupancy_open` (org_id, unit_id), unik, kunci bisnis, parsial `status = open`.

### Retensi
Permanen.

### PII
Tidak ada.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`.

## Koleksi `consent_records`

### Pemilik
`estate.identity.member_service`. Org-level, hanya tambah (append-only): tidak ada patch maupun transisi.

### Penulis status
Tidak ada field status. Penarikan persetujuan adalah baris baru dengan `action = withdrawn`.

### Invarian
- Tidak pernah diubah atau dihapus.
- Satu peristiwa per (orang, tujuan, waktu).

### Indeks
- `uq_consent_event` (org_id, person_id, purpose, at), unik, kunci bisnis.

### Retensi
Permanen (bukti persetujuan PDP).

### PII
`evidence.ip_hash` (hash, bukan IP), `device_id`. Tidak ada nama atau nomor.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`.

## Koleksi `app_devices`

### Pemilik
`estate.identity.auth_service`. Org-level. Satu baris per perangkat per pengguna portal.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `active` | Login pertama di perangkat |
| `active` | `revoked` | Cabut sendiri, pemilik, pengelola, pakai ulang refresh, atau keluar |

Patchable: `refresh_*`, `step_up_*`, `last_seen_at`, `idle_expires_at`, `name`.

### Invarian
- Satu perangkat aktif per (pengguna, `device_id`).
- `refresh_hash` unik global; hanya hash sha256 yang disimpan, tidak pernah token polos.
- Rotasi refresh lewat CAS `version`.

### Indeks
- `uq_devices_user_device` (org_id, portal_user_id, device_id), unik, kunci bisnis, parsial `status = active`.
- `uq_devices_refresh` (refresh_hash), unik, `global_scope` (token refresh dicari tanpa org).

### Retensi
Perangkat kedaluwarsa setelah 30 hari tidak aktif (`idle_expires_at`); baris dicabut tetap sebagai jejak.

### PII
`name` (nama perangkat bebas), `device_id`. `refresh_hash` bersifat rahasia dan tidak pernah masuk DTO.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`, `test_device_refresh_hash_unique_global`.

## Koleksi `estate_pending_links`

### Pemilik
`estate.identity.household_service`. Org-level, tanpa scope kawasan (R18): kawasan belum diketahui saat dibuat. Pengelola membaca lewat `project_id`.

### Penulis status
Field `status`, lewat `platform_data.transitions`.

| Dari | Ke | Pemicu |
|---|---|---|
| (awal) | `open` | BAST terbit tetapi belum ada cakupan, nomor pihak, atau terjadi konflik |
| `open` | `resolved` | Diproses ulang (cakupan baru R20, atau pembatalan BAST lain di unit yang sama T8-e) dan rumah tangga terbentuk, atau BAST dibatalkan (`detail = "dibatalkan"`) |

Patchable: `reason`, `detail`. Relink menyentuh tautan dulu (versi naik) lalu menerbitkan `handover:{hid}:issued:relink:{version}`; evaluasi ulang yang tetap `open` menulis alasan terbarunya dan menaikkan `version` lagi. Jadi cakupan atau pembatalan berikutnya selalu memakai kunci relink baru.

### Invarian
Satu tautan per BAST.

### Indeks
- `uq_pending_handover` (org_id, handover_id), unik, kunci bisnis.
- `ix_pending_project_status` (org_id, project_id, status).

### Retensi
Permanen (jejak). Yang `resolved` tidak diproses lagi.

### PII
Tidak ada.

### Uji wajib
`tests_estate/test_identity_household_schema.py`: `test_validator_rejects_stray_field`.
