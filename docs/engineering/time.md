# Waktu dan tanggal bisnis

ADR 0004. Kode: `backend/platform_data/bizdate.py`. Gerbang: G11.

## Tiga jenis nilai waktu

| Nama field | Tipe | Arti |
|---|---|---|
| `*_at` | datetime aware UTC, disimpan sebagai BSON Date | Saat kejadian. Selalu UTC |
| `*_date` | string `YYYY-MM-DD` | Tanggal bisnis di zona kawasan (mis. jatuh tempo) |
| `period` | string `YYYY-MM` | Periode tagihan di zona kawasan. Dihitung saat menulis |

- Indeks TTL hanya bekerja pada Date. Karena itu `*_at` bukan string (DD-03).
- `collections.database()` memakai codec UTC aware. Date yang dibaca dari Mongo selalu aware.
- Jangan pernah menyimpan datetime naif.

## Fungsi

| Fungsi | Isi |
|---|---|
| `now_utc()` | Satu-satunya sumber "sekarang" untuk kode baru |
| `local_date(at, tz="Asia/Jakarta")` | Tanggal lokal dari datetime aware. Datetime naif ditolak `ValueError` |
| `estate_today(estate, now=None)` | Hari ini di zona `estate["timezone"]` (bawaan `Asia/Jakarta`) |
| `period_of(date_str)` | `YYYY-MM-DD` → `YYYY-MM`. Tanggal mustahil (mis. 2027-02-30) ditolak |
| `period_of_instant(at, tz)` | Periode lokal dari datetime aware |
| `due_date_for(period, settings)` | `YYYY-MM-<due_day>`. `due_day` 1..28 (bawaan 10) |

Zona kawasan yang sah ada di model `estates`: `Asia/Jakarta`, `Asia/Makassar`, `Asia/Jayapura`.

## Larangan (G11)

- `datetime.utcnow()`, `date.today()`, dan `datetime.now()` tanpa zona.
- Kode baru diblokir. Legacy dihitung ratchet (`quality/ratchet-baseline.json`).
- Pengganti: `bizdate.now_utc()` dan `bizdate.estate_today(estate)`.

## Batas periode

Periode dihitung di zona kawasan, bukan jam server:

| Saat (WIB) | `period` |
|---|---|
| 23:30, 31 Jan 2027 | `2027-01` |
| 00:30, 1 Feb 2027 | `2027-02` |
| 23:30, 31 Des 2026 | `2026-12` |

Diuji oleh `tests_estate/test_pd_bizdate.py::test_period_boundary_wib`. Setiap fungsi tanggal baru wajib
punya uji batas seperti ini (spec §10.8).

## Job terjadwal

APScheduler berjalan dalam UTC. `estate_invariants_nightly` dijadwalkan cron 19:30 UTC (02:30 WIB). Jadwal
per zona kawasan menyusul di F3 (R13).

## Tanggal dari luar

Tanggal terima pembayaran diambil dari bukti atau rekening, bukan dari jam server (N-21). Simpan sebagai
`*_date` lokal kawasan, dengan `*_at` terpisah untuk saat pencatatan.
