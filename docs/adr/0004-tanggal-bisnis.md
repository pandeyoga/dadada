# 0004. Tanggal bisnis di zona IANA kawasan; `*_at` Date UTC

## Status

Diterima — 2026-12-12

## Konteks

- Legacy mencampur string ISO, datetime naif, dan jam server. Batas bulan WIB berbeda dengan UTC: transaksi
  00:30 WIB 1 Feb tercatat 31 Jan di UTC.
- Periode tagihan dan jatuh tempo adalah konsep lokal kawasan (R1 §9.4, I-14, N-21).
- Indeks TTL Mongo hanya bekerja pada BSON Date (DD-03). R5 memakai string ISO; spec memilih Date.
- Kawasan bisa berada di WIB, WITA, atau WIT.

## Keputusan

- `*_at` = datetime aware UTC, disimpan sebagai BSON Date (DD-03).
- `*_date` = string `YYYY-MM-DD` di zona kawasan. `period` = `YYYY-MM`, dihitung saat menulis.
- Zona per kawasan memakai nama IANA di `estates.timezone` (`Asia/Jakarta`, `Asia/Makassar`, `Asia/Jayapura`;
  bawaan `Asia/Jakarta`).
- Satu sumber "sekarang": `platform_data.bizdate.now_utc()`. Fungsi lain: `local_date`, `estate_today`,
  `period_of`, `period_of_instant`, `due_date_for`.
- Datetime naif ditolak (`ValueError`).
- `platform_data.collections.database()` memakai codec `tz_aware=True` UTC, jadi Date yang dibaca selalu aware.
- Kode baru dilarang memakai `datetime.utcnow`, `date.today`, dan `datetime.now()` tanpa zona.

## Akibat

- Legacy tidak diubah. Pemakaian waktu naif di legacy dibekukan ratchet G11.
- APScheduler berjalan dalam UTC. `estate_invariants_nightly` dijadwalkan cron 19:30 UTC (02:30 WIB). Jadwal
  per zona kawasan menyusul di F3 (R13).
- Setiap fungsi tanggal baru wajib punya uji batas bulan/tahun di zona kawasan (spec §10.8).
- Tanggal terima pembayaran diambil dari bukti atau rekening, bukan jam server (N-21).

## Gerbang

- G11 (`scripts/gates/g11_time_money_hygiene.py`): B untuk kode baru, R untuk legacy.
- `backend/tests_estate/test_pd_bizdate.py::test_period_boundary_wib` (23:30 WIB 31 Jan 2027 → `2027-01`;
  00:30 WIB 1 Feb 2027 → `2027-02`; 23:30 WIB 31 Des 2026 → `2026-12`).
- `backend/tests_estate/test_pd_bizdate.py::test_naive_rejected_and_today`.
