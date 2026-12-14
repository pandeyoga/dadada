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
