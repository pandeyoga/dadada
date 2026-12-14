# Pengujian

Perintah ringkas ada di `AGENTS.md` bagian 4. Dokumen ini menjelaskan suite, harness, CI, dan uji wajib.

## Suite

| Suite | Mongo | Isi |
|---|---|---|
| `backend/tests_estate/` | Replica set (wajib) | `platform_data`, `estate` (identitas, rumah tangga, auth warga, notifikasi, log akses), hook BAST, gerbang runtime G9, G10, G16, G17, G20 |
| `backend/tests_estate_standalone/` | Standalone (wajib, tanpa replica set) | Legacy tetap jalan tanpa replica set: boot, BAST tanpa event (`test_handover_hook_standalone.py`), rute estate 503, alat data; uji teks berkas deploy T0 dan rahasia F2 |
| `backend/tests_security/` | Standalone di lokal | Suite legacy keamanan |
| `backend/tests_ai/` | Standalone di lokal | Suite legacy AI |
| `scripts/gates/tests/` | Tanpa Mongo | Tes gerbang statis, konfigurasi CI/pre-commit, dokumen ini |

Aturan menjalankan (R16):
- Satu proses pytest per direktori suite. Jangan sebut dua direktori `tests_*` dalam satu perintah. Bila
  digabung, pytest memakai `backend/pytest.ini` (xdist `-n 2`) dan seed `tests_security`/`tests_ai`
  bertabrakan di `users.email`.
- Beberapa berkas dari suite yang sama dalam satu perintah boleh (job `contract` melakukannya).
- Env `MONGO_URL` wajib. Conftest berhenti dengan pesan jelas bila tidak ada.
- `tests_estate` keluar dengan kode 3 bila Mongo tidak terjangkau atau bukan replica set.
- `tests_estate_standalone` keluar dengan kode 3 bila Mongo tidak terjangkau atau justru replica set.
- Nama DB uji estate acak (`pd_test_<hex>`) dan dihapus di akhir sesi. `ESTATE_TEST_DB` boleh
  menetapkannya.
- `tests_estate/pytest.ini` dan `tests_estate_standalone/pytest.ini` menggantikan `backend/pytest.ini`:
  serial, satu event loop sesi, `asyncio_mode = auto`.

Replica set dev: `scripts/dev/mongo_rs_init.py --host HOST:PORT [--timeout 60]` (pymongo, idempoten).
`enableTestCommands=1` wajib supaya uji `configureFailPoint failCommand` bisa jalan.

## Harness

- Fixture `tests_estate/conftest.py`: `app`, `client`, `login`, `world`, `schema`, `legacy_docs`, `refs`.
- Conftest kedua suite estate menyetel `APP_TOKEN_SECRET` (`secrets.token_urlsafe(48)`) dan
  `ESTATE_FIELD_KEY` (`Fernet.generate_key()`) acak per proses. Tidak ada nilai tetap di repo.
- `world`: org A dan B lengkap, dibangun `estate_world.build_world` sekali per sesi. Harness ini butuh
  `security` legacy untuk membuat staf, jadi letaknya di `tests_estate`, bukan di `platform_data` (R8).
  - Per org (`OrgWorld`): owner, staf, token, proyek, kawasan `active` (cakupan proyek utuh, operator,
    buku, ketentuan, periode go-live, kontak eskalasi), flag menyala, dan rumah tangga hasil BAST
    (`household_ids`, `member_ids`). Org A punya dua rumah tangga, org B satu.
  - Warga (`world.a.residents`, `world.b.residents`, tipe `Resident`): pemilik rumah tangga yang sudah
    menerima undangannya, berlogin dan berperangkat (`access_token`, `refresh_token`, `device_doc_id`,
    `notification_id`). Warga org A login lewat rute `otp/verify` dengan kode staf. Org B bukan org instance
    (R3), jadi sesinya dibuat lewat `auth_service.login`.
  - `estate_world.make_bast_unit(org, project_id, ...)` menyiapkan unit siap BAST (unit, deal, lead,
    pelanggan bernomor HP) untuk uji yang butuh BAST baru.
- Helper biasa (bukan fixture) di `tests_estate/helpers.py`, diimpor `from helpers import ...`:
  `auth`, `key`, `enable`, `insert_outbox`, `insert_finding`, `owner_user`, `insert_dead_event`,
  `was_processed`.
- `platform_data/testing/`:
  - `failpoint.failpoint(name)` (failpoint kode, aktif karena conftest menyetel `PD_TEST_FAILPOINTS=1`)
    dan `fail_command(...)` (failpoint server `configureFailPoint failCommand`);
  - `route_walker.estate_routes(app, prefixes)`, `under_prefix`, `foreign_routes`, dan `fill(path, values)`;
  - `contracts.authz_violations` dan `contracts.marker_violations` (G10), `contracts.money_violations` dan
    `contracts.concurrency_marked_routes` (G9);
  - `specs.probe_spec`, `specs.temp_spec(spec)`, `specs.installed_spec(spec)`;
  - `openapi_diff.estate_subset` dan `openapi_diff.breaking_changes` (G17).
- Penanda `@pytest.mark.concurrency(route)` mendaftarkan uji konkurensi rute uang (G9). Penanda dibaca dari
  AST modul uji, bukan dari sesi pytest, jadi menjalankan satu berkas atau `-k` tidak memberi pelanggaran
  palsu.
- Probe G10 (`tests_estate/g10_probes.py`): satu fungsi per label `x-authz` di `PROBES`, menerima
  `(client, world, route)`. Param path diisi `fill_values(world)` dari org A; param baru tanpa nilai →
  `KeyError` berpesan. Label baru tanpa probe membuat `test_every_authz_label_has_probe` gagal. Kontraknya
  ada di docstring modul dan di `tenancy-and-authz.md`.

## Snapshot

| Berkas | Uji | Perbarui |
|---|---|---|
| `quality/schema-snapshot.json` | `tests_estate/test_g16_schema_snapshot.py` (G16) | `UPDATE_SNAPSHOTS=1` |
| `quality/openapi-estate.json` | `tests_estate/test_g17_openapi_snapshot.py` (G17) | `UPDATE_SNAPSHOTS=1`; perubahan yang memutus kompatibilitas juga butuh `OPENAPI_ALLOW_BREAKING=<alasan>`, yang menambah baris di `quality/openapi-breaking-log.md` |

Setiap perbedaan membuat uji gagal. Snapshot baru wajib di-commit dan diulas penjaga data.

## Uji wajib per jenis perubahan (spec §10.8)

| Perubahan | Uji wajib |
|---|---|
| Koleksi baru | Validator menolak field liar dan tipe salah; indeks unik menolak duplikat; kartu desain (G18) |
| Endpoint baru | Lintas tenant (otomatis G10); BOLA rumah tangga lain → 404; DTO tidak membocorkan field terlarang |
| Transisi status | Semua transisi sah dan tidak sah; dua transisi bersamaan → satu 409 (`asyncio.gather` 5–10×) |
| Endpoint uang | Idempotensi (ulang sama → respons sama; body beda → 422); konkurensi; injeksi kegagalan di tengah transaksi → tidak ada sisa; invarian I-06..I-10, I-18..I-20 setelah uji |
| Ledger/alokasi | Property-based (hypothesis): ledger seimbang, I-06..I-10 terjaga |
| Handler outbox | Event diproses dua kali → efek sekali; handler gagal → retry lalu `dead`, tanpa memblokir rute |
| Perubahan legacy (daftar tertutup §5.4) | Job `legacy-standalone` hijau; hook estate yang melempar galat atau lambat tidak menggagalkan legacy; event terlewat ditangkap rekonsiliasi |
| SOS/eskalasi | Tanpa satpam, WA tersimulasi, WA gagal, 60 detik tanpa penerimaan → `no_responder`; eskalasi tersimulasi tercatat `not_delivered_simulated` |
| Fungsi tanggal | Batas bulan/tahun di zona kawasan (23:30 WIB 31 Jan) |
| Layar live | Galat, luring, *step-up*; tanpa impor demo |

Contoh di F1: `test_pd_install.py` (koleksi), `test_pd_transitions.py::test_concurrent_transitions_one_wins`
(transisi), `test_pd_idempotency.py` (idempotensi), `test_pd_outbox.py` (handler), `test_pd_bizdate.py`
(tanggal), `test_estate_manager.py` dan `test_g10_cross_tenant.py` (endpoint).

Contoh di F2: `test_identity_household_schema.py` (koleksi B), `test_handover_hook.py` dan
`tests_estate_standalone/test_handover_hook_standalone.py` (perubahan legacy #2),
`tests_security/test_portal_otp_purpose.py` (perubahan legacy #4), `test_handover_households.py` (handler
outbox dan rekonsiliasi), `test_resident_auth.py` (token, refresh, perangkat), `test_resident_members.py`
(BOLA per `hid`, izin per peran, *step-up*), `test_notifications_audit.py` (notifikasi dan log akses).
Peta bukti F2 ke uji: `docs/superpowers/plans/2026-12-13-penghuni-f2-bukti.md`.

Uji gerbang wajib membuktikan gerbang **gagal** pada masukan buruk, bukan hanya lulus pada kode sekarang.

## CI (`.github/workflows/ci.yml`)

| Job | Isi |
|---|---|
| `static` | `ruff check`, `python3 scripts/gates/run.py`, `pytest scripts/gates/tests`, render compose `deploy/compose.instance.yml` + `deploy/compose.instance.rs.yml` |
| `backend-tests` | `docker run mongo:7 --replSet rs0 ... enableTestCommands=1`, `mongo_rs_init.py`, lalu `tests_estate`, `tests_ai`, `tests_security` (satu proses per suite, di replica set) |
| `legacy-standalone` | Service mongo:7 tanpa replica set: `tests_estate_standalone`, `tests_ai` |
| `frontend` | `yarn install --ignore-engines`, `yarn lint:live` (G7, G15), jest, build |
| `security` | G12 (`g12_secret_scan.sh`, gitleaks v8.21.2 dengan sha256), G13 (`g13_dependency_audit.py`) |
| `contract` | G17: `scripts/gates/g17_openapi_breaking.py` (snapshot di merge-base vs HEAD; perubahan yang memutus wajib punya baris log baru, entri lama tidak boleh berubah; PR dibanding basis PR, push cabang bawaan dibanding commit sebelum push dan tidak dibatalkan run berikutnya, push cabang lain dibanding cabang bawaan), lalu `test_g17_openapi_snapshot.py` dan `test_pd_openapi_diff.py` di replica set |

Deviasi dari spec §10.6:
- G9, G10, G16, G20 berjalan di job `backend-tests` sebagai bagian dari `tests_estate`.
- Pemeriksaan tipe klien live terhadap OpenAPI belum ada. Klien live F2 (`services/live/`) ditulis JS tanpa
  tipe; kontraknya dijaga jest (`__tests__/live/`) dan snapshot G17 di sisi server.
- G13 frontend memakai `yarn audit` (yarn 1 tanpa lockfile ter-commit, R18), bukan `npm audit`.

## Pre-commit (`.pre-commit-config.yaml`)

Pasang sekali: `pre-commit install`. Hook:
- `ruff`: hanya direktori kode baru (filter `files:` sama dengan `include` di `ruff.toml`).
- `gates-fast`: `run.py --only G1,G2,G3,G4,G5,G6,G7,G8,G11,G19 --files <berkas berubah>`.
- `gitleaks-staged`: `scripts/gates/gitleaks_staged.sh`. Bila gitleaks belum terpasang, hook hanya
  memberi peringatan dan lulus. CI tetap memblokir.
- `file-size`: `scripts/validate_compliance.py`.
- `eslint-live`: memanggil `frontend/node_modules/.bin/eslint` untuk berkas di
  `frontend/src/prototype/services/live/`, `surfaces/live/`, dan `lib/useLive.js`. Bila `frontend/node_modules` belum ada, hook **gagal** dengan
  pesan "not found". Jalankan dulu `cd frontend && yarn install --ignore-engines`.
