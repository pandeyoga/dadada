# 0013. Estate opsional per instance: `estate.enabled`, kesiapan terpisah dari liveness, hook BAST tanpa transaksi legacy (DD-25, DD-26)

## Status

Diterima — 2026-12-12

## Konteks

- Instance pelanggan harus bisa di-update tanpa jendela pemeliharaan. Modul baru tidak boleh menjadi titik gagal
  modul lama (DD-25).
- Healthcheck container dan `deploy/update.sh` memakai liveness legacy `/api/health`. Bila kesiapan estate ikut
  memengaruhinya, instance tanpa replica set akan gagal di-rollout.
- Kanal notifikasi yang mati tidak boleh mematikan layanan keselamatan dan uang (DD-26).
- BAST legacy (`handover_engine`) tidak berjalan dalam transaksi dan harus tetap begitu.

## Keputusan

- **Flag per org (R3).** `pd_instance_flags`, `id = org_id`. Produksi satu org per instance, tetapi dev punya
  beberapa org.
  - *Enable*: `POST /api/manager/v1/instance/estate-enable`. Hanya owner org, di dalam transaksi, wajib
    `Idempotency-Key`, dan hanya saat kesiapan hijau.
  - *Disable*: `POST /api/manager/v1/instance/estate-disable`. Tanpa transaksi dan tanpa kunci, karena
    idempoten secara alami dan harus tetap bisa dipakai saat rollback T0 tanpa replica set.
  - Spec §5.3 menyebut "satu dokumen per instance". Kode menyimpan satu dokumen per org (R3).
- **Kesiapan terpisah dari liveness (R6).** `GET /api/estate/ready` publik. Jawabannya hanya kode masalah dan
  angka peringatan, tanpa nama koleksi (rincian di log). 200 bila siap, 503 bila tidak.
  - Yang memblokir hanya dua (DD-26): replica set/transaksi tidak tersedia, atau validator/indeks wajib hilang
    atau menyimpang.
  - Peringatan F1: `outbox_lag_seconds`, `outbox_dead`, `dq_open`. Peringatan WA masuk F5.
  - `/api/health` tetap liveness untuk healthcheck container dan `update.sh`. Kesiapan estate tidak pernah
    menggagalkan container atau menghentikan rollout.
- **Urutan gerbang rute (R7).** Rute baca hanya diperiksa `estate_disabled`. Rute tulis: `replica_set_required`
  → `estate_not_ready` → `estate_disabled`. Rute *enable* melewati pemeriksaan flag.
- **Tidak pernah membuat legacy gagal.** Hook di `server.py` dibungkus `try`. Fungsi `public_api` menangkap
  galatnya sendiri. Job estate hanya berjalan untuk org dengan `estate.enabled` dan hanya bila transaksi
  tersedia (R13).
- **T0 per instance (R14).** Opt-in `MONGO_TOPOLOGY=replset` + `deploy/compose.instance.rs.yml`. Instance lama
  tidak berubah sampai runbook dijalankan. Backup replset memakai `--oplog`.
- **Hook BAST tanpa transaksi legacy (keputusan untuk F2).** Perubahan legacy #2 **tidak** membungkus
  `issue()`/`cancel()` di `handover_engine` dalam transaksi. Setelah tulis legacy selesai, legacy akan memanggil
  `public_api.record_handover_event(handover, state)`: idempoten (`dedup_key`), tidak pernah melempar, tidak
  melakukan apa-apa bila estate mati. Event yang terlewat ditangkap `handover_reconcile`.
  - Status kode F1: `record_handover_event` dan `handover_reconcile` **belum ada**. `public_api` F1 hanya punya
    `register`, `startup`, `register_jobs`, `ready`, `owned_collections`, `is_referenced`, `referenced_ids` (R1). `handover_engine.py` belum
    disentuh.

## Akibat

- Versi yang memuat estate boleh dipasang di instance mana pun. Tanpa replica set: legacy (termasuk terbit dan
  batal BAST) jalan, `/api/health` 200, rute estate 503, `/api/estate/ready` 503.
- Estate menyala per org, terpisah dari T0, dan boleh di hari lain. Rollback pertama selalu *disable*.
- Runbook: `docs/engineering/runbooks/t0-replica-set.md`.
- Pengguna yang memantau kesiapan estate harus memakai `/api/estate/ready`, bukan `/api/health`.

## Gerbang

- Job CI `legacy-standalone`, `backend/tests_estate_standalone/test_standalone_boot.py`:
  `test_standalone_boot_and_bast`, `test_ready_503_replica_set_required`, `test_estate_routes_503`,
  `test_schema_installed_and_jobs_noop`.
- `backend/tests_estate/test_estate_boot.py`: `test_ready_route_and_health`, `test_ready_route_503_hides_names`,
  `test_public_api_never_raises`, `test_server_hooks_are_guarded`, `test_jobs_noop_when_disabled`.
- `backend/tests_estate/test_pd_flags.py`, `test_pd_readiness.py`, `test_estate_manager.py`
  (`test_enable_requires_key_and_replays`, `test_disable_without_key_even_when_not_ready`).
