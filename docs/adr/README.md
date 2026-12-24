# Architecture Decision Records (ADR)

Keputusan arsitektur aplikasi penghuni dan lapisan datanya. Sumber: spec
`docs/superpowers/specs/2026-12-12-aplikasi-penghuni-fondasi-data-design.md` (§4 DD/PK, §10.3) dan rulings
R1–R25 rencana F1 (`docs/superpowers/plans/2026-12-12-penghuni-f1-fondasi.md`).

| No | Judul | Berkas |
|---|---|---|
| 0001 | Tenancy: `org_id`/`estate_id` otomatis lewat repository; 404 untuk milik orang lain | `0001-tenancy.md` |
| 0002 | Replica set dan transaksi; *fail closed* | `0002-replica-set-dan-transaksi.md` |
| 0003 | Ledger kawasan double-entry, hanya pembalikan; buku terpisah per operator | `0003-ledger-kawasan.md` |
| 0004 | Tanggal bisnis di zona IANA kawasan; `*_at` Date UTC | `0004-tanggal-bisnis.md` |
| 0005 | Uang: rupiah integer, basis poin, HALF_UP | `0005-uang.md` |
| 0006 | Satu penulis per field status; CAS + versi + riwayat | `0006-satu-penulis-status.md` |
| 0007 | Skema dulu: `CollectionSpec` → validator, indeks, snapshot | `0007-skema-dulu.md` |
| 0008 | Batas estate–legacy: adapter, daftar izin, daftar tertutup perubahan | `0008-batas-estate-legacy.md` |
| 0009 | Idempotensi dan outbox transaksional | `0009-idempotensi-dan-outbox.md` |
| 0010 | Auth aplikasi penghuni: token `resident_app`, perangkat, *step-up*, reuse P0 | `0010-auth-aplikasi-penghuni.md` |
| 0011 | Demo vs live di prototipe | `0011-demo-vs-live.md` |
| 0012 | Alat data legacy (backup/restore/impor/ekspor/purge/force-delete) mengecualikan koleksi estate; `is_referenced` menolak hapus (DD-27) | `0012-alat-data-legacy.md` |
| 0013 | Estate opsional per instance: `estate.enabled`, kesiapan terpisah dari liveness, hook BAST tanpa transaksi legacy (DD-25, DD-26) | `0013-estate-opsional.md` |
| 0014 | CSRF estate: rute tulis menolak Origin asing, dipasang terpusat | `0014-csrf-estate.md` |
| 0015 | Perubahan legacy F2: hook BAST (#2) dan API fungsi OTP (#4), importir baru `estate.public_api` | `0015-perubahan-legacy-f2.md` |
| 0016 | CSRF legacy: rute tulis menolak Origin asing lewat middleware | `0016-csrf-legacy.md` |
| 0017 | Restore mode ganti: siapkan dulu, baru hapus | `0017-restore-ganti-aman.md` |
| 0018 | Kiriman ulang dari nomor yang sudah punya lead dicatat, bukan dibuang | `0018-lead-kirim-ulang.md` |
| 0019 | Nomor yang lead-nya sudah dihapus mendapat lead baru saat mengirim lagi | `0019-lead-terhapus-dibuat-ulang.md` |
| 0020 | Kontak WA yang lead-nya dihapus bisa dijadikan lead lagi | `0020-kontak-wa-lead-terhapus.md` |
| 0021 | "Jadikan lead semua" hanya menangkap kontak berstatus Menunggu | `0021-jadikan-lead-semua.md` |

## Kapan ADR baru wajib

- Perubahan legacy di luar daftar tertutup spec §5.4 (ADR 0008, 0012).
- Importir `estate.public_api` baru selain `server.py`, `tenant_data.py`, `estate_refs.py` (R25, G3).
- Perubahan `backend/estate/adapters/ALLOWLIST` (G19).
- Keputusan yang membalik atau melonggarkan ADR yang ada.

## Format

- Nama berkas `NNNN-<slug>.md`. Judul `# NNNN. <judul>`.
- Subjudul wajib: `## Status`, `## Konteks`, `## Keputusan`, `## Akibat`, `## Gerbang`.
- Status: `Diusulkan — <tanggal>` (belum berlaku), `Diterima — <tanggal>`, `Diganti oleh NNNN`, atau `Ditolak`. ADR yang diterima tidak disunting isinya;
  keputusan baru ditulis sebagai ADR baru yang menggantikannya.
- Kutip DD/PK spec dan ruling rencana (R1–R25) yang menjadi dasarnya.
- `docs/adr/` dijaga penjaga data (`.github/CODEOWNERS`). Tes `scripts/gates/tests/test_docs_present.py`
  memeriksa semua ADR dan subjudulnya.
