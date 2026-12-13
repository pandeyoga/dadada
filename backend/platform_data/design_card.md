# Kartu desain: koleksi platform `pd_*`

Kartu ini milik paket `backend/platform_data`. Satu bagian per koleksi, masing-masing dengan tujuh
subjudul tetap (R9). Sumber kebenaran skema adalah model di `backend/platform_data/specs.py`;
snapshotnya ada di `quality/schema-snapshot.json` (G16).

Aturan bersama semua koleksi di kartu ini:

- `base_fields=False`: model menulis semua field sendiri. Field wajib kecuali yang bertipe `| None`.
- Validator `$jsonSchema` menolak field liar (`additionalProperties: false`).
- `*_at` = BSON Date UTC. Tidak ada uang di koleksi platform (`money=False`).
- Semua tulis dilakukan oleh modul pemilik sesuai kontraknya (R2).

## Koleksi `pd_idempotency_keys`

### Pemilik
`platform_data.idempotency` (`begin`, `complete`, `abandon`).

### Penulis status
Hanya `platform_data.idempotency`. Transisi: `in_progress → completed` (`complete`, di dalam transaksi
bisnis). `abandon` menghapus catatan `in_progress` milik permintaan yang gagal; itu bukan transisi status.

### Invarian
- Satu kunci per `(org_id, actor_key, route, key)`.
- `body_hash` tidak berubah sejak `begin`; kunci yang sama dengan body berbeda ditolak `idempotency_key_reused`.
- `completed` selalu punya `response_status`, `response_body`, dan `completed_at`.
- `in_progress` dengan `lease_until` lewat boleh diambil alih oleh permintaan ulang.

### Indeks
- `uq_idem` (org_id, actor_key, route, key), unik, kunci bisnis.
- `ttl_idem` (created_at), TTL 86400 detik.

### Retensi
TTL 24 jam dari `created_at` (`ttl_idem`).

### PII
Tidak ada. `response_body` hanya berisi jawaban rute (id dan status), bukan data pribadi polos.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji idempotensi Task 9 (ulang kirim, body berbeda, lease kedaluwarsa).
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_outbox_events`

### Pemilik
`platform_data.outbox` (`publish` dalam transaksi, dispatcher, handler).

### Penulis status
Hanya `platform_data.outbox`. Transisi: `pending → done`, `pending → dead` (dispatcher), dan
`dead → pending` (`retry_dead`, dengan `attempts` kembali 0).

### Invarian
- `dedup_key` tersimpan `<org_id>:<kunci pemanggil>` dan unik global; publish ganda dengan kunci sama di
  org yang sama tidak membuat event kedua, org lain tetap mendapat event sendiri.
- `attempts ≥ 0` dan hanya naik saat klaim.
- `done` punya `done_at`; `lease_until` kosong setelah event selesai diproses.
- Event `dead` tidak memblokir rute dan tidak membuat kesiapan merah (hanya peringatan `outbox_dead`).

### Indeks
- `uq_outbox_dedup` (dedup_key), unik, kunci bisnis, `global_scope`.
- `ix_outbox_claim` (status, available_at), `global_scope` (klaim dispatcher lintas org).
- `ix_outbox_org` (org_id, status, available_at).

### Retensi
Permanen di F1. Retensi outbox ditinjau ulang di F6.

### PII
Payload tanpa PII polos; id saja. `last_error` dibatasi 2000 karakter dan tidak memuat isi payload.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Task 10 `test_concurrent_dispatch_effect_once` dan `test_dead_event_does_not_block_routes`.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_event_consumptions`

### Pemilik
`platform_data.outbox` (dispatcher mencatat konsumsi per handler).

### Penulis status
Tidak ada field status. Dokumen hanya disisipkan sekali dan tidak diubah.

### Invarian
- Satu konsumsi per `(org_id, event_id, handler)`: efek handler terjadi tepat sekali.
- Dicatat dalam transaksi yang sama dengan efek handler.

### Indeks
- `uq_consumption` (org_id, event_id, handler), unik, kunci bisnis.

### Retensi
Permanen.

### PII
Tidak ada.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Task 10 `test_concurrent_dispatch_effect_once`.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_state_transitions`

### Pemilik
`platform_data.transitions` (`transition()`).

### Penulis status
Tidak ada field status. Koleksi ini adalah jejak audit transisi status koleksi lain; hanya disisipkan.

### Invarian
- Satu baris per versi entitas: `(org_id, collection, entity_id, field, version)` unik.
- `version ≥ 2` (versi baru setelah transisi; versi 1 adalah sisipan awal).
- Ditulis dalam session transaksi yang sama dengan perubahan status entitas.
- `actor` selalu terisi (`ActorRef`).

### Indeks
- `uq_state_transition` (org_id, collection, entity_id, field, version), unik, kunci bisnis.

### Retensi
Permanen (jejak audit).

### PII
Tidak ada. `reason` berisi alasan operasional, bukan data pribadi.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji transisi Task 7.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_doc_counters`

### Pemilik
`platform_data.numbering`.

### Penulis status
Tidak ada field status.

### Invarian
- Satu penghitung per `(org_id, scope, doc_type, year)`.
- `value ≥ 1` dan hanya naik (`$inc` dalam transaksi); nomor tidak pernah dipakai ulang.

### Indeks
- `uq_doc_counter` (org_id, scope, doc_type, year), unik, kunci bisnis.

### Retensi
Permanen.

### PII
Tidak ada.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji penomoran Task 11.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_dq_findings`

### Pemilik
`platform_data.invariants` (pemeriksa invarian dan job `estate_invariants_nightly`).

### Penulis status
Hanya `platform_data.invariants`. Transisi: `open → resolved`, `resolved → open` (temuan muncul lagi).

### Invarian
- Satu temuan per `(org_id, check, entity_key)`; pemeriksaan ulang memperbarui `last_seen_at`.
- `resolved` punya `resolved_at`.
- `severity` ∈ {`critical`, `warning`}; `detail` maksimal 2000 karakter.

### Indeks
- `uq_dq_finding` (org_id, check, entity_key), unik, kunci bisnis.
- `ix_dq_open` (org_id, status), untuk hitungan `dq_open` di kesiapan.

### Retensi
Permanen.

### PII
Tidak ada. `detail` menyebut id entitas, bukan data pribadi.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji invarian Task 11.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_migration_runs`

### Pemilik
`platform_data.migrations` (`record_run`).

### Penulis status
Tidak ada field status. `outcome` (`ok`/`failed`) ditulis sekali per run dan tidak diubah.

### Invarian
- Satu catatan per `(org_id, name, ran_at)`.
- `detail` maksimal 2000 karakter.

### Indeks
- `uq_migration_run` (org_id, name, ran_at), unik, kunci bisnis.

### Retensi
Permanen.

### PII
Tidak ada.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji migrasi Task 11.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_rate_counters`

### Pemilik
`platform_data.rate` (`hit`).

### Penulis status
Tidak ada field status.

### Invarian
- Satu penghitung per `(org_id, bucket, window_start)`; `window_start` dibulatkan ke awal jendela (UTC).
- `count ≥ 1`, hanya naik lewat `$inc` atomik (upsert).
- `expires_at = window_start + jendela + 60 detik`.

### Indeks
- `uq_rate_bucket` (org_id, bucket, window_start), unik, kunci bisnis.
- `ttl_rate` (expires_at), TTL 0 detik.

### Retensi
TTL: dokumen dihapus Mongo setelah `expires_at` (`ttl_rate`).

### PII
Tidak ada. `bucket` memakai id (mis. `sos:<id>`), bukan nomor telepon atau nama.

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji batas laju Task 9.
- `backend/tests_estate/test_g16_schema_snapshot.py`

## Koleksi `pd_instance_flags`

### Pemilik
`platform_data.flags` (`enable` dalam transaksi dengan Idempotency-Key; `disable` tanpa transaksi, R3).

### Penulis status
Tidak ada field status. `estate.enabled` diubah hanya oleh `platform_data.flags`.

### Invarian
- Satu dokumen per org: `id = org_id` (R3), `uq_instance_flag` unik.
- `estate.enabled=true` punya `enabled_by` dan `enabled_at`; disable mengisi `disabled_by` dan `disabled_at`.
- `disable` tetap bisa dipakai tanpa replica set (rollback T0).

### Indeks
- `uq_instance_flag` (org_id), unik, kunci bisnis.

### Retensi
Permanen.

### PII
Tidak ada. Aktor disimpan sebagai `ActorRef` (tipe + id).

### Uji wajib
- `backend/tests_estate/test_pd_schema.py::test_pd_validators_accept_module_documents`
- Uji flag Task 8.
- `backend/tests_estate/test_g16_schema_snapshot.py`
