# Suite keamanan P0

Uji in-process (FastAPI + `httpx.ASGITransport`) ke MongoDB lokal dengan DB sendiri. Tidak butuh server HTTP.

## Menjalankan

```bash
export MONGO_URL=mongodb://127.0.0.1:27017   # wajib; tanpa ini conftest berhenti
cd backend && python -m pytest tests_security -q
```

- `SEC_TEST_DB` (bawaan `estora_sec_test`): hanya DB ini yang di-drop saat sesi mulai.
- Semua nilai rahasia uji dibangkitkan dengan `secrets`; tidak ada literal di kode uji.
- `test_probe_coverage.py` memastikan tiap probe R3 yang dibalik (T01, T02, T05, T05b, T06-T15, T23, T24,
  T26-T28; T25 dikecualikan, ruling R2) punya uji bernama `test_<id>_*`.
- `test_r3_chains.py` menguji rantai eksploit multi-langkah (S-01, S-02, S-06).
- Di produksi, OTP portal hanya diterbitkan bila bisa sampai: WA live, kanal aktif, dan template OTP
  approved (I1, `portal_otp.otp_deliverable`). Uji produksi yang butuh OTP terbit memakai fixture
  `wa_live` (ketiga syarat dianggap terpenuhi tanpa jaringan; pengiriman tetap lewat adapter simulasi).
  Uji jalur kanal sungguhan memakai fixture `kanal_live` di `test_portal_otp.py`.

## Env server dev untuk uji HTTP lama dan gerbang `scripts/verify_*.py`

Uji di `backend/tests`, `backend/backend_test*.py`, dan `scripts/verify_*.py` berjalan ke server dev. Setel di
`backend/.env` server dev (ENV bukan production):

| Env | Nilai |
|---|---|
| `PORTAL_MASTER_OTP` | angka acak 6 digit (dibaca lewat `scripts/_portal_master.py`) |
| `PORTAL_OTP_COOLDOWN_S` | `0` |
| `PORTAL_OTP_MAX_SENDS_PER_HOUR` | `1000` |
| `PORTAL_OTP_IP_MAX` | `1000` |
| `PORTAL_OTP_VERIFY_IP_MAX` | `1000` |
| `LOGIN_MAX_FAILURES` | `1000` |
| `SEED_DEMO_USERS` | `true` |
| `DEMO_USER_PASSWORD` | sandi demo lama; lihat `git show 510c1aa:backend/seed.py` baris 28 (ruling R8) |

Uji lama yang butuh OTP master akan `skip` (pytest) atau keluar kode 2 (skrip verifikasi) bila
`PORTAL_MASTER_OTP` tidak disetel.
