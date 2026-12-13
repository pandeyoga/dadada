# AGENTS.md: aturan kerja repo ini

Berkas ini sumber utama aturan untuk pengembang dan agen. `CLAUDE.md` hanya mengimpornya.

- Desain: `docs/superpowers/specs/2026-12-12-aplikasi-penghuni-fondasi-data-design.md` (disebut "spec").
- Keputusan: `docs/adr/` (ADR 0001–0014). Panduan: `docs/engineering/`. Runbook: `docs/engineering/runbooks/`.
- Bila berkas ini berbeda dengan kode, kode yang berlaku. Perbaiki berkas ini di PR yang sama.

## 1. Peta repo

| Path | Isi | Status |
|---|---|---|
| `backend/` (`server.py`, `routers/`, `db.py`, modul lain) | Aplikasi legacy (FastAPI + Motor) | Legacy. Berubah hanya lewat daftar tertutup spec §5.4. Pelanggaran lama dibekukan ratchet |
| `backend/platform_data/` | Primitif bersama: `collections` (satu-satunya pintu Mongo), `tx`, `repo`, `schema`, `registry`, `specs` (9 koleksi `pd_*`), `transitions`, `indexes`, `readiness`, `flags`, `idempotency`, `outbox`, `numbering`, `money`, `bizdate`, `invariants`, `migrations`, `rate`, `failpoints`, `errors`, `t0_check` | Kode baru |
| `backend/platform_data/testing/` | Harness uji bebas legacy: `failpoint`, `route_walker`, `contracts` (G9/G10), `specs` (`temp_spec`), `openapi_diff` (G17) | Kode baru |
| `backend/estate/` | `public_api.py` (satu-satunya modul estate untuk legacy), `spec_modules.py`, `jobs.py`, `api/` (`ready_v1`, `manager_v1`, `deps`, `errors`), `adapters/` (`staff_auth`, `units`, `ALLOWLIST`), `identity/` (koleksi `estates`) | Kode baru, mati secara bawaan |
| `backend/estate_refs.py` | Helper legacy: tolak 409 bila data legacy dirujuk estate | Legacy, daftar tertutup #8 |
| `backend/tests_estate/`, `backend/tests_estate_standalone/` | Suite estate (replica set) dan suite standalone | Kode baru |
| `backend/tests_security/`, `backend/tests_ai/` | Suite legacy | Legacy |
| `frontend/src/prototype/` | Prototipe aplikasi penghuni. Sekarang semuanya demo; klien live (`services/live/`) menyusul di F2 | Demo, karantina G15 |
| `scripts/gates/` | Gerbang statis (`run.py`, `run.sh`, `gNN_*.py`), G12 (`g12_secret_scan.sh`), G13 (`g13_dependency_audit.py`), tes gerbang (`tests/`) | Alat |
| `scripts/dev/` | `mongo_rs_init.py` (inisiasi replica set), `install_backend_deps.sh` | Alat |
| `quality/` | `ratchet-baseline.json`, `ratchet-log.md`, `schema-snapshot.json` (G16), `openapi-estate.json` dan `openapi-breaking-log.md` (G17), `audit-exceptions.json` (G13) | Dijaga penjaga data |
| `deploy/` | Skrip deploy multi-instance (`lib.sh`, `add_instance.sh`, `update.sh`, `backup.sh`), override replica set `compose.instance.rs.yml` | Ops |
| `.github/workflows/ci.yml`, `.pre-commit-config.yaml`, `.github/CODEOWNERS`, `ruff.toml`, `.gitleaks.toml`, `.gitleaksignore`, `frontend/eslint.config.js` | CI dan higiene | Alat |

Isi estate di F1:
- Koleksi: `estates` dan 9 koleksi `pd_*`.
- Rute: `GET /api/estate/ready`, `POST /api/manager/v1/instance/estate-enable`, `POST /api/manager/v1/instance/estate-disable`, `GET /api/manager/v1/estates/{eid}`.
- Job: `estate_outbox_dispatch`, `estate_outbox_alerts`, `estate_invariants_nightly`.

## 2. Aturan keras

Setiap aturan punya ADR dan gerbang. Gerbang mode B memblokir kode baru. Mode R adalah ratchet untuk legacy.

| # | Aturan | ADR | Gerbang |
|---|---|---|---|
| 1 | Kode baru menyentuh Mongo hanya lewat `platform_data` (`collections.py`, `repo.scoped`). Setiap koleksi wajib punya `CollectionSpec` terdaftar | 0007, 0001 | G2, G5 |
| 2 | Router tidak mengimpor atau memakai `db`, motor, atau koleksi | 0008 | G1 (B untuk `estate/api`, R untuk legacy) |
| 3 | Field status hanya ditulis lewat `platform_data.transitions.transition()` | 0006 | G4 |
| 4 | Semua tulis estate berjalan di dalam transaksi (`tx.run_in_transaction`). Repo menolak tulis tanpa sesi bertransaksi | 0002 | `test_pd_repo.py`, `test_pd_tx.py` |
| 5 | Rute uang (`x-money: true`) wajib bergantung pada `require_idempotency` dan punya uji `@pytest.mark.concurrency(route)` | 0009 | G9 |
| 6 | Uang = int rupiah (`money.Rupiah`). Persen dalam basis poin. Pembulatan `ROUND_HALF_UP`. Tanpa `float` dan `round(` di jalur uang | 0005 | G11 |
| 7 | `*_at` = datetime aware UTC (`bizdate.now_utc()`). `*_date` = `YYYY-MM-DD` di zona kawasan. `period` = `YYYY-MM`. Dilarang `datetime.utcnow`, `date.today`, `datetime.now()` tanpa zona | 0004 | G11 |
| 8 | Tanpa nilai bawaan untuk env bernama `*SECRET*`, `*KEY*`, `*PASSWORD*`, `*OTP*`, `*PEPPER*`, `*TOKEN*`. Tanpa rahasia ter-commit | 0010 | G6, G12 |
| 9 | Tanpa modul `random` (Python) dan `Math.random` (klien live) untuk kode, token, dan id | 0010 | G7 |
| 10 | Estate menyentuh legacy hanya lewat `estate/adapters/` dan `adapters/ALLOWLIST`. Legacy hanya mengimpor `estate.public_api`, dan hanya dari `server.py`, `tenant_data.py`, `estate_refs.py` (R25). Perubahan legacy hanya yang ada di daftar tertutup spec §5.4 | 0008 | G2, G3, G19 |
| 11 | Estate tidak boleh membuat legacy gagal: startup, healthcheck `/api/health`, rollout `deploy/update.sh`, dan BAST tetap jalan. Fungsi `public_api` tidak pernah melempar, kecuali kontrak gagal-tertutup rujukan | 0013 | CI `legacy-standalone`, `test_estate_boot.py::test_public_api_never_raises`, `test_server_hooks_are_guarded` |
| 12 | Alat data legacy (backup, restore, impor/ekspor, purge, force-delete) tidak menyentuh koleksi estate. Hapus atau purge data yang dirujuk estate ditolak 409 | 0012 | G20 (`tests_estate/test_g20_legacy_tools.py`) |
| 13 | Peringatan outbox dan DQ tidak memblokir rute. Estate tidak siap hanya bila replica set tidak ada atau validator/indeks wajib hilang/menyimpang | 0009, 0013 | `test_pd_readiness.py::test_warnings_do_not_block`, `test_pd_outbox.py::test_dead_event_does_not_block_routes` |
| 14 | Milik org lain → 404, bukan 403. Setiap rute estate mendeklarasikan `x-authz` | 0001 | G10 |
| 15 | Data demo tidak masuk jalur live. `services/live` tidak mengimpor demo, store, atau fixture. Jumlah `useProto(` tidak naik | 0011 | G15 |
| 16 | Model baru memakai `ConfigDict(extra="forbid", strict=True)`. Koleksi platform berawalan `pd_`. Indeks diawali `("org_id", 1)`, kecuali TTL satu field dan `global_scope=True` | 0007 | G5, `schema.register` menolak |
| 17 | Skema dan OpenAPI estate sama dengan snapshot. Perubahan yang memutus kompatibilitas wajib versi path baru | 0007 | G16, G17 |
| 18 | Galat estate memakai `application/problem+json` (`estate/api/errors.py`). Validasi pydantic tetap 400 lewat handler global `server.py` (R22) | 0008 | `test_estate_boot.py::test_problem_response_shape` |
| 19 | Rute tulis estate menolak `Origin`/`Referer` asing (CSRF), lewat `require_same_origin` yang dipasang `public_api.register` di semua router estate. Origin lain dipercaya hanya lewat `CORS_ORIGINS`/`ESTATE_TRUSTED_ORIGINS` | 0014 | `test_estate_csrf.py` |

Batas lain (Global Constraints rencana F1):
- Ukuran berkas: `.py` ≤ 800 baris, JS ≤ 500, berkas di `utils/` dan `services/` ≤ 300 (G14, `scripts/validate_compliance.py`).
- Tidak ada literal `mongodb://` di `.py` backend (G14). Conftest wajib membaca env `MONGO_URL`.
- Batas impor `platform_data` dan `estate`: lihat `docs/engineering/data-layer.md` (G2).

## 3. Membuat koleksi atau endpoint baru

Urutannya wajib. Rincian ada di `docs/engineering/data-layer.md`.

1. **Kartu desain.** Tambah bagian ``## Koleksi `<nama>` `` di `design_card.md` paket konteks. Pakai `docs/engineering/design-card-template.md`. Ketujuh subjudul wajib berisi (G18).
2. **`CollectionSpec`.** Tulis model dan `register(CollectionSpec(...))` di `<konteks>/models.py`. Daftarkan modulnya di `backend/estate/spec_modules.py` (estate) atau `SPEC_MODULES` di `backend/platform_data/registry.py` (platform). `CollectionSpec(` di modul lain ditolak G5.
3. **Indeks.** Minimal satu `IndexSpec(..., unique=True, business_key=True)`. Mengubah opsi indeks wajib memakai nama indeks baru (R5).
4. **Penulis dan pembaca.** Tulis di `service.py` lewat `repo.scoped(...)` di dalam `tx.run_in_transaction`. Status lewat `transitions.transition`. Baca di `queries.py`.
5. **Endpoint.** Router di `backend/estate/api/<nama>_v1.py`, didaftar di `ROUTERS` (`backend/estate/api/__init__.py`).
   - Wajib `openapi_extra={"x-authz": ..., "x-money": bool}`. Tambah `"x-scope": "estate"` bila path membawa `{eid}`.
   - Pakai dependensi `gate(write=...)`, `require_org_owner`, dan `require_idempotency(route)` dari `estate/api/deps.py`.
   - Body bertipe `dict`/`Any` dan `Request.json()` dilarang (G8).
6. **Uji wajib** menurut spec §10.8. Tabelnya ada di `docs/engineering/testing.md`.
7. **Snapshot.** Jalankan ulang G16/G17 dengan `UPDATE_SNAPSHOTS=1`, lalu commit `quality/schema-snapshot.json` dan `quality/openapi-estate.json`:
   ```bash
   cd backend && UPDATE_SNAPSHOTS=1 MONGO_URL="$RS_URL" python -m pytest \
     tests_estate/test_g16_schema_snapshot.py tests_estate/test_g17_openapi_snapshot.py -q
   ```
   Perubahan yang memutus kompatibilitas pada path `/vN` tetap gagal, kecuali `OPENAPI_ALLOW_BREAKING=<alasan>`. Pakai ini hanya bersama versi path baru.
   Dengan alasan itu, tes menambah baris di `quality/openapi-breaking-log.md`. Commit baris itu bersama snapshot.
   Job CI `contract` menjalankan `scripts/gates/g17_openapi_breaking.py`. Skrip itu membandingkan snapshot di merge-base dengan HEAD dan gagal bila ada perubahan yang memutus tanpa baris log baru (format `- <tanggal> · <alasan> · <perubahan>`), atau bila entri log lama diubah atau dihapus.
   Bila CI melaporkan perubahan yang belum tercatat (mis. perubahan berlapis di satu cabang), tambahkan barisnya dengan `python3 scripts/gates/g17_openapi_breaking.py --base origin/main --write-log '<alasan>'`.
8. **Persetujuan penjaga data** (bagian 6).

## 4. Menjalankan gerbang dan tes

Persiapan sekali: `bash scripts/dev/install_backend_deps.sh` (dependensi backend + alat dev).

Gerbang statis dari akar repo:

```bash
scripts/gates/run.sh                                  # sama dengan: python3 scripts/gates/run.py
python3 scripts/gates/run.py --only G1,G4             # gerbang tertentu
python3 scripts/gates/run.py --files backend/x.py     # hanya berkas ini
python3 -m pytest scripts/gates/tests -q              # tes gerbang
ruff check                                            # lint kode baru (cakupan di ruff.toml)
```

- `run.py` menjalankan G1–G8, G11, G14, G15, G18, G19. Baris terakhirnya `GERBANG LULUS` atau `GERBANG GAGAL`.
- G12: `bash scripts/gates/g12_secret_scan.sh` (butuh gitleaks v8.21.2; exit 2 bila tidak terpasang).
- G13: `python3 scripts/gates/g13_dependency_audit.py --python backend/requirements.txt --frontend frontend`. Butuh jaringan. Exit 2 berarti audit tidak tersedia, bukan bersih.
- G15 (eslint): `cd frontend && yarn lint:live`.
- G9, G10, G16, G17, G20 berupa pytest di `backend/tests_estate/`. Aturan breaking G17 terhadap basis: `python3 scripts/gates/g17_openapi_breaking.py --base <sha> [--fallback origin/main] [--write-log <alasan>]`.

MongoDB replica set untuk dev (sekali per mesin; tanpa mongosh):

```bash
mongod --replSet rs0 --port 27018 --dbpath <scratchpad>/mongo-rs --bind_ip 127.0.0.1 \
  --setParameter enableTestCommands=1 --fork --logpath <scratchpad>/mongod-rs.log
python3 scripts/dev/mongo_rs_init.py --host 127.0.0.1:27018
export RS_URL="mongodb://127.0.0.1:27018/?replicaSet=rs0"
export SA_URL="mongodb://127.0.0.1:27017"   # mongod standalone
```

Ketiga suite. Satu proses pytest per direktori suite (R16):

```bash
cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider
```

- `tests_estate` berhenti dengan kode 3 bila server bukan replica set. `tests_estate_standalone` berhenti dengan kode 3 bila server replica set.
- Jangan sebut dua direktori `tests_*` dalam satu perintah. Pytest lalu memakai `backend/pytest.ini` (xdist) dan seed suite legacy bertabrakan.

Pre-commit (`.pre-commit-config.yaml`): `pre-commit install`, lalu hook berjalan saat commit.
- Hook: `ruff`, `gates-fast` (G1–G8, G11, G19 pada berkas yang berubah), `gitleaks-staged`, `file-size`, `eslint-live`.
- `eslint-live` gagal dengan pesan "not found" bila `frontend/node_modules` belum ada. Jalankan dulu `cd frontend && yarn install --ignore-engines`.
- `gitleaks-staged` hanya memberi peringatan bila gitleaks belum terpasang. CI tetap memblokir.

CI (`.github/workflows/ci.yml`) punya 6 job: `static`, `backend-tests`, `legacy-standalone`, `frontend`, `security`, `contract`. Rinciannya di `docs/engineering/testing.md`.

## 5. Ratchet

- `quality/ratchet-baseline.json` menyimpan jumlah pelanggaran legacy per gerbang per berkas.
- Gerbang gagal bila angka naik, atau ada berkas baru yang melanggar. Baseline tidak boleh naik.
- Gerbang juga gagal bila angka **turun** tanpa baseline diperbarui. Perbarui di PR yang sama.

Menurunkan baseline:
1. Perbaiki pelanggaran di berkas legacy.
2. Jalankan `python3 scripts/gates/run.py --write-baseline`. Baseline ditulis ulang dan `quality/ratchet-log.md` mendapat baris "turun".
3. Commit `quality/ratchet-baseline.json` dan `quality/ratchet-log.md` bersama perbaikannya.

`--write-baseline` tidak boleh dipakai bersama `--files`.

Menaikkan baseline hanya lewat PR yang diulas penjaga data. Tanpa env `RATCHET_ALLOW_INCREASE=<alasan>`, `--write-baseline` menolak kenaikan. Alasannya tercatat di `quality/ratchet-log.md`.

## 6. Butuh persetujuan penjaga data

Penjaga data diatur di `.github/CODEOWNERS`. Sampai penjaga data ditunjuk, isinya akun pemilik repo (DD-34). Path yang dijaga: `quality/`, `docs/adr/`, `backend/platform_data/`, `backend/estate/**/models.py`, `backend/estate/adapters/`, `backend/estate/public_api.py`, `.github/`, `scripts/gates/`, `.gitleaks.toml`, `.gitleaksignore`, `deploy/`, `backend/estate_refs.py`, `backend/tenant_data.py`, `backend/estate/api/deps.py`.

Perubahan berikut wajib disetujui penjaga data (KP-18):
- **Koleksi baru** atau perubahan skema (`CollectionSpec`, `quality/schema-snapshot.json`).
- **Skema uang**: spec `money=True`, `platform_data/money.py`, model di `estate/billing|payments|ledger`.
- **Daftar adapter/legacy**: `estate/adapters/ALLOWLIST`, adapter baru, importir `estate.public_api` baru (R25), perubahan legacy di luar daftar tertutup §5.4. Dua yang terakhir juga butuh ADR baru.
- Kenaikan ratchet (`RATCHET_ALLOW_INCREASE`), perubahan OpenAPI yang memutus kompatibilitas (`OPENAPI_ALLOW_BREAKING`), dan pengecualian di `quality/audit-exceptions.json` (maksimal 90 hari).

Temuan F1 yang ditunda, termasuk alasan versi FastAPI ditahan, ada di `docs/engineering/f1-follow-ups.md`.

## 7. Larangan bagi agen

- Jangan mengubah baseline, snapshot, `quality/audit-exceptions.json`, atau `.gitleaksignore` demi meloloskan pelanggaran. Perbaiki kodenya.
- Jangan mematikan atau melewati gerbang. Contoh: menghapus gerbang dari `GATES` di `run.py`, `git commit --no-verify`, `# noqa` untuk aturan gerbang, `pytest.skip` di uji gerbang, mempersempit `ruff.toml`, menghapus job CI.
- Jangan menulis koleksi legacy dari estate. Estate hanya membaca legacy lewat adapter dan `ALLOWLIST`. Tulis ke legacy butuh ADR.
- Jangan menulis nilai rahasia, sandi bawaan, OTP master, atau kredensial demo ke berkas, commit, atau log. Sebut nama env-nya saja.
- Jangan menjalankan skrip deploy ke docker atau host. Uji deploy hanya tekstual, `bash -n`, dan `docker compose ... config`.
- Jangan menggabungkan dua direktori `tests_*` dalam satu perintah pytest.
- Jangan commit `.env`, `yarn.lock`, `node_modules`, atau `frontend/build`.
