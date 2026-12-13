# 0009. Idempotensi dan outbox transaksional

## Status

Diterima — 2026-12-12

## Konteks

- Klik ganda atau jaringan putus saat mengirim tidak boleh menghasilkan dua efek (M-02).
- Notifikasi, WA, dan efek turunan harus terjadi bila dan hanya bila perubahan bisnis ter-commit.
- Kanal notifikasi yang mati tidak boleh mematikan layanan keselamatan dan uang (DD-26).
- Spec §5.3 menetapkan kontrak `idempotency.py` dan `outbox.py`.

## Keputusan

Idempotensi (`platform_data.idempotency`, koleksi `pd_idempotency_keys`):
- Unik `(org_id, actor_key, route, key)`, TTL 24 jam, lease 60 detik.
- Kunci tidak ada → 428 `idempotency_key_required`. Sama dan selesai → respons diputar ulang. Sama dan sedang
  berjalan → 409 `request_in_progress`. Body beda → 422 `idempotency_key_reused`.
- Penandaan selesai ditulis **di dalam** transaksi bisnis yang sama.
- Rute memakai `require_idempotency(route)` dan `idempotency.execute(...)`.

Outbox (`platform_data.outbox`, koleksi `pd_outbox_events` dan `pd_event_consumptions`):
- `publish(session, *, org_id, topic, aggregate, payload, dedup_key, available_at=None)` di dalam transaksi
  pemanggil. `dedup_key` unik.
- Dispatcher mengklaim dengan `find_one_and_update` (lease 30 detik, `attempts + 1`). Hasil hanya ditulis bila
  lease masih milik klaim itu.
- Handler (`@outbox.handler(topic, name)`) mencatat konsumsi unik per event dan handler di transaksinya sendiri.
- Gagal → *backoff* 5, 10, 20, … detik (5 × 2^(attempts−1)), maksimal 1 jam.
- Setelah 10 kali gagal → `dead`. `retry_dead` mengembalikannya ke `pending`.
- Job (R13): `estate_outbox_dispatch` tiap 2 detik dan dibangunkan setelah commit; `estate_outbox_alerts` tiap
  60 detik.
- Lag, event `dead`, dan temuan DQ hanya peringatan di `/api/estate/ready`. Tidak pernah memengaruhi kesiapan
  atau rute (DD-26).

## Akibat

- Handler wajib idempoten dan menulis di sesinya. Efek luar (WA) bisa terkirim lebih dari sekali bila gagal
  setelah dikirim; handler wajib tahan terhadap itu.
- Event `events`/`emit()` legacy (`backend/engine.py`) tidak dipakai estate.
- F1 belum punya topik bisnis. Penghitung dasbor dan tugas pengelola untuk event `dead` menyusul.
- Runbook: `docs/engineering/runbooks/outbox-failure.md`.

## Gerbang

- G9 (`backend/tests_estate/test_g09_money_idempotency.py`): rute `x-money` wajib dependensi idempotensi dan uji
  `@pytest.mark.concurrency(route)`.
- `backend/tests_estate/test_pd_idempotency.py` (`test_executes_once_and_replays`, `test_different_body_422`,
  `test_completion_is_inside_business_transaction`, `test_concurrent_same_key_single_effect`).
- `backend/tests_estate/test_pd_outbox.py` (`test_concurrent_dispatch_effect_once`,
  `test_dead_event_does_not_block_routes`, `test_failure_backoff_then_dead`).
- `backend/tests_estate/test_pd_readiness.py::test_warnings_do_not_block`.
