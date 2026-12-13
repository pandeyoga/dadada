# 0006. Satu penulis per field status; CAS + versi + riwayat

## Status

Diterima — 2026-12-12

## Konteks

- Legacy menulis field status lewat `$set` dari banyak tempat. Dua permintaan bersamaan bisa saling timpa,
  dan transisi tidak sah tidak tercegah.
- Jejak status dibutuhkan untuk audit (I-17, R5 §6.3).
- DD-24: riwayat di dokumen (20 terakhir) ditambah `pd_state_transitions` yang *append-only*.

## Keputusan

- Setiap `CollectionSpec` dengan status mendeklarasikan `status_field` (tipe `Literal`) dan tabel `transitions`
  (`{dari: frozenset(ke)}`).
- Field status hanya ditulis lewat `platform_data.transitions.transition(repo, id, *, field, from_states,
  to_state, expected_version, reason=None, set_fields=None, session)`.
- Transisi yang tidak ada di tabel ditolak sebelum menyentuh DB: 409 `illegal_transition`.
- Update berupa CAS: filter scope + `id` + `field ∈ from_states` + `version`. Isinya `$set`, `$inc version`, dan
  `$push history` (`$slice -20`). Di sesi yang sama, satu baris masuk `pd_state_transitions`.
- Tidak cocok → 409 `state_conflict`. Tidak ada → 404. Wajib di dalam transaksi.
- Aktor diambil dari `repo.ctx` (R21). Spec §5.3 menyebut parameter `actor`; kode tidak memakainya.
- `repo.patch` tidak bisa menulis status: `patchable` tidak boleh memuat `status_field`.
- Koleksi platform `pd_*` (`base_fields=False`) ditulis modul pemiliknya sesuai kontrak (mis. `outbox`,
  `idempotency`, `invariants`). Itu satu-satunya pengecualian.

## Akibat

- Dua transisi bersamaan menghasilkan tepat satu pemenang. Yang kalah mendapat 409 dan memuat ulang.
- Klien wajib mengirim `expected_version`.
- Riwayat di dokumen dibatasi 20. Jejak lengkap ada di `pd_state_transitions`.
- Legacy tetap memakai `$set` status. Jumlahnya dibekukan ratchet G4 dan hanya boleh turun.

## Gerbang

- G4 (`scripts/gates/g04_status_single_writer.py`): B untuk kode baru, R untuk legacy.
- `backend/tests_estate/test_pd_transitions.py`: `test_illegal_transition_before_db`,
  `test_concurrent_transitions_one_wins`, `test_history_capped_at_20`, `test_requires_transaction`.
- `schema.register` menolak `patchable` yang memuat `status_field`.
