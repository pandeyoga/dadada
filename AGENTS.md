# AGENTS.md: aturan kerja repo ini

Berkas ini sumber utama aturan untuk pengembang dan agen. `CLAUDE.md` hanya mengimpornya.

- Desain: `docs/superpowers/specs/2026-12-12-aplikasi-penghuni-fondasi-data-design.md` (disebut "spec").
- Keputusan: `docs/adr/` (ADR 0001–0021). Panduan: `docs/engineering/`. Runbook: `docs/engineering/runbooks/`.
- Bila berkas ini berbeda dengan kode, kode yang berlaku. Perbaiki berkas ini di PR yang sama.

## 1. Peta repo

| Path | Isi | Status |
|---|---|---|
| `backend/` (`server.py`, `routers/`, `db.py`, modul lain) | Aplikasi legacy (FastAPI + Motor) | Legacy. Berubah hanya lewat daftar tertutup spec §5.4. Pelanggaran lama dibekukan ratchet |
| `backend/platform_data/` | Primitif bersama: `collections` (satu-satunya pintu Mongo), `tx`, `repo`, `schema`, `registry`, `specs` (9 koleksi `pd_*`), `transitions`, `indexes`, `readiness`, `flags`, `idempotency`, `outbox`, `numbering`, `money`, `bizdate`, `invariants`, `migrations`, `rate`, `failpoints`, `errors`, `crypto` (enkripsi field Fernet, masking), `t0_check` | Kode baru |
| `backend/platform_data/testing/` | Harness uji bebas legacy: `failpoint`, `route_walker`, `contracts` (G9/G10), `specs` (`temp_spec`), `openapi_diff` (G17) | Kode baru |
| `backend/estate/` | `public_api.py` (satu-satunya modul estate untuk legacy), `spec_modules.py`, `handler_modules.py` (modul handler outbox), `jobs.py` | Kode baru, mati secara bawaan |
| `backend/estate/identity/` | Koleksi A (`models.py`: kawasan, cakupan, operator, ketentuan, buku, staf) dan B (`household_models.py`: orang, kepemilikan, rumah tangga, anggota, hunian, perangkat, persetujuan, batch undangan, tautan tertunda). Penulis: `service`, `setup_service`, `household_service` (BAST, batch, suspend), `member_service` (undangan, penerimaan, anggota, kontak darurat, penyapu), `occupancy_service` (masa hunian, aktivasi rumah tangga), `auth_service` (login, perangkat, refresh, *step-up*, kode staf). Baca: `queries`. Murni: `roles` (batas izin peran), `tokens` (JWT `resident_app`, refresh opak) | Kode baru |
| `backend/estate/communication/`, `backend/estate/compliance/` | `resident_notifications` (notifikasi in-app, handler `member.invited` dan `step_up.staff_code_used`); `access_audit_logs` (`record_access`) | Kode baru |
| `backend/estate/api/` | Router di `ROUTERS` (`__init__.py`): `ready_v1`, `manager_v1`, `manager_setup_v1`, `manager_households_v1`, `resident_auth_v1`, `resident_v1`. Dependensi: `deps` (staf: `require_org_owner`, `require_estate_role`, `require_household_staff`, `gate`, `require_idempotency`, CSRF), `deps_resident` (warga: `require_resident`, `require_member`, `require_step_up`, `require_resident_idempotency`), `errors` (problem+json) | Kode baru |
| `backend/estate/adapters/` | Jalan ke legacy: `staff_auth`, `units`, `handover` (BAST), `customers` (pembeli), `identity` (login portal, OTP, kode staf; R6), `ALLOWLIST` (G19) | Kode baru, dijaga |
| `backend/estate_refs.py` | Helper legacy: tolak 409 bila data legacy dirujuk estate | Legacy, daftar tertutup #8 |
| `backend/handover_engine.py`, `backend/portal_otp.py` | Hook BAST ke `estate.public_api.record_handover_event` (perubahan #2) dan OTP/kode staf ber-`purpose` (perubahan #4). ADR 0015 | Legacy, daftar tertutup #2, #4 |
| `backend/csrf_guard.py` | Middleware CSRF untuk rute tulis legacy, dipasang di `server.py`. ADR 0016 | Legacy, ADR 0016 |
| `backend/data_mgmt_swap.py` | Penggantian data untuk restore mode `replace`: utuh atau batal. ADR 0017 | Legacy, ADR 0017 |
| `backend/lead_recapture.py` | Kiriman ulang dari nomor yang sudah punya lead: dicatat pada lead itu dan pemiliknya diberi tahu; retry penyedia diabaikan. Lead yang sudah dihapus dibuatkan lead baru. Dipanggil `engine.process_lead_capture`. ADR 0018, 0019 | Legacy, ADR 0018, 0019 |
| `backend/wa_contacts.py`, `frontend/src/components/wa/WaContactsTable.js` | Antrean kontak WhatsApp → lead. Kontak yang lead-nya sudah dihapus bisa dijadikan lead lagi, dan kembali ke antrean bila menulis lagi. "Jadikan lead semua" hanya menangkap status `new`. ADR 0020, 0021 | Legacy, ADR 0020, 0021 |
| `backend/tests_estate/`, `backend/tests_estate_standalone/` | Suite estate (replica set) dan suite standalone | Kode baru |
| `backend/tests_security/`, `backend/tests_ai/` | Suite legacy | Legacy |
| `frontend/src/prototype/` | Prototipe aplikasi penghuni. Mode demo/live dari `GET /api/resident/v1/app-config` (`services/mode.js`). Klien live `services/live/`, layar live `surfaces/live/` (warga) dan `surfaces/live/manager/` (setup kawasan, rumah tangga). Selain itu masih demo. Lihat `docs/engineering/demo-vs-live.md` | Demo dan live, karantina G15 |
| `scripts/gates/` | Gerbang statis (`run.py`, `run.sh`, `gNN_*.py`), G12 (`g12_secret_scan.sh`), G13 (`g13_dependency_audit.py`), tes gerbang (`tests/`) | Alat |
| `scripts/dev/` | `mongo_rs_init.py` (inisiasi replica set), `install_backend_deps.sh` | Alat |
| `quality/` | `ratchet-baseline.json`, `ratchet-log.md`, `schema-snapshot.json` (G16), `openapi-estate.json` dan `openapi-breaking-log.md` (G17), `audit-exceptions.json` (G13) | Dijaga penjaga data |
| `deploy/` | Skrip deploy multi-instance (`lib.sh`, `add_instance.sh`, `update.sh`, `backup.sh`), override replica set `compose.instance.rs.yml`. `add_instance.sh` membangkitkan rahasia instance baru, termasuk `APP_TOKEN_SECRET` dan `ESTATE_FIELD_KEY`; compose meneruskannya tanpa nilai bawaan | Ops |
| `.github/workflows/ci.yml`, `.pre-commit-config.yaml`, `.github/CODEOWNERS`, `ruff.toml`, `.gitleaks.toml`, `.gitleaksignore`, `frontend/eslint.config.js` | CI dan higiene | Alat |

Isi estate sampai F2:
- Koleksi platform: 9 koleksi `pd_*`.
- Koleksi A (`identity/models.py`): `estates`, `estate_scopes`, `estate_scope_locks`, `estate_operators`, `operator_terms`, `ledger_books`, `estate_staff_assignments`.
- Koleksi B (`identity/household_models.py`): `persons`, `unit_ownerships`, `households`, `household_members`, `occupancy_periods`, `app_devices`, `consent_records`, `invite_batches`, `estate_pending_links`.
- Koleksi lain: `resident_notifications` (`communication`), `access_audit_logs` (`compliance`).
- Topik outbox: `handover.issued`, `handover.cancelled`, `scope.created`, `member.invited`, `step_up.staff_code_used`.
- Job: `estate_outbox_dispatch`, `estate_outbox_alerts`, `estate_invariants_nightly`, `estate_handover_reconcile` (15 menit, BAST yang terlewat dan BAST lama), `estate_member_validity_sweep` (15 menit, undangan dan anggota yang lewat masa berlaku).
- Env rahasia F2, tanpa nilai bawaan (R4): `APP_TOKEN_SECRET` (kunci token warga, ≥ 32 karakter) dan `ESTATE_FIELD_KEY` (kunci Fernet `platform_data.crypto`). Bila kosong atau tidak sah, legacy tetap jalan, rute yang memakainya menjawab 503 `config_missing`, dan `/api/estate/ready` memberi peringatan `config_missing`. Cara membangkitkan dan merotasi: `docs/engineering/runbooks/estate-f2-pilot.md`.

Rute estate (sumber: `quality/openapi-estate.json`). Semua `x-money: false`. Path tanpa awalan `/api`.

| Router | Rute | `x-authz` | `x-scope` |
|---|---|---|---|
| `ready_v1` | `GET /estate/ready` | `public` | `none` |
| `manager_v1` | `POST /manager/v1/instance/estate-enable`, `POST /manager/v1/instance/estate-disable` | `org_owner` | `none` |
| `manager_v1` | `GET /manager/v1/estates/{eid}` | `org_owner` | `estate` |
| `manager_setup_v1` | `GET`, `POST /manager/v1/estates`; `GET`, `POST /manager/v1/operators` | `org_owner` | `none` |
| `manager_setup_v1` | `POST /manager/v1/operators/{oid}/bank-accounts` | `org_owner` | `org` |
| `manager_setup_v1` | `PATCH /manager/v1/estates/{eid}`; di bawah `/manager/v1/estates/{eid}`: `POST /activate`, `GET /setup-status`, `GET`, `POST /scopes`, `POST /scopes/{sid}/end`, `GET`, `POST /books`, `POST /terms`, `GET`, `PUT /staff` | `org_owner` | `estate` |
| `manager_households_v1` | Di bawah `/manager/v1/estates/{eid}`: `GET /pending-links`, `GET`, `POST /invite-batches`, `POST /invite-batches/{batch_id}/send`, `GET /households` | `estate_admin` | `estate` |
| `manager_households_v1` | `GET /manager/v1/households/{hid}`; di bawahnya: `POST /suspend`, `POST /reinstate`, `POST /members/{mid}/login-code` | `estate_admin` | `estate` |
| `resident_auth_v1` | `GET /resident/v1/app-config`, `POST /resident/v1/auth/otp/request`, `POST /resident/v1/auth/otp/verify` | `public` | `none` |
| `resident_auth_v1` | `POST /resident/v1/auth/refresh`, `POST /resident/v1/auth/logout` | `device_cookie` | `none` |
| `resident_auth_v1` | `POST /resident/v1/auth/step-up/request`, `POST /resident/v1/auth/step-up/verify`, `GET /resident/v1/me/devices`, `DELETE /resident/v1/me/devices/{did}` | `resident` | `account` |
| `resident_v1` | `GET /resident/v1/me`, `GET /resident/v1/me/invitations`, `POST /resident/v1/invitations/{iid}/accept`, `GET /resident/v1/me/notifications`, `POST /resident/v1/me/notifications/read-all`, `POST /resident/v1/me/notifications/{nid}/read` | `resident` | `account` |
| `resident_v1` | Di bawah `/resident/v1/households/{hid}`: `GET`, `POST /members`, `PATCH`, `DELETE /members/{mid}`, `GET`, `PUT /emergency-contacts` | `household_member` | `household` |

Label `x-authz` (R14):
- `public`: tanpa sesi.
- `org_owner`: staf owner org (`require_org_owner`).
- `estate_admin`: owner org, atau staf dengan penugasan `pengelola_admin` aktif di kawasan itu (`require_estate_role`, `require_household_staff`; R10).
- `resident`: token akses `resident_app` di header `Authorization: Bearer` (`require_resident`).
- `household_member`: anggota `active` rumah tangga `{hid}` dalam masa berlakunya (`require_member`).
- `device_cookie`: cookie refresh `rdg_refresh`.

Label `x-scope`: `none`, `org` (id milik org di path), `account` (milik login warga), `estate` (path `{eid}` atau `/manager/v1/households/{hid}`), `household` (path `/resident/v1/households/{hid}`).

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
| 10 | Estate menyentuh legacy hanya lewat `estate/adapters/` dan `adapters/ALLOWLIST`. Legacy hanya mengimpor `estate.public_api`, dan hanya dari `server.py`, `tenant_data.py`, `estate_refs.py`, `handover_engine.py` (R25, ADR 0015). Perubahan legacy hanya yang ada di daftar tertutup spec §5.4 | 0008, 0015 | G2, G3, G19 |
| 11 | Estate tidak boleh membuat legacy gagal: startup, healthcheck `/api/health`, rollout `deploy/update.sh`, dan BAST tetap jalan. Fungsi `public_api` tidak pernah melempar, kecuali kontrak gagal-tertutup rujukan. Hook BAST tanpa transaksi dan dibatasi 2 detik | 0013, 0015 | CI `legacy-standalone`, `test_estate_boot.py::test_public_api_never_raises`, `test_server_hooks_are_guarded`, `test_handover_hook.py` |
| 12 | Alat data legacy (backup, restore, impor/ekspor, purge, force-delete) tidak menyentuh koleksi estate. Hapus atau purge data yang dirujuk estate ditolak 409 | 0012 | G20 (`tests_estate/test_g20_legacy_tools.py`) |
| 13 | Peringatan outbox dan DQ tidak memblokir rute. Estate tidak siap hanya bila replica set tidak ada atau validator/indeks wajib hilang/menyimpang | 0009, 0013 | `test_pd_readiness.py::test_warnings_do_not_block`, `test_pd_outbox.py::test_dead_event_does_not_block_routes` |
| 14 | Milik org lain atau rumah tangga lain → 404, bukan 403. Setiap rute estate mendeklarasikan `x-authz`, `x-money` (bool), dan `x-scope` (R14). Setiap label `x-authz` punya probe G10 di `backend/tests_estate/g10_probes.py` | 0001 | G10, G9 |
| 15 | Data demo tidak masuk jalur live. `services/live` tidak mengimpor demo, store, atau fixture. Jumlah `useProto(` tidak naik | 0011 | G15 |
| 16 | Model baru memakai `ConfigDict(extra="forbid", strict=True)`. Koleksi platform berawalan `pd_`. Indeks diawali `("org_id", 1)`, kecuali TTL satu field dan indeks `global_scope=True` di daftar izin `schema.GLOBAL_SCOPE_INDEXES`. Koleksi berstatus wajib `initial_states` | 0007 | G5, `schema.register` menolak |
| 17 | Skema dan OpenAPI estate sama dengan snapshot. Perubahan yang memutus kompatibilitas wajib versi path baru | 0007 | G16, G17 |
| 18 | Galat estate memakai `application/problem+json` (`estate/api/errors.py`). Validasi pydantic tetap 400 lewat handler global `server.py` (R22) | 0008 | `test_estate_boot.py::test_problem_response_shape` |
| 19 | Rute tulis estate menolak `Origin`/`Referer` asing (CSRF), lewat `require_same_origin` yang dipasang `public_api.register` di semua router estate. Origin lain dipercaya hanya lewat `CORS_ORIGINS`/`ESTATE_TRUSTED_ORIGINS`. Rute tulis legacy dijaga `backend/csrf_guard.py` dengan aturan yang sama (`CORS_ORIGINS` saja; `/api/webhooks/*` dikecualikan; `localhost` lolos di dev). Dev lewat alamat LAN: daftarkan di `CORS_ORIGINS` | 0014, 0016 | `test_estate_csrf.py`, `tests_security/test_csrf_legacy.py` |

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
   - Wajib `openapi_extra={"x-authz": ..., "x-money": bool, "x-scope": ...}` (R14, nilai di bagian 1). Path dengan `{eid}` atau `/manager/v1/households/{hid}` wajib `"x-scope": "estate"`; `/resident/v1/households/{hid}` wajib `"household"`.
   - Label `x-authz` baru wajib punya probe di `PROBES` (`backend/tests_estate/g10_probes.py`). Param path baru masuk `fill_values`.
   - Rute staf: `gate(write=...)`, `require_org_owner`, `require_estate_role`, `require_household_staff`, dan `require_idempotency(route)` dari `estate/api/deps.py`.
   - Rute warga: `resident_gate`, `public_gate`, `require_member(permission, write=..., step_up=...)`, dan `require_resident_idempotency(route)` dari `estate/api/deps_resident.py`.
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

Penjaga data diatur di `.github/CODEOWNERS`. Sampai penjaga data ditunjuk, isinya akun pemilik repo (DD-34). Path yang dijaga: `quality/`, `docs/adr/`, `backend/platform_data/`, `backend/estate/**/models.py`, `backend/estate/**/*models.py`, `backend/estate/adapters/` (termasuk `adapters/identity.py`), `backend/estate/public_api.py`, `.github/`, `scripts/gates/`, `.gitleaks.toml`, `.gitleaksignore`, `deploy/`, `backend/estate_refs.py`, `backend/tenant_data.py`, `backend/handover_engine.py`, `backend/estate/api/deps.py`, `backend/estate/api/deps_resident.py`.

Perubahan berikut wajib disetujui penjaga data (KP-18):
- **Koleksi baru** atau perubahan skema (`CollectionSpec`, `quality/schema-snapshot.json`).
- **Skema uang**: spec `money=True`, `platform_data/money.py`, model di `estate/billing|payments|ledger`.
- **Daftar adapter/legacy**: `estate/adapters/ALLOWLIST`, adapter baru, importir `estate.public_api` baru (R25), perubahan legacy di luar daftar tertutup §5.4. Dua yang terakhir juga butuh ADR baru.
- Kenaikan ratchet (`RATCHET_ALLOW_INCREASE`), perubahan OpenAPI yang memutus kompatibilitas (`OPENAPI_ALLOW_BREAKING`), dan pengecualian di `quality/audit-exceptions.json` (maksimal 90 hari).

Temuan F1 yang ditunda, termasuk alasan versi FastAPI ditahan, ada di `docs/engineering/f1-follow-ups.md`. Temuan F2 ada di `docs/engineering/f2-follow-ups.md`.

## 7. Larangan bagi agen

- Jangan mengubah baseline, snapshot, `quality/audit-exceptions.json`, atau `.gitleaksignore` demi meloloskan pelanggaran. Perbaiki kodenya.
- Jangan mematikan atau melewati gerbang. Contoh: menghapus gerbang dari `GATES` di `run.py`, `git commit --no-verify`, `# noqa` untuk aturan gerbang, `pytest.skip` di uji gerbang, mempersempit `ruff.toml`, menghapus job CI.
- Jangan menulis koleksi legacy dari estate. Estate hanya membaca legacy lewat adapter dan `ALLOWLIST`. Tulis ke legacy butuh ADR.
- Jangan menulis nilai rahasia, sandi bawaan, OTP master, atau kredensial demo ke berkas, commit, atau log. Sebut nama env-nya saja.
- Jangan menjalankan skrip deploy ke docker atau host. Uji deploy hanya tekstual, `bash -n`, dan `docker compose ... config`.
- Jangan menggabungkan dua direktori `tests_*` dalam satu perintah pytest.
- Jangan commit `.env`, `yarn.lock`, `node_modules`, atau `frontend/build`.
