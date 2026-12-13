# 0002. Replica set dan transaksi; *fail closed*

## Status

Diterima — 2026-12-12

## Konteks

- MongoDB produksi berjalan standalone. Transaksi multi-dokumen butuh replica set.
- Outbox harus atomik dengan perubahan bisnis. Uang harus atomik dengan ledger dan idempotensi.
- PK-01: transaksi untuk uang, *fail closed* tanpa replica set. PK-08: setiap instance produksi pindah ke
  replica set satu node, per instance, sebelum estate dinyalakan.
- DD-02: **semua** tulis estate di dalam transaksi, bukan hanya uang. Satu aturan lebih mudah diaudit.
- DD-25: T0 bukan prasyarat rilis. Instance tanpa replica set tetap harus bisa di-update.

## Keputusan

- Semua tulis estate memakai `platform_data.tx.run_in_transaction(fn)`: `with_transaction` (coba ulang
  galat transien), `readConcern: snapshot`, `writeConcern: majority`, primary.
- Semua tulis `TenantRepo`, `transition`, `outbox.publish`, dan `numbering.next_number` wajib membawa sesi yang
  sedang bertransaksi (R2). Ini lebih ketat dari "money tanpa session" di spec §5.3.
- Modul platform menulis koleksinya sendiri tanpa transaksi bila kontraknya begitu (R2): klaim outbox,
  `idempotency.begin/abandon`, `rate.hit`, `flags.disable`, `migrations.record_run`.
- `tx.detect()` memeriksa `hello` (`setName` + `isWritablePrimary`). Tanpa replica set: tulis estate 503
  `replica_set_required`, job estate tidak berjalan, startup legacy tetap lanjut. **Tidak ada** jalur cadangan
  tanpa transaksi.
- T0 per instance (R14): env instance `MONGO_TOPOLOGY=replset` + override `deploy/compose.instance.rs.yml`,
  dipasang oleh `dc()` di `deploy/lib.sh`. `deploy/add_instance.sh` langsung menulis `MONGO_TOPOLOGY=replset`.
  `deploy/backup.sh` memakai `--oplog` untuk instance replset.
- Dev dan CI (R15): mongod `--replSet rs0 --setParameter enableTestCommands=1`, diinisiasi
  `scripts/dev/mongo_rs_init.py` (pymongo, tanpa mongosh). CI memakai `docker run mongo:7 ... --replSet rs0`
  di sebuah langkah, karena service container GitHub tidak menerima argumen perintah.
- Suite (R16): `backend/tests_estate/` wajib replica set dan keluar kode 3 bila bukan.
  `backend/tests_estate_standalone/` wajib standalone.

## Akibat

- Instance lama tetap jalan tanpa perubahan. Estate mati di sana sampai T0 dan *enable*.
- Runbook: `docs/engineering/runbooks/t0-replica-set.md`. Restore mengikuti topologi instance saat ini
  (`docs/engineering/runbooks/restore.md`).
- Oplog memakai ±1 GB disk per instance (`--oplogSize 1024`).
- Deviasi dari spec:
  - §9.1 langkah 6 mengubah `deploy/compose.instance.yml` dan `deploy/docker-compose.yml`. Kode memakai
    override; kedua berkas itu tidak diubah. Stack lama satu domain tidak mendapat T0 (R14).
  - §9.3 menyebut `docker run mongo:7` di `localhost:27017` untuk dev. Dev repo ini memakai mongod kedua di
    port 27018; CI memakai `docker run` (R15).
  - Retensi bertingkat dan uji restore mingguan (§9.4) masuk F6 (R14).

## Gerbang

- `backend/tests_estate/test_pd_tx.py`: `test_transient_error_is_retried`, `test_non_transient_error_leaves_nothing`,
  `test_unavailable_raises_replica_set_required`.
- `backend/tests_estate/test_pd_repo.py::test_writes_require_transaction_and_model_type`.
- Job CI `legacy-standalone` (`backend/tests_estate_standalone/`), termasuk `test_deploy_t0.py` untuk berkas deploy.
- `scripts/gates/tests/test_ci_config.py::test_ci_jobs_and_replica_set`.
- `/api/estate/ready` melaporkan `replica_set_required`.
