# Aplikasi Penghuni F1 (Fondasi Data): Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Membangun fase F1 dari desain aplikasi penghuni:
- lapisan data `backend/platform_data/`;
- kerangka `backend/estate/` yang mati secara bawaan;
- perubahan legacy #1 dan #8;
- T0 (replica set) untuk dev/CI dan instance baru;
- gerbang G1–G20 dengan ratchet, CI, pre-commit, dan dokumen aturan.

Semua itu tanpa mengubah perilaku legacy di instance yang belum memakai replica set.

**Architecture:**
- `platform_data` berisi primitif bersama: transaksi, repo tenant, skema→validator, indeks, transisi CAS, idempotensi, outbox, penomoran, uang, tanggal bisnis, kesiapan, flag, dan invarian. Satu-satunya pintu ke Mongo adalah `platform_data/collections.py`.
- `estate` berisi `public_api` (satu-satunya modul estate yang boleh diimpor legacy), rute `/api/estate/ready` dan `/api/manager/v1`, adapter `staff_auth`/`units`, dan contoh koleksi `estates`.
- Legacy hanya berubah di daftar tertutup §5.4: `server.py` (#1) dan alat data (#8, lewat helper `backend/estate_refs.py`).
- Gerbang statis berupa pemeriksa AST di `scripts/gates/`, dengan ratchet di `quality/ratchet-baseline.json`. Gerbang runtime (G9, G10, G16, G17, G20) berupa pytest di `backend/tests_estate/`.

**Tech Stack:**
- Python 3.11 (lokal 3.13), FastAPI 0.110.1, pydantic 2.13.5, motor 3.3.1 / pymongo 4.6.3, APScheduler 3.11.3.
- MongoDB 7 replica set (lokal 8.0.38).
- Uji dan alat: pytest + pytest-asyncio + hypothesis, ruff, gitleaks, pip-audit, yarn audit, ESLint 9 flat config.
- GitHub Actions dan pre-commit.

**Spec:** `docs/superpowers/specs/2026-12-12-aplikasi-penghuni-fondasi-data-design.md`.
- Bagian yang dipakai: baris F1 di §13, bukti §12.3, kontrak primitif §5.3, daftar tertutup §5.4, T0 §9, gerbang §10.
- Baseline kode: `e9e9999` (main, P0 sudah digabung). Semua rujukan `berkas:baris` mengacu ke commit itu.

## Ruling (ambiguitas spec yang diputuskan rencana ini)

**R1. Permukaan `public_api` di F1.**
- Fungsinya: `register(app)`, `startup()`, `register_jobs(scheduler)`, `ready()`, `owned_collections()`, `is_referenced(kind, id)`, dan `referenced_ids(kind, org_id)`.
- `startup` dan `register_jobs` ditambahkan karena perubahan #1 mensyaratkan pemasangan skema dan pendaftaran job.
- `record_handover_event` milik F2 (perubahan #2).

**R2. Tulis lewat repo selalu di dalam transaksi.**
- Semua tulis `TenantRepo` wajib membawa `session` yang sedang bertransaksi (DD-02, lebih ketat dari "money tanpa session" di §5.3).
- Flag `money` dipakai G11 dan pemeriksa invarian.
- Modul platform menulis koleksinya sendiri sesuai kontraknya: klaim outbox, `idempotency.begin/abandon`, `rate.hit`, `flags.disable`, `migrations.record_run`.

**R3. Flag estate per org.**
- `pd_instance_flags.id = org_id`. Produksi memang satu org per instance, tetapi dev punya beberapa org.
- `enable` berjalan dalam transaksi dan wajib `Idempotency-Key`.
- `disable` ditulis tanpa transaksi dan tanpa kunci, karena idempoten secara alami dan harus tetap bisa dipakai saat rollback T0 (tanpa replica set).

**R4. "owner/admin" org.** Artinya `rbac.has_role(user, "owner")` dengan peran ∉ `PLATFORM_ROLES`. `rbac` tidak punya peran `admin`, jadi `has_org_role(u, "admin")` diperlakukan sama dengan owner.

**R5. Pemasangan skema.**
- Indeks dan validator dipasang saat startup apa pun topologinya. Galat dicatat dan tidak menghentikan startup.
- Mengubah opsi indeks wajib memakai nama indeks baru. Benturan nama menjadi masalah kesiapan, bukan *drop* otomatis.

**R6. `/api/estate/ready` publik.**
- Jawabannya hanya kode masalah dan angka peringatan, tanpa nama koleksi. Rinciannya ada di log.
- Peringatan F1: `outbox_lag_seconds`, `outbox_dead`, dan `dq_open`. Peringatan WA masuk F5.

**R7. Urutan gerbang rute estate.**
- Rute baca hanya diperiksa `estate_disabled`.
- Rute tulis diperiksa berurutan: `replica_set_required`, lalu `estate_not_ready`, lalu `estate_disabled`.
- Rute *enable* melewati pemeriksaan flag.

**R8. Letak harness uji.**
- `world()` ada di `backend/tests_estate/estate_world.py`. Ia butuh `security` legacy untuk membuat staf, padahal `platform_data` dilarang mengimpor legacy (G2).
- `platform_data/testing/` berisi failpoint, *route walker*, pemeriksa kontrak G9/G10, `temp_spec`, dan pembanding OpenAPI.

**R9. Kartu desain.**
- Satu `design_card.md` per paket konteks.
- Tiap koleksi punya bagian ``## Koleksi `<nama>` `` dengan tujuh subjudul `###` tetap: `Pemilik`, `Penulis status`, `Invarian`, `Indeks`, `Retensi`, `PII`, `Uji wajib`.

**R10. Registry.**
- Modul spec platform didaftar eksplisit di `SPEC_MODULES` (`platform_data/registry.py`), yang hanya memuat modul `platform_data.*`.
- Modul spec estate didaftar di `backend/estate/spec_modules.py` (`SPEC_MODULES`, hanya literal). `estate.public_api` mengimpor modul-modul itu saat ia dimuat, sehingga `platform_data` tidak pernah bergantung pada `estate` (§5.2).
- `registry.load_all()` mengembalikan semua spec yang terdaftar (platform dan estate yang sudah dimuat).
- G5 menolak pemanggilan `CollectionSpec(` di modul yang tidak ada di gabungan kedua daftar. Gerbang membaca spec lewat satu seam, `scripts/gates/common.load_specs(root)`.

**R11. Rujukan ke data legacy.**
- `CollectionSpec.legacy_refs = {kind: field}`, dengan `kind` ∈ {`unit`, `customer`, `project`, `handover`}. Koleksi `estates` merujuk `project` lewat `project_id`.
- Legacy memakai helper `backend/estate_refs.py`, yang hanya mengimpor `estate.public_api`.
- Bila `referenced_ids` galat, nilainya `None` dan penghapusan ditolak (gagal-tertutup).
- Purge dengan aktor `system:start_empty` melewati cek ini:
  - DB yang baru di-seed tidak mungkin berisi data estate;
  - `server.py:174-176` tidak dibungkus `try` dan tidak masuk daftar tertutup.

**R12. Pengecualian di `tenant_data`.**
- Yang dikecualikan: awalan `estate_`/`pd_` dan `owned_collections()`.
- Bila panggilan itu gagal, dipakai `_ESTATE_FALLBACK` statis. G20 menjaga isinya ⊇ semua nama tanpa awalan di registry.

**R13. Job F1.**
- `estate_outbox_dispatch`: tiap 2 detik dan bisa dibangunkan.
- `estate_outbox_alerts`: tiap 60 detik.
- `estate_invariants_nightly`: cron 19:30 UTC (02:30 WIB). Penjadwalan per zona kawasan menyusul di F3.
- Job §5.8 lainnya milik F2 ke atas.

**R14. T0 untuk instance baru.**
- Opt-in per instance: env instance `MONGO_TOPOLOGY=replset` ditambah override `deploy/compose.instance.rs.yml`, yang dipasang oleh `lib.sh dc()`.
- Instance lama tidak berubah sampai runbook dijalankan.
- `backup.sh` memakai `--oplog` (dump penuh) untuk instance replset.
- Retensi bertingkat dan uji restore mingguan masuk F6. Stack lama `deploy/docker-compose.yml` tidak diubah.

**R15. Mongo replica set untuk dev dan CI.**
- Dev: mongod kedua `--replSet rs0 --port 27018 --setParameter enableTestCommands=1`, diinisiasi dengan `scripts/dev/mongo_rs_init.py` (pymongo, tanpa mongosh).
- CI: `docker run mongo:7 … --replSet rs0` dijalankan di sebuah langkah, karena service container GitHub tidak menerima argumen perintah.

**R16. Suite uji.**
- `backend/tests_estate/` wajib replica set dan gagal cepat bila bukan.
- `backend/tests_estate_standalone/` wajib mongod TANPA replica set.
- Masing-masing punya `pytest.ini` seperti `tests_ai`. Tes gerbang statis ada di `scripts/gates/tests/`.
- Satu proses pytest per direktori suite, di lokal, CI, dan Task 20. Perintah yang menyebut dua direktori `tests_*` sekaligus membuat pytest memakai `backend/pytest.ini` (xdist `-n 2 --dist loadscope`, asyncio strict) alih-alih `pytest.ini` per suite, dan seed `tests_security`/`tests_ai` bertabrakan di `users.email`.
- Helper uji bersama `tests_estate` ada di `backend/tests_estate/helpers.py` (fungsi biasa, diimpor `from helpers import ...`), bukan fixture.

**R17. G12 (pindai rahasia).**
- Memakai `gitleaks detect --no-git --redact` atas pohon kerja.
- `.gitleaksignore` berisi sidik `path:rule:line` tanpa nilai rahasia.
- Histori git tidak dipindai; itu sudah ditangani rotasi rahasia P0 (R8).
- Pre-commit memakai `scripts/gates/gitleaks_staged.sh`, yang melewati dengan peringatan bila gitleaks tidak terpasang. CI tetap memblokir.

**R18. G13 untuk frontend.**
- Frontend memakai yarn 1 tanpa lockfile ter-commit. CI menjalankan `yarn install`, lalu `yarn audit --groups dependencies --level high --json`.
- Pengecualian bertanggal disimpan di `quality/audit-exceptions.json`, dengan masa berlaku maksimal 90 hari.

**R19. G17 (snapshot OpenAPI).**
- Snapshot `quality/openapi-estate.json` diambil dari `app.openapi()`, karena docs mati di produksi.
- Setiap perbedaan membuat uji gagal, kecuali dijalankan dengan `UPDATE_SNAPSHOTS=1`.
- Perubahan yang memutus kompatibilitas pada path `/vN` yang sudah ada tetap gagal, kecuali `OPENAPI_ALLOW_BREAKING=<alasan>`.
- Cek tipe klien live terhadap OpenAPI menyusul di F2, karena klien live belum ada.

**R20. G8 dimulai konservatif (§14).**
- Kode baru: handler estate dilarang menerima body bertipe `dict`/`Any` atau `Request.json()`, dan dilarang meneruskan `.model_dump()` body langsung ke `insert`/`patch`.
- Legacy dihitung lewat ratchet: `$set` atau `insert_*` yang nilainya parameter handler, `.dict()`/`.model_dump()`-nya, atau spread `**param`.

**R21.** `transition()` mengambil aktor dari `repo.ctx`, bukan dari parameter terpisah.

**R22.** Validasi pydantic di rute estate tetap menjawab 400 lewat handler global `server.py:438-451` (konvensi §5.5). Galat estate lainnya memakai problem+json.

**R23. Ruff dan alat dev.**
- Ruff hanya dijalankan untuk kode baru: `backend/platform_data`, `backend/estate`, `backend/tests_estate*`, `scripts/gates`, dan `scripts/dev`.
  - `ruff.toml` membatasi lewat `include`; hook pre-commit `ruff` juga wajib punya filter `files:` untuk direktori yang sama, karena path eksplisit dari pre-commit melewati `include`.
  - `ruff.toml` memuat `extend-immutable-calls` untuk `fastapi.Depends/Query/Header/Body/Path` (B008) dan `per-file-ignores` S603/S607 untuk `scripts/gates`, `scripts/dev`, dan `backend/tests_estate*` (Task 3).
- Alat dev dicatat di `backend/requirements-dev.txt`.

**R24. `validate_compliance.py`.**
- Selama ini gerbang ini lulus tanpa memeriksa apa pun, karena `ROOT = "/app"` dikodekan keras di `scripts/validate_compliance.py:15`.
- Task 1 mengganti akarnya dengan env `COMPLIANCE_ROOT`, atau akar repo yang dihitung dari `__file__`.

**R25.** G3 juga menegakkan daftar tertutup. Hanya `backend/server.py`, `backend/tenant_data.py`, dan `backend/estate_refs.py` yang boleh mengimpor `estate.public_api`. Importir baru butuh ADR.

## Global Constraints

**Ukuran berkas:** `.py` ≤ 800 baris; JS ≤ 500; berkas di `utils/` dan `services/` ≤ 300 (`validate_compliance.py`).

**Mongo dan rahasia:**
- Tidak ada literal `mongodb://` di `.py` backend. Conftest mewajibkan env `MONGO_URL` dan berhenti dengan pesan jelas bila tidak ada.
- Tidak ada rahasia atau nilai bawaan untuk env rahasia (G6).
- Tidak memakai modul `random` (G7).
- Kode baru tidak memakai `datetime.utcnow`, `date.today`, atau `datetime.now()` tanpa zona waktu (G11). Gunakan `bizdate.now_utc()`.

**Waktu dan uang:**
- `*_at` = datetime aware UTC, disimpan sebagai BSON Date.
- `*_date` = string `YYYY-MM-DD` di zona kawasan.
- `period` = `YYYY-MM`.
- Uang = int rupiah; persen dalam basis poin; pembulatan `ROUND_HALF_UP`.

**Batas impor:**
- `platform_data` hanya boleh mengimpor stdlib, `pydantic`/`pydantic_core`, `pymongo`/`bson`/`motor`, `fastapi`/`starlette`, `apscheduler`, dan `platform_data.*`.
- `db` hanya diimpor di `platform_data/collections.py`, dan secara malas (di dalam fungsi), sehingga registry dan gerbang bisa diimpor tanpa env Mongo.
- `estate` di luar `adapters/` hanya boleh mengimpor stdlib, `fastapi`/`starlette`/`pydantic`/`pydantic_core`/`apscheduler`, `platform_data.*`, dan `estate.*`.
- Adapter hanya boleh menyentuh modul dan koleksi yang tercantum di `estate/adapters/ALLOWLIST`.
- `estate/*/models.py` hanya mengimpor `pydantic`, `typing`, dan `platform_data.schema`/`platform_data.money`.

**Kontrak `public_api`:** fungsinya tidak pernah melempar galat ke legacy. Satu-satunya pengecualian adalah kontrak gagal-tertutup rujukan (`is_referenced` → `True`, `referenced_ids` → `None`).

**Format galat estate:**
- Media type `application/problem+json`, dengan body `{"type": "urn:estora:problem:<code>", "title": <pesan>, "status": <int>, "code": <code>, "detail": <pesan>}`.
- Kode dan pesan memakai tabel di Task 3.

**Model dan koleksi baru:**
- Model pydantic baru memakai `ConfigDict(extra="forbid", strict=True)`.
- Koleksi platform berawalan `pd_`.
- Indeks diawali `("org_id", 1)`. Pengecualian: indeks TTL satu field, dan indeks `global_scope=True` (hanya `dedup_key` dan indeks klaim dispatcher).

**Uji:**
- Uji estate memakai replica set; uji standalone memakai mongod tanpa replica set.
- Nama DB uji acak dan dihapus di akhir sesi.
- Suite lama tetap hijau: `tests_security` (133) dan `tests_ai` (136), masing-masing dijalankan dalam proses pytest sendiri (R16).

**Commit:**
- Commit per task, `git add` per path, dengan trailer:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01WetgRXmuAJkoYLhyp3fN6g
  ```
- Jangan commit `.env`, `yarn.lock`, `node_modules`, `frontend/build`, `.superpowers/`, atau `.claude/`.

**Deploy:** skrip deploy tidak pernah dijalankan ke docker atau host. Uji dilakukan secara tekstual, dengan `bash -n`, dan dengan `docker compose config`.

**Lingkungan lokal (dipakai di semua langkah "Jalankan"):**

```bash
# mongod standalone (sudah ada): 127.0.0.1:27017
# mongod replica set (Task 3 menyalakannya sekali per mesin):
mongod --replSet rs0 --port 27018 --dbpath <scratchpad>/mongo-rs --bind_ip 127.0.0.1 \
  --setParameter enableTestCommands=1 --fork --logpath <scratchpad>/mongod-rs.log
python3 scripts/dev/mongo_rs_init.py --host 127.0.0.1:27018
export RS_URL="mongodb://127.0.0.1:27018/?replicaSet=rs0"
export SA_URL="mongodb://127.0.0.1:27017"
```

- Suite estate: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q`.
- Suite standalone: `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q`.
- Suite legacy: `MONGO_URL="$SA_URL" python -m pytest tests_security -q`, lalu `MONGO_URL="$SA_URL" python -m pytest tests_ai -q` (jangan pernah digabung dalam satu perintah; R16).
- Gerbang statis: `python3 scripts/gates/run.py` dari akar repo.

## Review Focus

1. **Instance lama tanpa replica set setelah upgrade.** Startup harus sukses, `/api/health` menjawab 200, terbit dan batal BAST legacy sukses, rute estate menjawab 503, dan estate-disable tetap bisa dipakai. Diuji oleh Task 15 `test_standalone_boot_and_bast`.
2. **Galat transaksi.** Galat transien dicoba ulang sampai berhasil. Galat non-transien di tengah transaksi tidak meninggalkan sisa. Diuji oleh Task 3 `test_transient_error_is_retried` dan `test_non_transient_error_leaves_nothing`.
3. **Batas periode di zona kawasan.**
   - 23:30 WIB 31 Jan 2027 → `2027-01`.
   - 00:30 WIB 1 Feb 2027 → `2027-02`.
   - 23:30 WIB 31 Des 2026 → `2026-12`.
   - Diuji oleh Task 4 `test_period_boundary_wib`.
4. **Alat data legacy berhadapan dengan estate.**
   - Restore dari arsip yang memuat koleksi estate: koleksi itu diabaikan dan data estate utuh.
   - Purge yang mencakup proyek yang dirujuk estate ditolak 409 untuk seluruh purge, dan tidak ada yang terhapus.
   - START_EMPTY tetap jalan walau cek rujukan rusak.
   - Diuji oleh Task 14 `test_restore_ignores_estate_collections`, `test_purge_rejected_whole_when_project_referenced`, dan `test_start_empty_purge_survives_ref_check_failure`.
5. **Outbox.** `dispatch_once` yang dipanggil 5× bersamaan menghasilkan efek handler tepat sekali. Event yang menjadi `dead` tidak membuat kesiapan merah dan tidak memblokir rute. Diuji oleh Task 10 `test_concurrent_dispatch_effect_once` dan `test_dead_event_does_not_block_routes`.

## Struktur berkas

| Path | Tanggung jawab | Task |
|---|---|---|
| `scripts/gates/{common,ratchet,run}.py`, `run.sh`, `gNN_*.py`, `tests/` | Gerbang statis AST + ratchet | 1, 2, 5, 17 |
| `quality/ratchet-baseline.json`, `ratchet-log.md` | Baseline ratchet legacy + log kenaikan | 1 |
| `quality/schema-snapshot.json`, `openapi-estate.json`, `audit-exceptions.json` | Snapshot G16/G17, pengecualian G13 | 5, 17 |
| `scripts/dev/mongo_rs_init.py` | Inisiasi replica set dev/CI (idempoten) | 3 |
| `backend/platform_data/errors.py` | `PDError` + kode/pesan problem | 3 |
| `backend/platform_data/collections.py` | Satu-satunya akses Mongo (codec UTC) | 3 |
| `backend/platform_data/tx.py`, `failpoints.py` | Transaksi + deteksi RS; failpoint kode | 3 |
| `backend/platform_data/money.py`, `bizdate.py` | Rupiah, basis poin, alokasi; tanggal bisnis | 4 |
| `backend/platform_data/schema.py`, `registry.py`, `specs.py`, `design_card.md` | `CollectionSpec` → `$jsonSchema`; daftar spec; 9 koleksi `pd_*` | 5 |
| `backend/platform_data/repo.py` | `TenantRepo`, `Ctx`, `scoped` | 6 |
| `backend/platform_data/transitions.py` | Transisi CAS + riwayat + `pd_state_transitions` | 7 |
| `backend/platform_data/indexes.py`, `readiness.py`, `flags.py` | Pasang/verifikasi skema; kesiapan; `estate.enabled` | 8 |
| `backend/platform_data/idempotency.py`, `rate.py` | `Idempotency-Key`; batas laju Mongo | 9 |
| `backend/platform_data/outbox.py` | Publish dalam transaksi, dispatcher, handler | 10 |
| `backend/platform_data/numbering.py`, `invariants.py`, `migrations.py`, `t0_check.py` | Nomor dokumen; temuan DQ; catatan migrasi + CLI cek T0 | 11 |
| `backend/platform_data/testing/{failpoint,specs,route_walker,contracts,openapi_diff}.py` | Harness uji yang bebas legacy | 3, 6, 13, 17 |
| `backend/estate/public_api.py`, `jobs.py`, `spec_modules.py` | Permukaan untuk legacy; job APScheduler; daftar modul spec estate (R10) | 12, 13 |
| `backend/estate/api/{__init__,errors,deps,ready_v1,manager_v1}.py` | Router estate + dependensi authN/authZ/gerbang | 12, 13 |
| `backend/estate/adapters/{staff_auth,units}.py`, `ALLOWLIST` | Jalan tunggal ke legacy | 12, 13 |
| `backend/estate/identity/{models,service,queries}.py`, `design_card.md` | Contoh koleksi `estates` | 13 |
| `backend/estate_refs.py` | Helper legacy: penolakan 409 bila dirujuk estate | 14 |
| `backend/tests_estate/`, `backend/tests_estate_standalone/` | Suite replica set dan standalone | 3–15 |
| `deploy/compose.instance.rs.yml`, `deploy/ci/compose-ci.env`; ubah `deploy/lib.sh`, `add_instance.sh`, `backup.sh` | Override replica set per instance (opt-in `MONGO_TOPOLOGY=replset`) | 16 |
| `.github/workflows/ci.yml`, `.github/CODEOWNERS`, `.pre-commit-config.yaml`, `ruff.toml`, `.gitleaks.toml`, `.gitleaksignore`, `frontend/eslint.config.js` | CI dan higiene | 3, 17, 18 |
| `AGENTS.md`, `CLAUDE.md`, `docs/engineering/**`, `docs/adr/**` | Aturan, panduan, ADR, runbook | 19 |

---

### Task 1: Kerangka gerbang statis, ratchet, G1, G2, G3, G14, G19

**Files:**
- Create: `scripts/gates/__init__.py` (kosong), `scripts/gates/common.py`, `ratchet.py`, `run.py`, `run.sh`, `g01_router_no_db.py`, `g02_estate_boundary.py`, `g03_legacy_touch_estate.py`, `g14_file_size.py`, `g19_adapter_allowlist.py`
- Create: `scripts/gates/tests/conftest.py`, `test_gate_g01.py`, `test_gate_g02.py`, `test_gate_g03.py`, `test_gate_g14.py`, `test_gate_g19.py`, `test_gate_ratchet.py`
- Create: `quality/ratchet-baseline.json`, `quality/ratchet-log.md`
- Modify: `scripts/validate_compliance.py:15` (`ROOT`)
- Modify: `.gitignore` (tambah `.pytest_cache/` dan `memory/gatelogs/`)

**Interfaces:**
- Produces (dipakai semua gerbang di Task 2, 5, dan 17):
  ```python
  # scripts/gates/common.py
  @dataclass(frozen=True)
  class Violation: gate: str; path: str; line: int; message: str
  @dataclass
  class GateResult:
      gate: str
      blocking: list[Violation] = field(default_factory=list)   # mode B
      ratchet: dict[str, int] = field(default_factory=dict)      # mode R: path legacy -> jumlah
  NEW_PY_DIRS = ("backend/platform_data", "backend/estate")
  THIRD_PARTY_ESTATE = frozenset({"fastapi", "starlette", "pydantic", "pydantic_core", "apscheduler"})
  THIRD_PARTY_PLATFORM = THIRD_PARTY_ESTATE | {"pymongo", "bson", "motor"}
  def rel(root: Path, p: Path) -> str                     # posix, relatif akar repo
  def py_files(root: Path, rel_dir: str) -> list[Path]    # rekursif, tanpa __pycache__
  def new_py(root: Path) -> list[Path]                    # NEW_PY_DIRS
  def legacy_py(root: Path) -> list[Path]                 # backend/**/*.py minus NEW_PY_DIRS, backend/tests*/, __pycache__
  def module_name(root: Path, p: Path) -> str             # backend/estate/api/x.py -> "estate.api.x"
  def imports(tree: ast.Module, module: str) -> list[tuple[str, int]]  # nama modul absolut + baris; relatif di-resolve dari `module`
  def parse(p: Path) -> ast.Module
  # setiap gNN_*.py: GATE = "Gn"; def check(root: Path) -> GateResult
  ```
- CLI: `python3 scripts/gates/run.py [--only G1,G2] [--files P ...] [--write-baseline] [--root DIR]` (`--files` dan `--write-baseline` tidak boleh bersamaan).
  - Exit 0 bila lulus; baris terakhir `GERBANG LULUS`.
  - Exit 1 bila gagal; baris terakhir `GERBANG GAGAL`.

- [ ] **Step 1: Tulis tes gagal** (`scripts/gates/tests/`)
  - Fixture `tree(tmp_path)` mengembalikan fungsi `write(relpath, text)` yang menulis ke pohon sementara.
  - Tiap tes menyusun satu berkas yang melanggar dan satu berkas yang bersih.

```python
def test_g01_counts_legacy_and_blocks_estate_api(tree):
    tree("backend/routers/a_router.py", "from db import db\nasync def f():\n    return await db.users.find_one({})\n")
    tree("backend/estate/api/x_v1.py", "from platform_data import repo\n")
    r = g01_router_no_db.check(tree.root)
    assert r.ratchet == {"backend/routers/a_router.py": 2}        # 1 impor + 1 pemakaian db.<attr>
    assert [v.path for v in r.blocking] == ["backend/estate/api/x_v1.py"]   # repo/collections dilarang di router

def test_g02_estate_cannot_import_legacy_platform_cannot_import_estate(tree):
    tree("backend/estate/identity/service.py", "import rbac\nfrom platform_data import repo\n")
    tree("backend/estate/adapters/units.py", "from db import db\n")             # adapter: urusan G19
    tree("backend/platform_data/x.py", "from estate import public_api\nfrom db import db\n")
    tree("backend/platform_data/collections.py", "def f():\n    from db import db\n")
    msgs = {(v.path, v.line) for v in g02_estate_boundary.check(tree.root).blocking}
    assert msgs == {("backend/estate/identity/service.py", 1), ("backend/platform_data/x.py", 1),
                    ("backend/platform_data/x.py", 2)}

def test_g03_only_public_api_and_only_allowed_importers(tree):
    tree("backend/server.py", "from estate import public_api\n")
    tree("backend/foo.py", "import estate.public_api\nfrom estate.identity import service\nimport platform_data.repo\n")
    v = g03_legacy_touch_estate.check(tree.root).blocking
    assert {(x.path, x.line) for x in v} == {("backend/foo.py", 1), ("backend/foo.py", 2), ("backend/foo.py", 3)}

def test_g19_adapter_modules_and_collections_must_be_listed(tree):
    tree("backend/estate/adapters/ALLOWLIST", "module db\ncollection projects\n")
    tree("backend/estate/adapters/units.py",
         "from db import db\nimport rbac\nasync def f(n):\n    await db.projects.find_one({})\n"
         "    await db.units.find_one({})\n    await db[n].find_one({})\n")
    lines = sorted(v.line for v in g19_adapter_allowlist.check(tree.root).blocking)
    assert lines == [2, 5, 6]          # rbac tak terdaftar, units tak terdaftar, nama dinamis

def test_g14_scans_given_root(tree):
    tree("backend/big.py", "x = 1\n" * 801)
    assert g14_file_size.check(tree.root).blocking         # COMPLIANCE_ROOT dipakai, tidak lagi /app

def test_ratchet_rules(tmp_path):
    base = {"G1": {"a.py": 2}}
    assert ratchet.compare(base, {"G1": {"a.py": 3}})                  # naik -> pesan
    assert ratchet.compare(base, {"G1": {"a.py": 2, "b.py": 1}})       # berkas baru -> pesan
    assert "perbarui baseline" in ratchet.compare(base, {"G1": {"a.py": 1}})[0]
    assert ratchet.compare(base, {"G1": {"a.py": 2}}) == []
    p = tmp_path / "b.json"; p.write_text(json.dumps(base)); log = tmp_path / "log.md"
    with pytest.raises(SystemExit): ratchet.write(p, log, {"G1": {"a.py": 3}}, allow_reason=None)
    ratchet.write(p, log, {"G1": {"a.py": 3}}, allow_reason="uji")    # alasan -> tertulis + log
    assert json.loads(p.read_text()) == {"G1": {"a.py": 3}} and "uji" in log.read_text()
    ratchet.write(p, log, {"G1": {"a.py": 3}, "G9": {"c.py": 4}}, allow_reason=None)   # gerbang baru: baseline awal

def test_ratchet_files_restricts_baseline(tmp_path):                  # test_gate_ratchet.py
    base = {"G1": {"a.py": 2, "b.py": 5}}
    assert ratchet.restrict(base, {"a.py"}) == {"G1": {"a.py": 2}}
    assert ratchet.compare(ratchet.restrict(base, {"a.py"}), {"G1": {"a.py": 2}}) == []   # b.py tidak terbaca "turun"
    with pytest.raises(SystemExit) as e: run.main(["--write-baseline", "--files", "a.py", "--root", str(tmp_path)])
    assert e.value.code == 2
```

- [ ] **Step 2: Jalankan dan pastikan gagal.**
  - Perintah: `python3 -m pytest scripts/gates/tests -q`
  - Harapan: FAIL dengan `ModuleNotFoundError: scripts.gates...`.
  - Tes mengimpor lewat `sys.path.insert(0, <akar repo>)` di `conftest.py`.

- [ ] **Step 3: Implementasi.**
  - **`common.py`:** sesuai Interfaces. `imports()` menelusuri semua `ast.Import`/`ast.ImportFrom`, termasuk yang ada di dalam fungsi dan `if TYPE_CHECKING`. Stdlib = `sys.stdlib_module_names`.
  - **G1:**
    - File legacy: `backend/routers/*.py`, mode R. Hitungan = jumlah node impor `db`/`motor*`/`pymongo*`, ditambah jumlah node `Attribute`/`Subscript` yang `value`-nya `Name("db")`.
    - Kode baru: `backend/estate/api/**/*.py`, mode B. Larangannya sama, ditambah impor `platform_data.collections` dan `platform_data.repo`.
  - **G2:**
    - `estate/**` di luar `adapters/`: modul teratas yang diimpor harus ∈ stdlib ∪ `THIRD_PARTY_ESTATE` ∪ {`platform_data`, `estate`}.
    - `platform_data/**`: modul teratas harus ∈ stdlib ∪ `THIRD_PARTY_PLATFORM` ∪ {`platform_data`}. Pengecualian: `db` hanya boleh di `backend/platform_data/collections.py`.
  - **G3:**
    - `ALLOWED_IMPORTERS = {"backend/server.py", "backend/tenant_data.py", "backend/estate_refs.py"}`.
    - Di berkas `legacy_py`, setiap impor `estate`/`estate.*` selain `estate.public_api` (atau `from estate import public_api`) adalah pelanggaran.
    - Impor `estate.public_api` dari berkas di luar `ALLOWED_IMPORTERS` juga pelanggaran.
    - Setiap impor `platform_data*` dari legacy adalah pelanggaran.
    - Semua berstatus blocking.
  - **G14:** `subprocess.run([sys.executable, "scripts/validate_compliance.py"], env={..., "COMPLIANCE_ROOT": str(root)})`. Exit ≠ 0 menjadi satu pelanggaran blocking berisi stdout.
  - **G19:**
    - Format `ALLOWLIST`: baris `module <dotted>` atau `collection <nama>`; `#` = komentar.
    - Impor yang bukan stdlib/pihak ketiga/`platform_data`/`estate` harus cocok dengan `module` yang terdaftar (persis, atau submodulnya).
    - Koleksi dipakai lewat `db.<attr>`, `db["lit"]`, atau `db.get_collection("lit")`; namanya harus terdaftar sebagai `collection`.
    - `db[<bukan literal>]` adalah pelanggaran.
  - **`ratchet.py`:**
    - `compare(baseline, current) -> list[str]`: melaporkan angka yang naik, berkas baru, dan angka yang turun (pesan berisi "perbarui baseline").
    - `write(path, log_path, current, allow_reason)`: kenaikan pada kunci gerbang yang sudah ada butuh alasan; tanpa alasan `SystemExit(1)`. Gerbang yang belum ada di baseline ditulis sebagai baseline awal.
    - Setiap penulisan menambah baris ke log: `- <YYYY-MM-DD> <gerbang> <berkas> <lama>→<baru>: <alasan|baseline awal|turun>`.
    - Alasan dibaca dari env `RATCHET_ALLOW_INCREASE`.
  - **`run.py`:**
    - `GATES` = daftar modul.
    - Menjalankan semua gerbang, menggabungkan `ratchet` menjadi `{gate: {file: n}}`, membandingkannya dengan `quality/ratchet-baseline.json`, mencetak pelanggaran (`path:line [Gn] pesan`), lalu `GERBANG LULUS`/`GERBANG GAGAL`.
    - `--files` membatasi laporan blocking dan ratchet ke path yang diberikan. Baseline juga dibatasi ke path yang sama lewat `ratchet.restrict(data, paths) -> dict` **sebelum** `compare`, supaya berkas baseline yang tidak disentuh tidak terbaca sebagai "turun".
    - `--write-baseline` bersama `--files` ditolak: pesan galat lalu `SystemExit(2)`.
    - Titik masuk: `def main(argv: list[str] | None = None) -> int`.
  - **`run.sh`:** `cd "$(dirname "$0")/../.." && exec python3 scripts/gates/run.py "$@"`.
  - **`validate_compliance.py`:** `ROOT = os.environ.get("COMPLIANCE_ROOT") or str(Path(__file__).resolve().parents[1])`.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `python3 -m pytest scripts/gates/tests -q` → semua PASS.
  - `python3 scripts/validate_compliance.py` → `COMPLIANCE PASSED`. Kali ini benar-benar memindai repo; bila ada pelanggaran nyata, perbaiki dulu.
  - `python3 scripts/gates/run.py --write-baseline` → menulis baseline awal G1 (± 119 berkas router).
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add scripts/gates scripts/validate_compliance.py quality/ratchet-baseline.json quality/ratchet-log.md .gitignore
git commit -m "feat(gates): kerangka gerbang AST + ratchet; G1 G2 G3 G14 G19; validate_compliance pindai repo"
```

---

### Task 2: Gerbang G6, G7, G8, G11, dan hitungan G15

**Files:**
- Create: `scripts/gates/g06_secret_defaults.py`, `g07_no_insecure_random.py`, `g08_no_raw_body_set.py`, `g11_time_money_hygiene.py`, `g15_prototype_quarantine.py`
- Create: `scripts/gates/tests/test_gate_g06.py`, `test_gate_g07.py`, `test_gate_g08.py`, `test_gate_g11.py`, `test_gate_g15.py`
- Modify: `scripts/gates/run.py` (`GATES`), `quality/ratchet-baseline.json`, `quality/ratchet-log.md`

**Interfaces:**
- Consumes: `common.*` dari Task 1.
- Produces: `g11_time_money_hygiene.MONEY_PATHS = ("backend/estate/billing/", "backend/estate/payments/", "backend/estate/ledger/", "backend/platform_data/money.py")`. Task 5 menambahkan pemeriksaan model `money=True`.

- [ ] **Step 1: Tulis tes gagal**

```python
def test_g06_secret_default_in_code_and_compose(tree):
    tree("backend/estate/x.py", 'import os\nA = os.environ.get("APP_TOKEN_SECRET", "dev")\n'
         'B = os.getenv("DB_NAME", "x")\nC = os.environ.get("PORTAL_OTP_PEPPER", "")\n')
    tree("backend/old.py", 'import os\nK = os.environ.get("WA_KEY", "abc")\n')
    tree("deploy/compose.x.yml", "x: ${JWT_SECRET:-changeme}\ny: ${JWT_SECRET:-}\nz: ${DEMO_MODE:-false}\n")
    r = g06_secret_defaults.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {("backend/estate/x.py", 2), ("deploy/compose.x.yml", 1)}
    assert r.ratchet == {"backend/old.py": 1}

def test_g07_random_module(tree):
    tree("backend/platform_data/a.py", "import random\n"); tree("backend/old.py", "from random import choice\n")
    r = g07_no_insecure_random.check(tree.root)
    assert [v.path for v in r.blocking] == ["backend/platform_data/a.py"] and r.ratchet == {"backend/old.py": 1}

def test_g08_raw_body(tree):
    tree("backend/estate/api/m_v1.py",
         "from fastapi import APIRouter\nrouter = APIRouter()\n@router.post('/x')\n"
         "async def h(body: dict):\n    return body\n"
         "@router.post('/y')\nasync def g(body: In):\n    await svc.patch(1, body.model_dump())\n")
    tree("backend/routers/o_router.py",
         "@router.put('/z')\nasync def z(payload: dict):\n    await db.t.update_one({}, {'$set': payload})\n"
         "    await db.t.insert_one({**payload})\n    await db.t.update_one({}, {'$set': payload.dict()})\n")
    r = g08_no_raw_body_set.check(tree.root)
    assert sorted(v.line for v in r.blocking) == [4, 8] and r.ratchet == {"backend/routers/o_router.py": 3}

def test_g11_time_and_money(tree):
    tree("backend/platform_data/t.py", "from datetime import datetime, date\n"
         "a = datetime.utcnow()\nb = date.today()\nc = datetime.now()\nd = datetime.now(UTC)\n")
    tree("backend/estate/billing/calc.py", "x = round(1.5)\nclass M:\n    amount: float\n")
    tree("backend/old.py", "import datetime as dt\nx = dt.datetime.utcnow()\n")
    r = g11_time_money_hygiene.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {("backend/platform_data/t.py", 2), ("backend/platform_data/t.py", 3),
        ("backend/platform_data/t.py", 4), ("backend/estate/billing/calc.py", 1), ("backend/estate/billing/calc.py", 3)}
    assert r.ratchet == {"backend/old.py": 1}

def test_g15_useproto_count_and_live_quarantine(tree):
    tree("frontend/src/prototype/surfaces/a/A.js", "useProto(s=>s)\nuseProto(s=>s.x)\n")
    tree("frontend/src/prototype/services/useStore.js", "export function useProto(selector) {}\n")
    tree("frontend/src/prototype/services/live/bills.js", "import { useProto } from '../useStore';\n")
    r = g15_prototype_quarantine.check(tree.root)
    assert r.ratchet == {"frontend/src/prototype/surfaces/a/A.js": 2}
    assert [v.path for v in r.blocking] == ["frontend/src/prototype/services/live/bills.js"]
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `python3 -m pytest scripts/gates/tests -q -k "g06 or g07 or g08 or g11 or g15"`. Harapan: FAIL karena `ModuleNotFoundError`.

- [ ] **Step 3: Implementasi.** Kode baru (`new_py`) memakai mode B; legacy (`legacy_py`) memakai mode R. Tes (`backend/tests*`) tidak dipindai.
  - **G6:**
    - Yang diperiksa: panggilan `os.environ.get`, `os.getenv`, dan `os.environ.setdefault` yang argumen pertamanya literal cocok dengan `(?i)SECRET|KEY|PASSWORD|OTP|PEPPER|TOKEN`.
    - Pelanggaran bila argumen kedua berupa konstanta yang bukan `None` dan bukan `""`.
    - Compose (`deploy/*.yml`, mode B): regex `\$\{([A-Z0-9_]*(SECRET|KEY|PASSWORD|OTP|PEPPER|TOKEN)[A-Z0-9_]*):-([^}]+)\}`.
  - **G7:** setiap `import random` atau `from random import`.
  - **G8:**
    - Handler = fungsi yang dekoratornya berupa `@<nama>.(get|post|put|patch|delete)(...)`.
    - Mode B (`backend/estate/api/`): pelanggaran bila parameter beranotasi `dict`, `Dict[...]`, `Any`, atau `Request` lalu memanggil `.json()`; atau bila `<param>.model_dump()`/`.dict()` diteruskan langsung sebagai argumen.
    - Mode R (`backend/routers/`, `backend/*.py`): hitung nilai `"$set"` atau argumen `insert_one`/`insert_many` yang berupa `Name` parameter, `<param>.dict()`/`.model_dump()`, atau dict dengan spread `**<param>`.
  - **G11:**
    - Waktu: `Call` ke atribut `utcnow`/`utcfromtimestamp`; `today` pada `date`/`datetime`; `now` tanpa argumen.
    - Uang: di `MONEY_PATHS`, setiap `round(` dan setiap anotasi `float` di badan kelas.
  - **G15:**
    - Mode R: hitung `useProto(` per berkas di `frontend/src/prototype/**/*.js`, kecuali `services/useStore.js` dan `__tests__/`.
    - Mode B: berkas di `services/live/` yang memuat `useProto(` atau mengimpor (regex baris `import`/`require`) `store`, `useStore`, `fixtures`, atau `services/demo`.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Tes gerbang PASS.
  - `python3 scripts/gates/run.py --write-baseline` menambah baseline awal G6/G7/G8/G11/G15. Total hitungan G15 harus 58 (57 di `surfaces`/`components` + 1 di `lib/useLoad.js`); catat angka ini di `ratchet-log.md`.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add scripts/gates quality/ratchet-baseline.json quality/ratchet-log.md
git commit -m "feat(gates): G6 rahasia bawaan, G7 random, G8 body mentah, G11 waktu/uang, G15 hitungan useProto"
```

---

### Task 3: Harness replica set dan inti `platform_data` (errors, collections, tx, failpoints)

**Files:**
- Create: `scripts/dev/mongo_rs_init.py`
- Create: `backend/platform_data/__init__.py` (docstring saja, tanpa impor), `errors.py`, `collections.py`, `tx.py`, `failpoints.py`, `testing/__init__.py`, `testing/failpoint.py`
- Create: `backend/tests_estate/pytest.ini`, `conftest.py`, `test_pd_tx.py`
- Create: `backend/requirements-dev.txt`, `ruff.toml`
- Modify: `backend/tests_ai/README.md` (bagian "MongoDB replica set untuk tests_estate")

**Interfaces:**
- Produces:
  ```python
  # errors.py — tabel kode (status, code, pesan bawaan)
  class PDError(Exception):
      status: ClassVar[int]; code: ClassVar[str]; message: ClassVar[str]
      def __init__(self, message: str | None = None, **extra: Any) -> None   # extra -> field problem tambahan
  NotFound(404,"not_found","Data tidak ditemukan.")            Forbidden(403,"forbidden","Akses ditolak.")
  StateConflict(409,"state_conflict","Data sudah berubah. Muat ulang lalu coba lagi.")
  IllegalTransition(409,"illegal_transition","Perubahan status ini tidak diizinkan.")
  Duplicate(409,"duplicate","Data dengan kunci yang sama sudah ada.")
  IdempotencyKeyRequired(428,"idempotency_key_required","Header Idempotency-Key wajib untuk permintaan ini.")
  RequestInProgress(409,"request_in_progress","Permintaan yang sama sedang diproses. Tunggu sebentar.")
  IdempotencyKeyReused(422,"idempotency_key_reused","Idempotency-Key ini sudah dipakai untuk permintaan lain.")
  ReplicaSetRequired(503,"replica_set_required","Fitur kawasan belum tersedia di server ini (database belum replica set).")
  EstateNotReady(503,"estate_not_ready","Fitur kawasan sedang tidak siap. Hubungi admin.")
  EstateDisabled(503,"estate_disabled","Fitur kawasan belum dinyalakan untuk instance ini.")
  RateLimited(429,"rate_limited","Terlalu banyak permintaan. Coba lagi nanti.")
  ScopeError / TxRequired / UnknownCollection / FailpointError (500, kode masing-masing "scope_error",
      "tx_required", "unknown_collection", "failpoint"; pesan "Terjadi kesalahan internal.")
  # collections.py
  UTC_CODEC: CodecOptions            # tz_aware=True, tzinfo=timezone.utc
  def client() -> AsyncIOMotorClient            # malas: from db import client
  def database() -> AsyncIOMotorDatabase        # malas: from db import db; .with_options(codec_options=UTC_CODEC)
  def raw(spec) -> AsyncIOMotorCollection       # database()[spec.name]; argumen harus objek ber-atribut .name
  # tx.py
  async def detect() -> bool         # hello: setName ada dan isWritablePrimary -> set status modul; catat sekali
  def available() -> bool
  def on_commit(session, fn: Callable[[], None]) -> None     # dijalankan setelah commit sukses saja
  async def run_in_transaction(fn: Callable[[AsyncIOMotorClientSession], Awaitable[T]]) -> T
  # failpoints.py
  def hit(name: str) -> None         # melempar FailpointError(name) hanya bila env PD_TEST_FAILPOINTS == "1" dan nama aktif
  # testing/failpoint.py
  @contextmanager def failpoint(name: str) -> Iterator[None]
  @asynccontextmanager async def fail_command(commands: list[str], *, error_code: int, labels: list[str] = (),
                                              times: int = 1, skip: int = 0) -> AsyncIterator[None]
  ```
- `conftest.py` (tests_estate), diselesaikan **sebelum** impor `db`/`server`:
  - `DB_NAME = os.environ.get("ESTATE_TEST_DB") or f"pd_test_{secrets.token_hex(4)}"`.
  - `MONGO_URL` wajib; bila kosong, `SystemExit` dengan pesan yang menunjuk ke `scripts/dev/mongo_rs_init.py`.
  - `JWT_SECRET`, `SUPERADMIN_PASSWORD`, `DEMO_USER_PASSWORD`, `PORTAL_OTP_PEPPER` diisi acak lewat `secrets.token_urlsafe(32)`.
  - Env lain: `SEED_DEMO_USERS=true`, `AI_WORKER=off`, `STORAGE_PROVIDER=mongo`, `BACKUP_DIR=tempfile.mkdtemp()`, `PD_TEST_FAILPOINTS=1`.
  - Env yang dihapus: `ENV`, `DEMO_MODE`, `PORTAL_MASTER_OTP`, `WHATSAPP_*`, `ANTHROPIC_API_KEY`, `EMERGENT_LLM_KEY`.
  - `sys.path.insert(0, <backend>)`.
  - `pytest_sessionstart` memanggil `hello` lewat `pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=3000)`. Bila tanpa `setName`: `pytest.exit("tests_estate butuh MongoDB replica set — jalankan scripts/dev/mongo_rs_init.py (lihat backend/tests_ai/README.md)", returncode=3)`.
  - Fixture sesi autouse `_pd_session`: `await tx.detect()`, `yield`, lalu `drop_database(DB_NAME)`.
- `pytest.ini`: `asyncio_mode = auto`, `asyncio_default_fixture_loop_scope = session`, `asyncio_default_test_loop_scope = session`, `markers = concurrency(route): uji konkurensi rute uang (G9)`.
- `requirements-dev.txt`: `hypothesis==6.173.2`, `ruff==0.17.7`, `pip-audit==2.10.1`, `pre-commit==4.7.0`, `PyYAML` dengan versi persis yang terpasang (`pip show PyYAML`).
- `ruff.toml`: `target-version = "py311"`, `line-length = 110`, `include = ["backend/platform_data/**/*.py", "backend/estate/**/*.py", "backend/tests_estate/**/*.py", "backend/tests_estate_standalone/**/*.py", "scripts/gates/**/*.py", "scripts/dev/**/*.py"]`, `[lint] select = ["E", "F", "W", "I", "B", "UP", "S"]`, `ignore = ["S101"]` (assert di tes). Ditambah (ruff 0.17.7 terbukti melapor B008 untuk `Depends(...)` dan S607 untuk `git`/`bash`/`docker`/`yarn`/`node_modules/.bin/eslint`):

  ```toml
  [lint.flake8-bugbear]
  extend-immutable-calls = ["fastapi.Depends", "fastapi.Query", "fastapi.Header", "fastapi.Body", "fastapi.Path"]

  [lint.per-file-ignores]
  "scripts/gates/**" = ["S603", "S607"]
  "scripts/dev/**" = ["S603", "S607"]
  "backend/tests_estate/**" = ["S603", "S607"]
  "backend/tests_estate_standalone/**" = ["S603", "S607"]
  ```

  Bila S105/S106 muncul untuk sandi/token di tes, tambahkan hanya ke dua glob tes di atas.
- `mongo_rs_init.py --host H:P [--timeout 60]` (idempoten):
  - Koneksi `directConnection=True`. Galat koneksi (`ServerSelectionTimeoutError`, `AutoReconnect`, `ConnectionFailure`) dicoba ulang tiap detik sampai `--timeout`, karena mongod yang baru dijalankan (`docker run -d`) belum menerima koneksi selama beberapa detik.
  - `replSetGetStatus`. Bila hasilnya `NotYetInitialized` (kode 94), jalankan `replSetInitiate {"_id": "rs0", "members": [{"_id": 0, "host": H:P}]}`.
  - Tunggu sampai `hello.isWritablePrimary`, lalu cetak `rs0 PRIMARY di H:P`.
  - Exit 1 bila timeout.

- [ ] **Step 1: Nyalakan mongod replica set.** Perintah: blok "Lingkungan lokal" di Global Constraints, dengan dbpath baru `<scratchpad>/mongo-rs`. Inisiasinya baru bisa dijalankan setelah Step 3.

- [ ] **Step 2: Tulis tes gagal** (`backend/tests_estate/test_pd_tx.py`)

```python
PROBE = type("S", (), {"name": "pd_tx_probe"})()        # koleksi uji mentah; tes boleh, kode tidak

async def _count(): return await collections.raw(PROBE).count_documents({})

async def test_detect_true_on_replica_set():
    assert await tx.detect() is True and tx.available()

async def test_commit_persists():
    await collections.raw(PROBE).delete_many({})
    async def fn(s):
        await collections.raw(PROBE).insert_many([{"i": 1}, {"i": 2}], session=s); return "ok"
    assert await tx.run_in_transaction(fn) == "ok" and await _count() == 2

async def test_exception_aborts_all():
    await collections.raw(PROBE).delete_many({})
    async def fn(s):
        await collections.raw(PROBE).insert_one({"i": 1}, session=s); raise ValueError("x")
    with pytest.raises(ValueError): await tx.run_in_transaction(fn)
    assert await _count() == 0

async def test_transient_error_is_retried():                          # Review Focus 2
    await collections.raw(PROBE).delete_many({}); calls = []
    async def fn(s):
        calls.append(1); await collections.raw(PROBE).insert_many([{"i": 1}, {"i": 2}], session=s)
    async with fail_command(["insert"], error_code=112, labels=["TransientTransactionError"], times=1):
        await tx.run_in_transaction(fn)
    assert len(calls) == 2 and await _count() == 2

async def test_non_transient_error_leaves_nothing():                  # Review Focus 2
    await collections.raw(PROBE).delete_many({})
    async def fn(s):
        await collections.raw(PROBE).insert_one({"i": 1}, session=s)
        await collections.raw(PROBE).insert_one({"i": 2}, session=s)
    async with fail_command(["insert"], error_code=2, skip=1):
        with pytest.raises(pymongo.errors.OperationFailure): await tx.run_in_transaction(fn)
    assert await _count() == 0

async def test_unavailable_raises_replica_set_required(monkeypatch):
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    with pytest.raises(errors.ReplicaSetRequired) as e: await tx.run_in_transaction(lambda s: None)
    assert e.value.status == 503 and e.value.code == "replica_set_required"

async def test_on_commit_runs_after_commit_only():
    seen = []
    async def ok(s): tx.on_commit(s, lambda: seen.append("ok"))
    async def bad(s): tx.on_commit(s, lambda: seen.append("bad")); raise ValueError
    await tx.run_in_transaction(ok)
    with pytest.raises(ValueError): await tx.run_in_transaction(bad)
    assert seen == ["ok"]

def test_failpoint_only_when_active():
    failpoints.hit("a")
    with failpoint("a"), pytest.raises(errors.FailpointError): failpoints.hit("a")
    failpoints.hit("a")
```

- [ ] **Step 3: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_tx.py -q`. Harapan: FAIL karena `ModuleNotFoundError: platform_data`.

- [ ] **Step 4: Implementasi sesuai Interfaces.**
  - `run_in_transaction`:
    - Bila `not available()`, lempar `ReplicaSetRequired`.
    - `async with await client().start_session() as s: result = await s.with_transaction(fn, read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"), read_preference=ReadPreference.PRIMARY)`.
    - Setelah sukses, jalankan callback `on_commit` milik sesi itu; galat callback dicatat, tidak dilempar.
    - Callback disimpan di `dict[int, list]` dengan kunci `id(session)` dan dibersihkan di `finally`.
  - `fail_command`:
    - Memanggil `configureFailPoint: "failCommand"` dengan mode `{"times": times}`, atau `{"skip": skip}` bila `skip > 0`.
    - `data: {"failCommands": commands, "errorCode": error_code, "errorLabels": list(labels)}`.
    - Di `finally`, set `mode: "off"`.

- [ ] **Step 5: Jalankan dan pastikan lulus.**
  - `python3 scripts/dev/mongo_rs_init.py --host 127.0.0.1:27018` → `rs0 PRIMARY`.
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_tx.py -q` → 8 passed.
  - `MONGO_URL="$SA_URL" python -m pytest tests_estate -q` → keluar dengan kode 3 dan pesan replica set.
  - `pip install -r backend/requirements-dev.txt && ruff check` → bersih.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/mongo_rs_init.py backend/platform_data backend/tests_estate backend/requirements-dev.txt ruff.toml backend/tests_ai/README.md
git commit -m "feat(platform_data): harness replica set, errors, collections, tx dengan retry, failpoint"
```

---

### Task 4: `money` dan `bizdate`

**Files:**
- Create: `backend/platform_data/money.py`, `backend/platform_data/bizdate.py`
- Test: `backend/tests_estate/test_pd_money.py`, `backend/tests_estate/test_pd_bizdate.py`

**Interfaces:**
- Produces:
  ```python
  # money.py
  Rupiah = Annotated[int, Strict(), AfterValidator(_not_bool)]     # tolak float, Decimal, str, bool
  NonNegRupiah = Annotated[Rupiah, Field(ge=0)]
  BasisPoints = Annotated[int, Strict(), Field(ge=0, le=10_000)]
  def apply_bp(amount: int, bp: int) -> int          # Decimal(amount) * bp / 10000, quantize(1, ROUND_HALF_UP); non-int -> TypeError
  @dataclass(frozen=True) class OpenItem: id: str; due_date: str; period: str; outstanding: int
  @dataclass(frozen=True) class Allocation: lines: tuple[tuple[str, int], ...]; remainder: int
  def allocate_oldest_first(amount: int, items: Sequence[OpenItem]) -> Allocation
      # urut (due_date, period, id); amount < 0 atau non-int -> ValueError/TypeError; item outstanding <= 0 dilewati
  # bizdate.py
  DEFAULT_TZ = "Asia/Jakarta"
  def now_utc() -> datetime
  def local_date(at: datetime, tz: str = DEFAULT_TZ) -> str           # naive -> ValueError
  def estate_today(estate: Mapping[str, Any], now: datetime | None = None) -> str   # estate.get("timezone") or DEFAULT_TZ
  def period_of(date_str: str) -> str                                # validasi YYYY-MM-DD -> "YYYY-MM"
  def period_of_instant(at: datetime, tz: str = DEFAULT_TZ) -> str
  def due_date_for(period: str, settings: Mapping[str, Any]) -> str  # settings.get("due_day", 10); 1..28 else ValueError
  ```

- [ ] **Step 1: Tulis tes gagal**

```python
class M(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: money.Rupiah

@pytest.mark.parametrize("bad", [1.0, Decimal("1"), True, "1"])
def test_rupiah_rejects_non_int(bad):
    with pytest.raises(ValidationError): M(amount=bad)

def test_apply_bp_half_up():
    assert money.apply_bp(1005, 5000) == 503 and money.apply_bp(1, 5000) == 1
    assert money.apply_bp(100_000, 1100) == 11_000 and money.apply_bp(-1005, 5000) == -503
    with pytest.raises(TypeError): money.apply_bp(10.0, 5000)

def test_allocate_examples():
    items = [OpenItem("b2", "2027-02-10", "2027-02", 100), OpenItem("b1", "2027-01-10", "2027-01", 100)]
    assert money.allocate_oldest_first(150, items) == Allocation((("b1", 100), ("b2", 50)), 0)
    assert money.allocate_oldest_first(250, items).remainder == 50
    assert money.allocate_oldest_first(0, items) == Allocation((), 0)
    with pytest.raises(ValueError): money.allocate_oldest_first(-1, items)

@settings(max_examples=300)
@given(st.integers(0, 10**9), st.lists(st.tuples(st.dates(), st.integers(1, 10**8)), max_size=12))
def test_allocate_properties(amount, raw):
    items = [OpenItem(f"i{n}", d.isoformat(), d.isoformat()[:7], o) for n, (d, o) in enumerate(raw)]
    a = money.allocate_oldest_first(amount, items)
    assert sum(x for _, x in a.lines) + a.remainder == amount and all(x > 0 for _, x in a.lines)
    order = [i.id for i in sorted(items, key=lambda i: (i.due_date, i.period, i.id))]
    assert [b for b, _ in a.lines] == order[: len(a.lines)]                     # prefix tertua
    by = {i.id: i.outstanding for i in items}
    assert all(x == by[b] for b, x in a.lines[:-1]) and all(x <= by[b] for b, x in a.lines)

def test_period_boundary_wib():                                        # Review Focus 3
    jkt = "Asia/Jakarta"
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 16, 30, tzinfo=UTC), jkt) == "2027-01"  # 23:30 WIB
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 17, 30, tzinfo=UTC), jkt) == "2027-02"  # 00:30 WIB
    assert bizdate.period_of_instant(datetime(2026, 12, 31, 16, 30, tzinfo=UTC), jkt) == "2026-12"
    assert bizdate.period_of_instant(datetime(2027, 1, 31, 16, 30, tzinfo=UTC), "Asia/Makassar") == "2027-02"

def test_naive_rejected_and_today():
    with pytest.raises(ValueError): bizdate.local_date(datetime(2027, 1, 1))
    assert bizdate.estate_today({}, datetime(2027, 1, 31, 17, 30, tzinfo=UTC)) == "2027-02-01"
    assert bizdate.now_utc().tzinfo is not None

def test_due_date_for():
    assert bizdate.due_date_for("2027-02", {"due_day": 10}) == "2027-02-10"
    assert bizdate.due_date_for("2027-02", {}) == "2027-02-10"
    with pytest.raises(ValueError): bizdate.due_date_for("2027-02", {"due_day": 29})
    with pytest.raises(ValueError): bizdate.period_of("2027-2-1")
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_money.py tests_estate/test_pd_bizdate.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**
  - Zona waktu memakai `zoneinfo.ZoneInfo`. `tzdata==2026.3` sudah ada di `backend/requirements.txt`.
  - Alokasi: iterasi item yang sudah diurutkan; tiap item mendapat `take = min(sisa, outstanding)`; berhenti saat sisa 0.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → semua passed.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/money.py backend/platform_data/bizdate.py backend/tests_estate/test_pd_money.py backend/tests_estate/test_pd_bizdate.py
git commit -m "feat(platform_data): rupiah integer, basis poin HALF_UP, alokasi tertua-dulu, tanggal bisnis per zona"
```

---

### Task 5: Skema, registry, spec platform, kartu desain, G4/G5/G18, G11 model uang, dan G16

**Files:**
- Create: `backend/platform_data/schema.py`, `registry.py`, `specs.py`, `design_card.md`, `testing/specs.py`
- Create: `scripts/gates/g04_status_single_writer.py`, `g05_collection_registry.py`, `g18_design_card.py`
- Modify: `scripts/gates/g11_time_money_hygiene.py` (model `money=True`) dan `scripts/gates/run.py`
- Modify: `scripts/gates/common.py` (`load_specs`, `spec_modules`), `scripts/gates/tests/conftest.py` (fixture `fake_specs`)
- Test: `scripts/gates/tests/test_gate_g04.py`, `test_gate_g05.py`, `test_gate_g18.py`, `backend/tests_estate/test_pd_schema.py`, `test_g16_schema_snapshot.py`
- Create: `quality/schema-snapshot.json`

**Interfaces:**
- Produces:
  ```python
  # schema.py
  class ActorRef(BaseModel):            # frozen, extra=forbid, strict
      type: Literal["staff", "resident", "system", "device"]; id: str = Field(min_length=1)
  class HistoryEntry(BaseModel):
      from_state: str; to_state: str; at: datetime; actor: ActorRef; reason: str | None = None
  @dataclass(frozen=True)
  class IndexSpec:
      name: str; keys: tuple[tuple[str, int], ...]; unique: bool = False
      partial: Mapping[str, Any] | None = None; ttl_seconds: int | None = None
      business_key: bool = False; global_scope: bool = False
  @dataclass(frozen=True)
  class CollectionSpec:
      name: str; model: type[BaseModel]; owner: str; indexes: tuple[IndexSpec, ...]; design_card: str
      status_field: str | None = None
      transitions: Mapping[str, frozenset[str]] = field(default_factory=dict)
      patchable: frozenset[str] = frozenset(); estate_scoped: bool = False; base_fields: bool = True
      money: bool = False; retention: str = "permanent"
      legacy_refs: Mapping[str, str] = field(default_factory=dict)
  BASE_FIELDS = ("id", "org_id", "version", "created_at", "created_by", "updated_at")
  LEGACY_REF_KINDS = frozenset({"unit", "customer", "project", "handover"})
  def register(spec: CollectionSpec) -> CollectionSpec     # aturan di Step 3; nama ganda -> ValueError
  def unregister(name: str) -> None                         # hanya untuk tes (dipakai testing.specs)
  def get(name: str) -> CollectionSpec                      # tak ada -> UnknownCollection
  def all_specs() -> tuple[CollectionSpec, ...]             # urut nama
  def bson_schema(spec: CollectionSpec) -> dict
  def validator(spec: CollectionSpec) -> dict               # {"$jsonSchema": bson_schema(spec)}
  def validate_fields(spec: CollectionSpec, fields: Mapping[str, Any]) -> dict   # strict per field
  def snapshot() -> dict    # {nama: {"$jsonSchema", "indexes": [asdict...], "owner", "status_field", "transitions": {from: sorted}}}
  # registry.py
  SPEC_MODULES: tuple[str, ...] = ("platform_data.specs",)   # hanya modul platform; tidak pernah memuat "estate.*" (§5.2)
  def load_all() -> tuple[CollectionSpec, ...]   # impor SPEC_MODULES, lalu kembalikan SEMUA spec terdaftar (= all_specs()),
                                                 # termasuk spec estate yang didaftarkan saat estate.public_api diimpor (Task 12)
  # scripts/gates/common.py (tambahan)
  def load_specs(root: Path) -> tuple[Any, ...]
      # satu-satunya jalan gerbang ke registry: sys.path += root/backend; bila backend/estate/spec_modules.py ada,
      # impor tiap modul di estate.spec_modules.SPEC_MODULES; lalu return platform_data.registry.load_all()
  def spec_modules(root: Path) -> frozenset[str]
      # gabungan literal SPEC_MODULES dari backend/platform_data/registry.py dan backend/estate/spec_modules.py (dibaca AST)
  # scripts/gates/tests/conftest.py
  @pytest.fixture def fake_specs(tree, monkeypatch)
      # monkeypatch common.load_specs -> satu spec palsu `estates` (atribut seperti CollectionSpec: name, owner
      # "estate.identity.service", status_field "status", indexes dengan satu unik bisnis,
      # design_card "backend/estate/identity/design_card.md"), lalu tulis kartu lengkap 7 subjudul berisi ke pohon sementara
  # specs.py — konstanta: IDEMPOTENCY_KEYS, OUTBOX_EVENTS, EVENT_CONSUMPTIONS, STATE_TRANSITIONS,
  #   DOC_COUNTERS, DQ_FINDINGS, MIGRATION_RUNS, RATE_COUNTERS, INSTANCE_FLAGS (CollectionSpec)
  # testing/specs.py
  class ProbeModel(BaseModel):          # extra=forbid, strict
      name: str; status: Literal["draft", "open", "closed"] = "draft"; amount: Rupiah = 0; note: str | None = None
  def probe_spec(name: str, *, estate_scoped: bool = False, money: bool = False,
                 legacy_refs: Mapping[str, str] | None = None, model: type[BaseModel] = ProbeModel) -> CollectionSpec
      # transitions draft->{open,closed}, open->{closed}, closed->{open}; patchable {name, note, amount};
      # index uq_<name> (org_id, name) unique business_key; design_card "-"
  @contextmanager def temp_spec(spec: CollectionSpec) -> Iterator[CollectionSpec]   # register ... unregister
  ```
- Semua spec di `specs.py` memakai `base_fields=False` dan `design_card="backend/platform_data/design_card.md"`. Model menulis semua field sendiri, dan semuanya wajib kecuali yang bertanda `|None`.

| Konstanta | Koleksi | Field model | Status (pemilik → transisi) | Indeks |
|---|---|---|---|---|
| `IDEMPOTENCY_KEYS` | `pd_idempotency_keys` | `id, org_id, actor_key, route, key, body_hash, status, lease_until: datetime, response_status: int\|None, response_body: dict[str, Any]\|None, created_at, completed_at\|None` | `status` (`platform_data.idempotency`): `in_progress→completed` | `uq_idem` (org_id, actor_key, route, key) unik bisnis; `ttl_idem` (created_at) TTL 86400 |
| `OUTBOX_EVENTS` | `pd_outbox_events` | `id, org_id, topic, aggregate: AggregateRef{type, id}, payload: dict[str, Any], dedup_key, status, attempts: int≥0, available_at, lease_until\|None, last_error: str(≤2000)\|None, created_at, updated_at, done_at\|None` | `status` (`platform_data.outbox`): `pending→{done, dead}`, `dead→pending` | `uq_outbox_dedup` (dedup_key) unik bisnis `global_scope`; `ix_outbox_claim` (status, available_at) `global_scope`; `ix_outbox_org` (org_id, status, available_at) |
| `EVENT_CONSUMPTIONS` | `pd_event_consumptions` | `id, org_id, event_id, handler, consumed_at` | — | `uq_consumption` (org_id, event_id, handler) unik bisnis |
| `STATE_TRANSITIONS` | `pd_state_transitions` | `id, org_id, collection, entity_id, field, from_state, to_state, version: int≥2, actor: ActorRef, reason\|None, at` | — | `uq_state_transition` (org_id, collection, entity_id, field, version) unik bisnis |
| `DOC_COUNTERS` | `pd_doc_counters` | `id, org_id, scope, doc_type, year: int, value: int≥1, updated_at` | — | `uq_doc_counter` (org_id, scope, doc_type, year) unik bisnis |
| `DQ_FINDINGS` | `pd_dq_findings` | `id, org_id, check, severity: critical/warning, entity_key, entity_type, entity_id, detail: str(≤2000), status, first_seen_at, last_seen_at, resolved_at\|None` | `status` (`platform_data.invariants`): `open→resolved`, `resolved→open` | `uq_dq_finding` (org_id, check, entity_key) unik bisnis; `ix_dq_open` (org_id, status) |
| `MIGRATION_RUNS` | `pd_migration_runs` | `id, org_id, name, outcome: ok/failed, detail: str(≤2000)\|None, ran_at` | — | `uq_migration_run` (org_id, name, ran_at) unik bisnis |
| `RATE_COUNTERS` | `pd_rate_counters` | `id, org_id, bucket, window_start, count: int≥1, expires_at` | — | `uq_rate_bucket` (org_id, bucket, window_start) unik bisnis; `ttl_rate` (expires_at) TTL 0 |
| `INSTANCE_FLAGS` | `pd_instance_flags` | `id (= org_id), org_id, estate: EstateFlag{enabled: bool, enabled_by: ActorRef\|None, enabled_at\|None, disabled_by: ActorRef\|None, disabled_at\|None}, updated_at` | — | `uq_instance_flag` (org_id) unik bisnis |

- Pemetaan pydantic → `$jsonSchema`. `bson_schema` mengonversi `model.model_json_schema()` (dengan `$ref` di-inline dari `$defs`) menurut tabel berikut:

| JSON Schema dari pydantic | `$jsonSchema` |
|---|---|
| `type: string` (+ `minLength`/`maxLength`/`pattern`/`enum`) | `bsonType: "string"` (+ batas yang sama) |
| `type: integer` (`int`, `Rupiah`) (+ `minimum`/`maximum`/`exclusive*`) | `bsonType: ["int", "long"]` (+ batas) |
| `type: boolean` | `bsonType: "bool"` |
| `type: number` (`float`) | `bsonType: "double"` (G11 menolaknya di spec `money=True`) |
| `type: string, format: date-time` | `bsonType: "date"` |
| `format: date` / `time` / `duration` | `ValueError` (pakai string `*_date` dengan `pattern`) |
| `type: array` (+ `items`, `minItems`, `maxItems`) | `bsonType: "array"` (+ sama) |
| `$ref` / objek model | `bsonType: "object"`, `properties`, `required` (diurutkan), `additionalProperties: false` |
| `type: object` tanpa `properties` (`dict[str, Any]`) / `{}` (`Any`) | `bsonType: "object"` / `{}` |
| `anyOf: [X, {type: null}]` | X dengan `bsonType` ditambah `"null"`; tidak masuk `required` |
| `const` / `enum` (Literal, Enum) | `enum` (+ `bsonType` dari `type`) |
| `title`, `description`, `default`, `examples` | dibuang |
| akar dokumen | ditambah `_id: {bsonType: "objectId"}`; bila `base_fields`: `id` string minLength 1, `org_id` string minLength 1, `version` `["int","long"]` minimum 1, `created_at`/`updated_at` date, `created_by` = objek `ActorRef`; `estate_id` string minLength 1 bila `estate_scoped`; `history` array maxItems 20 dari `HistoryEntry` (ditambahkan dan wajib) **hanya bila `base_fields` dan `status_field`** — spec `pd_*` (`base_fields=False`) tidak pernah mendapat `history` |

- [ ] **Step 1: Tulis tes gagal**

```python
# backend/tests_estate/test_pd_schema.py
@pytest.mark.parametrize("bad", [
    dict(model=AllowExtra), dict(indexes=(IndexSpec("ix", (("org_id", 1), ("name", 1))),)),    # tanpa unik bisnis
    dict(indexes=(IndexSpec("uq", (("name", 1),), unique=True, business_key=True),)),           # bukan org_id dulu
    dict(status_field="note"), dict(patchable=frozenset({"status"})),
    dict(legacy_refs={"invoice": "name"}), dict(model=DefinesVersion), dict(transitions={"draft": frozenset({"gone"})})])
def test_register_rejects_bad_specs(bad):
    spec = dataclasses.replace(probe_spec("tst_bad"), **bad)
    with pytest.raises(ValueError): schema.register(spec)

def test_bson_schema_mapping():
    s = schema.bson_schema(probe_spec("tst_map", estate_scoped=True))
    p = s["properties"]
    assert s["bsonType"] == "object" and s["additionalProperties"] is False and p["_id"] == {"bsonType": "objectId"}
    assert p["amount"]["bsonType"] == ["int", "long"] and p["note"]["bsonType"] == ["string", "null"]
    assert p["status"]["enum"] == ["draft", "open", "closed"] and p["created_at"]["bsonType"] == "date"
    assert p["history"]["maxItems"] == 20 and "estate_id" in s["required"] and "note" not in s["required"]
    assert s["required"] == sorted(s["required"])

def test_history_only_with_base_fields_and_status():
    assert "history" in schema.bson_schema(probe_spec("tst_h"))["required"]
    out = schema.bson_schema(specs.OUTBOX_EVENTS)              # base_fields=False walau punya status_field
    assert "history" not in out["properties"] and "history" not in out.get("required", [])

def test_bson_schema_rejects_date_type():
    with pytest.raises(ValueError): schema.bson_schema(probe_spec("tst_d", model=HasDateField))

def test_validate_fields_strict():
    spec = probe_spec("tst_vf")
    assert schema.validate_fields(spec, {"name": "a"}) == {"name": "a"}
    for bad in ({"name": 1}, {"nope": 1}, {"status": "open"}, {"version": 3}):
        with pytest.raises(ValueError): schema.validate_fields(spec, bad)

def test_platform_specs_registered():
    names = {s.name for s in registry.load_all()}
    assert {"pd_idempotency_keys", "pd_outbox_events", "pd_event_consumptions", "pd_state_transitions",
            "pd_doc_counters", "pd_dq_findings", "pd_migration_runs", "pd_rate_counters", "pd_instance_flags"} <= names

# backend/tests_estate/test_g16_schema_snapshot.py
def test_schema_snapshot_matches():
    registry.load_all(); path = REPO / "quality/schema-snapshot.json"; snap = schema.snapshot()
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.write_text(json.dumps(snap, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    assert json.loads(path.read_text()) == json.loads(json.dumps(snap)), \
        "Skema berubah: jalankan ulang dengan UPDATE_SNAPSHOTS=1 dan minta ulasan penjaga data"
```

```python
# scripts/gates/tests/test_gate_g04.py, test_gate_g05.py, test_gate_g18.py (pohon sementara + registry palsu lewat monkeypatch)
def test_g04_status_set_only_in_owner_or_transitions(tree, fake_specs):     # spec status "status" pemilik estate.identity.service
    tree("backend/estate/identity/service.py", "u = {'$set': {'status': 'active'}}\n")
    tree("backend/estate/billing/x.py", "u = {'$set': {'status': 'x'}}\nrepo.patch(i, {'status': 'x'}, expected_version=1, session=s)\n")
    tree("backend/old.py", "a = {'$set': {'status': 1}}\nb = {'$set': {'kyc_status': 2, 'state': 3}}\n")
    r = g04_status_single_writer.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {("backend/estate/billing/x.py", 1), ("backend/estate/billing/x.py", 2)}
    assert r.ratchet == {"backend/old.py": 2}

def test_g05_raw_db_and_spec_location(tree, fake_specs):
    tree("backend/estate/x.py", "from platform_data import collections\ncollections.database()['estates']\ncollections.raw('estates')\n")
    tree("backend/estate/y.py", "S = CollectionSpec(name='z')\n")        # modul tidak ada di common.spec_modules(root)
    assert sorted(v.line for v in g05_collection_registry.check(tree.root).blocking) == [1, 2, 3]   # y.py:1, x.py:2,3

def test_g18_design_card_requires_seven_headings(tree, fake_specs):
    tree("backend/estate/identity/design_card.md", "## Koleksi `estates`\n### Pemilik\nidentity\n### PII\n\n")
    msgs = [v.message for v in g18_design_card.check(tree.root).blocking]
    assert any("Penulis status" in m for m in msgs) and any("PII" in m and "kosong" in m for m in msgs)
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_schema.py tests_estate/test_g16_schema_snapshot.py -q` dan `python3 -m pytest scripts/gates/tests -q -k "g04 or g05 or g18"`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi.**
  - **Aturan `register`** (melanggar → `ValueError` berpesan Indonesia):
    1. Nama cocok dengan `^[a-z][a-z0-9_]{2,62}$` dan belum terdaftar.
    2. `model.model_config` memuat `extra="forbid"` dan `strict=True`.
    3. Minimal ada satu `IndexSpec` dengan `unique=True` dan `business_key=True`.
    4. Indeks TTL tepat satu key. Indeks lain diawali `("org_id", 1)` kecuali `global_scope=True`.
    5. `status_field`, bila ada, adalah field model bertipe `Literal`. Kunci dan nilai `transitions` ⊆ nilai `Literal` itu.
    6. `patchable` ⊆ field model − {`status_field`}.
    7. Kunci `legacy_refs` ⊆ `LEGACY_REF_KINDS`, dan nilainya adalah field model.
    8. Bila `base_fields=True`, model tidak boleh mendefinisikan `BASE_FIELDS`, `estate_id`, atau `history`.
    9. `bson_schema(spec)` berhasil dibangun.
  - **`validate_fields`:**
    - Kunci ∉ field model, ∈ `BASE_FIELDS`, atau = `status_field` → `ValueError`.
    - Tiap nilai divalidasi dengan `TypeAdapter(<anotasi field>).validate_python(v, strict=True)`. Galatnya dibungkus `ValueError`.
  - **Seam spec gerbang:** G4, G5, dan G18 membaca spec hanya lewat `common.load_specs(root)` (dipanggil sebagai atribut modul `common`, supaya `fake_specs` bisa menggantinya) dan daftar modul spec hanya lewat `common.spec_modules(root)`.
  - **G4:**
    - Peta `status_field → {owner}` diambil dari `common.load_specs(root)`.
    - Mode B (`new_py`): `Dict` yang menjadi nilai kunci `"$set"` atau argumen kedua `.patch(`, dan memuat kunci status field, adalah pelanggaran. Kecuali bila berkasnya `platform_data/transitions.py` atau modul `owner` dari field itu.
    - Mode R (legacy): hitung dict `"$set"` yang memuat kunci `status`, `state`, atau berakhiran `_status`.
  - **G5:**
    - Mode B (`new_py`): `Subscript` atas `database()` atau `Name("db")`, dan `raw(<literal str>)`, adalah pelanggaran di luar `platform_data/collections.py`.
    - Pemanggilan `CollectionSpec(` hanya boleh di modul yang terdaftar, yaitu gabungan `platform_data.registry.SPEC_MODULES` ∪ `estate.spec_modules.SPEC_MODULES` (`common.spec_modules(root)`).
    - Setiap spec dari `common.load_specs(root)` wajib punya indeks unik bisnis, dan berkas `design_card`-nya harus ada (kecuali `"-"`).
  - **G18:** untuk setiap spec dengan `design_card` ≠ `"-"`:
    - Ada bagian ``## Koleksi `<nama>` ``.
    - Bagian itu memuat ketujuh subjudul `### ` (R9) dan tiap isinya tidak kosong.
  - **G11 tambahan:** field bertipe `float` (termasuk di model bersarang) pada spec `money=True` adalah pelanggaran blocking.
  - **`design_card.md` platform:** isi ke-9 bagian `pd_*` menurut R9.
    - Pemilik = modul pada tabel di atas.
    - Retensi: idempotensi dan rate memakai TTL; lainnya permanen (retensi outbox ditinjau ulang di F6).
    - PII: tidak ada, kecuali payload outbox ("tanpa PII polos; id saja").
  - **`run.py`:** tambahkan G4, G5, dan G18 ke `GATES`.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && UPDATE_SNAPSHOTS=1 MONGO_URL="$RS_URL" python -m pytest tests_estate/test_g16_schema_snapshot.py -q`, lalu jalankan lagi tanpa `UPDATE_SNAPSHOTS` → PASS.
  - Tes gerbang dan tes skema PASS.
  - `python3 scripts/gates/run.py --write-baseline` (baseline awal G4 legacy), lalu `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data scripts/gates backend/tests_estate quality/schema-snapshot.json quality/ratchet-baseline.json quality/ratchet-log.md
git commit -m "feat(platform_data): CollectionSpec -> \$jsonSchema, registry, 9 koleksi pd_*, kartu desain; G4 G5 G18 G16"
```

---

### Task 6: `TenantRepo`

**Files:**
- Create: `backend/platform_data/repo.py`
- Modify: `backend/tests_estate/conftest.py` (fixture `ctx_a`, `ctx_b`, `probe`)
- Test: `backend/tests_estate/test_pd_repo.py`

**Interfaces:**
- Consumes: `schema.get/validate_fields/ActorRef`, `collections.raw`, `errors.*`, `bizdate.now_utc`.
- Produces:
  ```python
  @dataclass(frozen=True)
  class Ctx: org_id: str; actor: ActorRef; estate_id: str | None = None
  def scoped(spec: CollectionSpec | str, ctx: Ctx) -> TenantRepo
      # str -> schema.get (UnknownCollection); org_id kosong -> ScopeError; estate_scoped tanpa estate_id -> ScopeError
  class TenantRepo:
      spec: CollectionSpec; ctx: Ctx
      def scope_filter(self) -> dict                            # {"org_id": ..} (+ "estate_id")
      async def get(self, id: str, *, session=None) -> dict | None
      async def find(self, filter: Mapping | None = None, *, sort: Sequence[tuple[str, int]] | None = None,
                     limit: int = 100, session=None) -> list[dict]           # limit 1..100 else ValueError
      async def count(self, filter: Mapping | None = None, *, session=None) -> int
      async def insert(self, model: BaseModel, *, session) -> dict          # tipe harus spec.model (TypeError)
      async def patch(self, id: str, fields: Mapping[str, Any], *, expected_version: int, session) -> dict
  ```
  - Filter akhir = `{"$and": [scope_filter, filter]}`, atau `scope_filter` saja bila filter kosong.
  - Proyeksi selalu `{"_id": 0}`.
  - Tulis (`insert`, `patch`) wajib `session is not None and session.in_transaction`; bila tidak, `TxRequired`.
  - Dokumen `insert` = `model.model_dump()` ditambah `id=str(uuid4())`, `org_id`, `estate_id` (bila `estate_scoped`), `version=1`, `created_at=updated_at=now_utc()`, `created_by=ctx.actor.model_dump()`, dan `history=[]` (bila `status_field`).
  - `insert`: `DuplicateKeyError` → `Duplicate`.
  - `patch`: kunci ⊆ `spec.patchable` dan lolos `validate_fields`; kalau tidak, `ValueError`.
    - CAS: filter scope ∧ `id` ∧ `version=expected_version`.
    - Update: `$set` field + `updated_at`, `$inc version`.
    - Bila tidak ada yang cocok: baca ulang dalam session; dokumen tidak ada → `NotFound`, ada → `StateConflict`.
- Fixture conftest:
  - `ctx_a` / `ctx_b`: `Ctx(org_id=f"org-a-{hex}", actor=ActorRef(type="staff", id="u-a"))`, dan sejenisnya untuk B.
  - `probe`: `probe_spec(f"tst_probe_{hex}", estate_scoped=True)` di dalam `temp_spec`; koleksinya di-drop setelah tes.

- [ ] **Step 1: Tulis tes gagal**

```python
async def _ins(repo, **kw):
    return await tx.run_in_transaction(lambda s: repo.insert(ProbeModel(**kw), session=s))

async def test_scope_required(probe, ctx_a):
    with pytest.raises(errors.ScopeError): repo.scoped(probe, dataclasses.replace(ctx_a, org_id=""))
    with pytest.raises(errors.ScopeError): repo.scoped(probe, ctx_a)            # estate_scoped tanpa estate_id
    with pytest.raises(errors.UnknownCollection): repo.scoped("tidak_ada", ctx_a)

async def test_get_and_find_never_cross_org(probe, ctx_a, ctx_b):
    ra, rb = repo.scoped(probe, replace(ctx_a, estate_id="e1")), repo.scoped(probe, replace(ctx_b, estate_id="e1"))
    a = await _ins(ra, name="A"); await _ins(rb, name="B")
    assert await rb.get(a["id"]) is None
    assert [d["name"] for d in await ra.find({"org_id": ctx_b.org_id})] == []
    assert [d["name"] for d in await ra.find({"$or": [{"org_id": ctx_b.org_id}, {"name": {"$exists": True}}]})] == ["A"]

async def test_insert_fills_base_fields(probe, ctx_a):
    d = await _ins(repo.scoped(probe, replace(ctx_a, estate_id="e1")), name="X")
    assert uuid.UUID(d["id"]).version == 4 and d["version"] == 1 and d["org_id"] == ctx_a.org_id
    assert d["created_by"] == {"type": "staff", "id": "u-a"} and d["history"] == [] and "_id" not in d
    got = await repo.scoped(probe, replace(ctx_a, estate_id="e1")).get(d["id"])
    assert got["created_at"].tzinfo is not None

async def test_writes_require_transaction_and_model_type(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    with pytest.raises(errors.TxRequired): await r.insert(ProbeModel(name="n"), session=None)
    async with await collections.client().start_session() as s:
        with pytest.raises(errors.TxRequired): await r.insert(ProbeModel(name="n"), session=s)
    with pytest.raises(TypeError): await tx.run_in_transaction(lambda s: r.insert(OtherModel(), session=s))

async def test_patch_rules(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1")); d = await _ins(r, name="P")
    run = lambda f, v: tx.run_in_transaction(lambda s: r.patch(d["id"], f, expected_version=v, session=s))
    with pytest.raises(ValueError): await run({"status": "open"}, 1)
    with pytest.raises(ValueError): await run({"version": 5}, 1)
    assert (await run({"note": "ok"}, 1))["version"] == 2
    with pytest.raises(errors.StateConflict): await run({"note": "x"}, 1)
    with pytest.raises(errors.NotFound): await tx.run_in_transaction(lambda s: r.patch("nope", {"note": "x"}, expected_version=1, session=s))

async def test_duplicate_business_key(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1")); await _ins(r, name="dup")
    with pytest.raises(errors.Duplicate): await _ins(r, name="dup")

async def test_find_limit_bounds(probe, ctx_a):
    r = repo.scoped(probe, replace(ctx_a, estate_id="e1"))
    for bad in (0, 101):
        with pytest.raises(ValueError):
            await r.find(limit=bad)
```

Catatan: tes `test_duplicate_business_key` butuh indeks unik, yang baru tersedia lewat `install_all` di Task 8. Beri tanda `@pytest.mark.skip(reason="aktif di Task 8")` dan lepas di Task 8.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_repo.py -q`. Harapan: FAIL karena `ImportError: platform_data.repo`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → PASS (1 dilewati).
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/repo.py backend/tests_estate/conftest.py backend/tests_estate/test_pd_repo.py
git commit -m "feat(platform_data): TenantRepo — scope org/estate otomatis, tulis wajib transaksi, patch CAS"
```

---

### Task 7: `transitions`

**Files:**
- Create: `backend/platform_data/transitions.py`
- Test: `backend/tests_estate/test_pd_transitions.py`

**Interfaces:**
- Consumes: `TenantRepo` (Task 6), `specs.STATE_TRANSITIONS`, `schema.HistoryEntry`/`validate_fields`.
- Produces:
  ```python
  async def transition(repo: TenantRepo, id: str, *, field: str, from_states: Collection[str], to_state: str,
                       expected_version: int, reason: str | None = None,
                       set_fields: Mapping[str, Any] | None = None, session) -> dict
  ```
  1. `field != repo.spec.status_field` → `ValueError`.
  2. Untuk setiap `f` di `from_states`, `to_state` harus ∈ `transitions[f]`; bila tidak, `IllegalTransition`. Pemeriksaan ini terjadi sebelum menyentuh DB.
  3. `set_fields` divalidasi `validate_fields`.
  4. Wajib transaksi, sama seperti repo.
  5. Baca dokumen dalam session:
     - tidak ada → `NotFound`;
     - status ∉ `from_states` atau versi ≠ `expected_version` → `StateConflict`.
  6. `update_one` dengan filter scope ∧ `id` ∧ `{field: {"$in": [...]}}` ∧ `version`. Isinya:
     - `$set` berisi `{field: to_state, **set_fields, "updated_at": now}`;
     - `$inc: {"version": 1}`;
     - `$push: {"history": {"$each": [HistoryEntry(...)], "$slice": -20}}`.
  7. Bila `matched_count == 0` → `StateConflict`.
  8. Insert ke `pd_state_transitions` dalam session yang sama, berisi `collection`, `entity_id`, `field`, `from_state`, `to_state`, `version` baru, `actor=repo.ctx.actor`, `reason`, dan `at`.
  9. Kembalikan dokumen baru, tanpa `_id`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def test_legal_transition(probe_repo):
    d = await new_probe(probe_repo)
    out = await run_tx(lambda s: transitions.transition(probe_repo, d["id"], field="status", from_states=["draft"],
                                                         to_state="open", expected_version=1, reason="uji", session=s))
    assert out["status"] == "open" and out["version"] == 2 and out["history"][-1]["to_state"] == "open"
    log = await collections.raw(specs.STATE_TRANSITIONS).find_one({"entity_id": d["id"]}, {"_id": 0})
    assert log["from_state"] == "draft" and log["version"] == 2 and log["actor"]["id"] == "u-a"

async def test_illegal_transition_before_db(probe_repo):
    d = await new_probe(probe_repo)
    with pytest.raises(errors.IllegalTransition):
        await run_tx(lambda s: transitions.transition(probe_repo, d["id"], field="status", from_states=["open"],
                                                      to_state="draft", expected_version=1, session=s))
    assert await collections.raw(specs.STATE_TRANSITIONS).count_documents({"entity_id": d["id"]}) == 0

async def test_conflict_and_not_found(probe_repo):
    d = await new_probe(probe_repo)
    with pytest.raises(errors.StateConflict): await move(probe_repo, d["id"], "draft", "open", version=7)
    with pytest.raises(errors.NotFound): await move(probe_repo, "nope", "draft", "open", version=1)
    with pytest.raises(ValueError): await run_tx(lambda s: transitions.transition(probe_repo, d["id"], field="note",
        from_states=["draft"], to_state="open", expected_version=1, session=s))

async def test_concurrent_transitions_one_wins(probe_repo):
    d = await new_probe(probe_repo)
    res = await asyncio.gather(*[move(probe_repo, d["id"], "draft", "open", version=1) for _ in range(5)],
                               return_exceptions=True)
    assert sum(isinstance(r, dict) for r in res) == 1
    assert sum(isinstance(r, errors.StateConflict) for r in res) == 4

async def test_history_capped_at_20(probe_repo):
    d = await new_probe(probe_repo); v, state = 1, "draft"
    for n in range(25):
        nxt = "open" if state != "open" else "closed"
        v = (await move(probe_repo, d["id"], state, nxt, version=v))["version"]; state = nxt
    doc = await probe_repo.get(d["id"])
    assert len(doc["history"]) == 20 and doc["version"] == 26
    assert await collections.raw(specs.STATE_TRANSITIONS).count_documents({"entity_id": d["id"]}) == 25

async def test_set_fields_validated(probe_repo):
    d = await new_probe(probe_repo)
    for bad in ({"status": "x"}, {"amount": 1.5}):
        with pytest.raises(ValueError): await move(probe_repo, d["id"], "draft", "open", version=1, set_fields=bad)
```

- Helper berikut didefinisikan di berkas tes:
  - `move(...)` = `run_tx(lambda s: transitions.transition(..., session=s))`;
  - `new_probe(repo)` = insert `ProbeModel` dalam transaksi;
  - `run_tx` = `tx.run_in_transaction`.
- Fixture `probe_repo` (di conftest): `repo.scoped(probe, replace(ctx_a, estate_id="e1"))`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_transitions.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.** Pada uji konkurensi, konflik tulis di transaksi snapshot akan dicoba ulang oleh `with_transaction`. Percobaan ulang membaca status baru, lalu melempar `StateConflict`. Tidak perlu logika tambahan.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → 6 passed.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`. G4 mengizinkan `$set` status di `platform_data/transitions.py`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/transitions.py backend/tests_estate/test_pd_transitions.py backend/tests_estate/conftest.py
git commit -m "feat(platform_data): transisi status CAS + riwayat 20 + pd_state_transitions"
```

---

### Task 8: Pemasangan dan verifikasi skema, kesiapan, dan flag `estate.enabled`

**Files:**
- Create: `backend/platform_data/indexes.py`, `readiness.py`, `flags.py`
- Modify: `backend/platform_data/testing/specs.py` (`installed_spec`), `backend/tests_estate/conftest.py` (fixture `schema`, fixture autouse `_fresh_readiness`, dan `probe` kini memasang skema), `backend/tests_estate/test_pd_repo.py` (lepas skip duplikat)
- Create: `backend/tests_estate/helpers.py` (helper uji bersama, pola `tests_ai`/`tests_security`; diimpor `from helpers import ...`): `STAFF`, `SYSTEM`, `insert_outbox`, `insert_finding`. Task 10, 12, 13, 14, dan 17 menambah isinya.
- Test: `backend/tests_estate/test_pd_install.py`, `test_pd_readiness.py`, `test_pd_flags.py`

**Interfaces:**
- Consumes: `schema.*`, `registry.load_all`, `collections.*`, `tx.detect/available/run_in_transaction`, `specs.OUTBOX_EVENTS/DQ_FINDINGS/INSTANCE_FLAGS`.
- Produces:
  ```python
  # indexes.py
  @dataclass(frozen=True) class Problem: code: str; collection: str; detail: str
  async def install_all(specs: Iterable[CollectionSpec] | None = None) -> list[Problem]   # tidak pernah melempar
  async def verify(specs: Iterable[CollectionSpec] | None = None) -> list[Problem]
      # kode: install_failed, validator_missing, validator_mismatch, index_missing, index_mismatch
  # readiness.py
  @dataclass class Readiness: ready: bool; tx_available: bool; problems: list[Problem]; warnings: list[dict]
  async def check(*, force: bool = False) -> Readiness       # cache 5 detik
  def invalidate() -> None
  async def write_gate(org_id: str, *, require_enabled: bool = True) -> None   # R7
  async def read_gate(org_id: str) -> None                                     # EstateDisabled bila flag mati
  # flags.py
  async def get(org_id: str) -> dict                 # {"enabled": False, ...} bila belum ada dokumen
  async def is_enabled(org_id: str) -> bool
  async def enabled_orgs() -> list[str]
  async def enable(org_id: str, actor: ActorRef, *, session) -> dict     # cek readiness.check(force=True); wajib transaksi
  async def disable(org_id: str, actor: ActorRef) -> dict               # tanpa transaksi
  # testing/specs.py
  @asynccontextmanager async def installed_spec(spec) -> AsyncIterator[CollectionSpec]   # register + install_all([spec]) ... drop + unregister
  ```
- **`install_all`, untuk setiap spec:**
  - Koleksi belum ada: `database().create_collection(name, validator=validator(spec), validationLevel="strict", validationAction="error")`.
  - Koleksi sudah ada: `database().command({"collMod": name, "validator": ..., "validationLevel": "strict", "validationAction": "error"})`.
  - Lalu `raw(spec).create_index(list(keys), name=..., unique=..., [partialFilterExpression], [expireAfterSeconds])` untuk tiap indeks.
  - Galat per spec menjadi `Problem("install_failed", name, str(e))` dan dicatat dengan `logger.warning`.
- **`verify`:**
  - Opsi koleksi (`list_collections(filter={"name": n})`): `validator` harus sama dengan `validator(spec)`, dan level/action harus `strict`/`error`.
  - Indeks (`index_information()`) dicocokkan per nama: urutan key, `unique`, `partialFilterExpression`, dan `expireAfterSeconds`.
- **`check`:**
  - `tx_available = await tx.detect()`. Bila `False`, tambahkan masalah `Problem("replica_set_required", "-", ...)`.
  - Masalah lain diambil dari `verify(registry.load_all())`. `registry.load_all` dipanggil lewat atribut modul (`from platform_data import registry`), bukan diimpor namanya. Galat apa pun dari `load_all`/`verify` menjadi `Problem("check_failed", "-", str(e))`; `check` tidak pernah melempar.
  - Peringatan:
    - `{"code": "outbox_lag_seconds", "value": n}` bila event `pending` tertua lebih dari 60 detik;
    - `{"code": "outbox_dead", "value": n}` bila ada event `dead`;
    - `{"code": "dq_open", "value": n}` bila ada temuan berstatus `open`.
  - `ready = tx_available and not problems`.
- **`write_gate`:**
  - Bila tidak ada transaksi → `ReplicaSetRequired`.
  - Bila tidak siap → `EstateNotReady`.
  - Bila `require_enabled` dan flag mati → `EstateDisabled`.
- **`flags`:**
  - Dokumen `{id: org_id, org_id, estate: {...}, updated_at}`.
  - `enable` meng-upsert `estate.enabled=True`, `enabled_by`, dan `enabled_at` dalam session.
  - `disable` meng-upsert `enabled=False`, `disabled_by`, dan `disabled_at` tanpa session.
- Fixture `schema` (sesi): `problems = await indexes.install_all(registry.load_all()); assert problems == []`.
- Fixture autouse `_fresh_readiness` (fungsi, di `conftest.py`): `readiness.invalidate()` sebelum dan sesudah setiap tes, supaya hasil `check` yang di-cache 5 detik (merah dari `test_no_replica_set_is_red`, hijau dari tes rute) tidak bocor ke tes berikutnya.

- [ ] **Step 1: Tulis tes gagal**

```python
async def test_install_then_verify_clean(schema):
    assert await indexes.verify() == [] and await indexes.install_all() == []        # idempoten

async def test_validator_rejects_stray_field_and_wrong_type(schema):
    c = collections.raw(specs.MIGRATION_RUNS)
    ok = {"id": "m1", "org_id": "o", "name": "x", "outcome": "ok", "detail": None, "ran_at": bizdate.now_utc()}
    await c.insert_one(dict(ok))
    for bad in ({**ok, "id": "m2", "liar": 1}, {**ok, "id": "m3", "outcome": "maybe"}, {**ok, "id": "m4", "ran_at": "2027-01-01"}):
        with pytest.raises(pymongo.errors.WriteError) as e: await c.insert_one(bad)
        assert e.value.code == 121

async def test_unique_index_rejects_duplicate(schema):
    c = collections.raw(specs.DOC_COUNTERS); doc = {"org_id": "o", "scope": "S1", "doc_type": "bill_ipl", "year": 2027,
                                                    "value": 1, "updated_at": bizdate.now_utc()}
    await c.insert_one({**doc, "id": "c1"})
    with pytest.raises(pymongo.errors.DuplicateKeyError): await c.insert_one({**doc, "id": "c2"})

async def test_missing_index_and_validator_drift_detected(schema):
    await collections.raw(specs.DQ_FINDINGS).drop_index("ix_dq_open")
    await collections.database().command({"collMod": "pd_rate_counters", "validator": {}})
    codes = {(p.code, p.collection) for p in await indexes.verify()}
    assert ("index_missing", "pd_dq_findings") in codes and ("validator_mismatch", "pd_rate_counters") in codes
    assert await indexes.install_all() == [] and await indexes.verify() == []          # pulih

async def test_ready_red_on_missing_index_blocks_writes_only(schema):           # bukti F1 §12.3
    await flags.disable("org-r", SYSTEM)
    await collections.raw(specs.DQ_FINDINGS).drop_index("ix_dq_open"); readiness.invalidate()
    r = await readiness.check(force=True)
    assert r.ready is False and r.problems[0].code == "index_missing"
    with pytest.raises(errors.EstateNotReady): await readiness.write_gate("org-r")
    with pytest.raises(errors.EstateDisabled): await readiness.read_gate("org-r")
    await indexes.install_all(); readiness.invalidate()

async def test_no_replica_set_is_red(schema, monkeypatch):
    async def no(): return False
    monkeypatch.setattr(tx, "detect", no); readiness.invalidate()
    r = await readiness.check(force=True)
    assert not r.ready and {p.code for p in r.problems} == {"replica_set_required"}
    with pytest.raises(errors.ReplicaSetRequired): await readiness.write_gate("org-r")

async def test_warnings_do_not_block(schema):
    await insert_outbox(status="dead"); await insert_finding(status="open"); readiness.invalidate()
    r = await readiness.check(force=True)
    assert r.ready is True and {w["code"] for w in r.warnings} >= {"outbox_dead", "dq_open"}

async def test_flags_lifecycle(schema, monkeypatch):
    assert await flags.is_enabled("org-f") is False
    await tx.run_in_transaction(lambda s: flags.enable("org-f", STAFF, session=s))
    assert await flags.is_enabled("org-f") and "org-f" in await flags.enabled_orgs()
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    assert (await flags.disable("org-f", STAFF))["estate"]["enabled"] is False          # tanpa transaksi

async def test_enable_refused_when_not_ready(schema, monkeypatch):
    async def red(**_): return readiness.Readiness(False, True, [indexes.Problem("index_missing", "x", "")], [])
    monkeypatch.setattr(readiness, "check", red)
    with pytest.raises(errors.EstateNotReady):
        await tx.run_in_transaction(lambda s: flags.enable("org-g", STAFF, session=s))
```

- `backend/tests_estate/helpers.py`: `SYSTEM = ActorRef(type="system", id="uji")`, `STAFF = ActorRef(type="staff", id="u-a")`, serta `async def insert_outbox(*, status: str, org_id: str = "org-w", **over) -> dict` dan `async def insert_finding(*, status: str, org_id: str = "org-w", **over) -> dict` yang menulis dokumen sah ke koleksi spec. Tes mengimpornya dengan `from helpers import STAFF, SYSTEM, insert_outbox, insert_finding`.
- Selain itu, lepas `skip` pada `test_duplicate_business_key`, dan ubah fixture `probe` agar memakai `installed_spec`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_install.py tests_estate/test_pd_readiness.py tests_estate/test_pd_flags.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q` → semua passed.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/indexes.py backend/platform_data/readiness.py backend/platform_data/flags.py backend/platform_data/testing/specs.py \
  backend/tests_estate/helpers.py backend/tests_estate
git commit -m "feat(platform_data): pasang/verifikasi validator+indeks, kesiapan estate, flag estate.enabled"
```

---

### Task 9: Idempotensi dan batas laju

**Files:**
- Create: `backend/platform_data/idempotency.py`, `backend/platform_data/rate.py`
- Test: `backend/tests_estate/test_pd_idempotency.py`, `backend/tests_estate/test_pd_rate.py`

**Interfaces:**
- Consumes: `specs.IDEMPOTENCY_KEYS/RATE_COUNTERS`, `tx`, `failpoints.hit`, `errors`.
- Produces:
  ```python
  # idempotency.py
  KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{8,128}$"); LEASE_SECONDS = 60
  def body_hash(body: bytes) -> str     # sha256 hex dari JSON kanonik (sort_keys, separators=(",", ":")); bukan JSON -> sha256 byte mentah
  @dataclass(frozen=True) class Begun: record_id: str | None; replay: tuple[int, dict] | None
  async def begin(*, org_id: str, actor_key: str, route: str, key: str | None, body_hash: str) -> Begun
  async def complete(session, record_id: str, status_code: int, body: dict) -> None   # di dalam transaksi bisnis
  async def abandon(record_id: str) -> None                                          # hapus catatan in_progress
  async def execute(*, org_id: str, actor_key: str, route: str, key: str | None, body_hash: str,
                    fn: Callable[[AsyncIOMotorClientSession], Awaitable[tuple[int, dict]]]) -> tuple[int, dict, bool]
      # (status, body, diputar_ulang)
  # rate.py
  async def hit(org_id: str, bucket: str, *, limit: int, window_seconds: int) -> int   # > limit -> RateLimited
  ```
- **`begin`:**
  - Kunci kosong atau tidak cocok `KEY_RE` → `IdempotencyKeyRequired`.
  - Insert `{status: "in_progress", lease_until: now + 60 s, ...}`.
  - Bila kena `DuplicateKeyError`, baca catatan yang ada:
    - hash body berbeda → `IdempotencyKeyReused`;
    - sudah `completed` → `Begun(None, (status, body))`;
    - masih `in_progress` dengan lease aktif → `RequestInProgress`;
    - lease kedaluwarsa → ambil alih dengan `find_one_and_update({id, status: in_progress, lease_until < now}, {$set: lease_until: now + 60})`; bila kalah → `RequestInProgress`.
- **`execute`:**
  - `begin`; bila ada replay, kembalikan `(…, True)`.
  - Bila tidak, `run_in_transaction(cb)`, dengan `cb` = `r = await fn(s)`, lalu `complete(s, id, *r)`, lalu `failpoints.hit("idempotency.after_complete")`, lalu `return r`.
  - Exception apa pun → `abandon(id)`, lalu lempar ulang.
- **`rate.hit`:**
  - Jendela tetap: `window_start = floor(now / window) * window`, dalam UTC.
  - `find_one_and_update` dengan upsert: `$inc count`, `$setOnInsert {id, org_id, bucket, window_start, expires_at: window_start + window + 60 s}`, `ReturnDocument.AFTER`.
  - Bila kena `DuplicateKeyError` (balapan upsert), ulangi sekali.

- [ ] **Step 1: Tulis tes gagal**

```python
async def run(key="k" * 16, body=b'{"a":1}', fn=None, route="r1"):
    return await idempotency.execute(org_id="o", actor_key="staff:u", route=route, key=key,
                                     body_hash=idempotency.body_hash(body), fn=fn or effect)

async def test_missing_or_bad_key_428(schema):
    for k in (None, "", "short", "x" * 129, "bad key!"):
        with pytest.raises(errors.IdempotencyKeyRequired) as e: await run(key=k)
        assert e.value.status == 428

async def test_executes_once_and_replays(schema):
    first = await run(key="replay-key-01"); again = await run(key="replay-key-01")
    assert again[2] is True and again[:2] == first[:2] and await effects() == 1
    assert idempotency.body_hash(b'{"b":2,"a":1}') == idempotency.body_hash(b'{"a":1,"b":2}')

async def test_different_body_422(schema):
    await run(key="reuse-key-001")
    with pytest.raises(errors.IdempotencyKeyReused): await run(key="reuse-key-001", body=b'{"a":2}')

async def test_in_progress_then_expired_lease(schema):
    b = await idempotency.begin(org_id="o", actor_key="staff:u", route="r1", key="lease-key-01", body_hash="h")
    with pytest.raises(errors.RequestInProgress):
        await idempotency.execute(org_id="o", actor_key="staff:u", route="r1", key="lease-key-01", body_hash="h", fn=effect)
    await collections.raw(specs.IDEMPOTENCY_KEYS).update_one({"id": b.record_id},
        {"$set": {"lease_until": bizdate.now_utc() - timedelta(seconds=1)}})
    assert (await idempotency.execute(org_id="o", actor_key="staff:u", route="r1", key="lease-key-01",
                                      body_hash="h", fn=effect))[2] is False

async def test_failure_abandons_so_retry_runs(schema):
    async def boom(s): raise ValueError("x")
    with pytest.raises(ValueError): await run(key="abandon-key1", fn=boom)
    assert (await run(key="abandon-key1"))[2] is False

async def test_completion_is_inside_business_transaction(schema):
    with failpoint("idempotency.after_complete"), pytest.raises(errors.FailpointError):
        await run(key="atomic-key-01")
    assert await effects() == 0
    assert await collections.raw(specs.IDEMPOTENCY_KEYS).count_documents({"key": "atomic-key-01"}) == 0

async def test_concurrent_same_key_single_effect(schema):
    res = await asyncio.gather(*[run(key="race-key-0001") for _ in range(5)], return_exceptions=True)
    assert await effects() == 1
    assert all(isinstance(r, (tuple, errors.RequestInProgress)) for r in res)

async def test_rate_limit(schema):
    for _ in range(3): await rate.hit("o", "sos:hh1", limit=3, window_seconds=60)
    with pytest.raises(errors.RateLimited): await rate.hit("o", "sos:hh1", limit=3, window_seconds=60)
    res = await asyncio.gather(*[rate.hit("o", "b2", limit=100, window_seconds=60) for _ in range(10)])
    assert sorted(res) == list(range(1, 11))
```

- `effect(s)` menambah satu dokumen ke koleksi uji mentah `pd_idem_probe` dalam session, lalu mengembalikan `(200, {"ok": True})`.
- `effects()` menghitung jumlah dokumen di koleksi itu dan mengosongkannya lewat fixture autouse.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_idempotency.py tests_estate/test_pd_rate.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → PASS.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/idempotency.py backend/platform_data/rate.py backend/tests_estate/test_pd_idempotency.py backend/tests_estate/test_pd_rate.py
git commit -m "feat(platform_data): Idempotency-Key (replay, 409 berjalan, 422 body beda, selesai di transaksi) dan batas laju Mongo"
```

---

### Task 10: Outbox dan dispatcher

**Files:**
- Create: `backend/platform_data/outbox.py`
- Modify: `backend/tests_estate/helpers.py` (tambah `insert_dead_event`, `was_processed`; dipakai juga oleh Task 11)
- Test: `backend/tests_estate/test_pd_outbox.py`

**Interfaces:**
- Consumes: `specs.OUTBOX_EVENTS/EVENT_CONSUMPTIONS`, `tx.run_in_transaction/on_commit`, `readiness`, `flags`.
- Produces:
  ```python
  MAX_ATTEMPTS = 10; LEASE_SECONDS = 30; BASE_BACKOFF = 5; MAX_BACKOFF = 3600
  Handler = Callable[[dict, AsyncIOMotorClientSession], Awaitable[None]]
  def handler(topic: str, name: str) -> Callable[[Handler], Handler]       # (topic, name) ganda -> ValueError
  def unregister_handler(topic: str, name: str) -> None                    # untuk tes
  async def publish(session, *, org_id: str, topic: str, aggregate: Mapping[str, str], payload: Mapping[str, Any],
                    dedup_key: str, available_at: datetime | None = None) -> bool   # True bila event baru
  def backoff_seconds(attempts: int) -> int                                # min(5 * 2**(attempts-1), 3600)
  async def dispatch_once(*, org_ids: Collection[str] | None = None, limit: int = 50) -> int
  async def retry_dead(org_id: str, event_id: str) -> bool
  async def stats(org_id: str | None = None) -> dict   # {"pending": n, "dead": n, "oldest_pending_age_seconds": float | None}
  def set_waker(fn: Callable[[], None] | None) -> None
  def wake() -> None
  ```
- **`publish`:**
  - Wajib session yang sedang bertransaksi (`TxRequired`).
  - `update_one({"dedup_key": k}, {"$setOnInsert": {...status "pending", attempts 0, available_at now|nilai...}}, upsert=True, session=s)`. Upsert dipakai karena galat duplikat di dalam transaksi akan membatalkan transaksi.
  - `tx.on_commit(session, wake)`.
- **Klaim:**
  - `find_one_and_update({status: "pending", available_at ≤ now, $or: [{lease_until: None}, {lease_until < now}], [org_id $in]}, {$set: {lease_until: now + 30 s, updated_at}, $inc: {attempts: 1}}, sort available_at, AFTER)`.
  - Ulangi sampai `limit` event atau tidak ada lagi yang bisa diklaim.
- **Per handler topik:**
  - `run_in_transaction`: bila sudah ada dokumen `pd_event_consumptions {org_id, event_id, handler}`, lewati.
  - Bila belum, `await h(event, s)`, lalu insert catatan konsumsi.
- **Hasil per event:**
  - Semua handler sukses (atau topik tanpa handler) → `status done`, `done_at`, `lease_until None`.
  - Ada yang gagal dan `attempts ≥ MAX_ATTEMPTS` → `dead`, `last_error[:2000]`.
  - Ada yang gagal dan masih di bawah batas → tetap `pending`, `available_at = now + backoff_seconds(attempts)`, `lease_until None`, `last_error`.
- **`retry_dead`:** `dead → pending`, `attempts 0`, `available_at now`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def pub(dedup, topic="t.test", s=None):
    return await tx.run_in_transaction(lambda s: outbox.publish(s, org_id="org-o", topic=topic,
        aggregate={"type": "probe", "id": "p1"}, payload={"n": 1}, dedup_key=dedup))

async def test_publish_requires_tx_and_dedups(schema):
    with pytest.raises(errors.TxRequired):
        await outbox.publish(None, org_id="o", topic="t", aggregate={"type": "x", "id": "1"}, payload={}, dedup_key="d0")
    assert await pub("d1") is True and await pub("d1") is False
    assert await collections.raw(specs.OUTBOX_EVENTS).count_documents({"dedup_key": "d1"}) == 1

async def test_publish_rolls_back_with_tx(schema):
    async def fn(s):
        await outbox.publish(s, org_id="o", topic="t", aggregate={"type": "x", "id": "1"}, payload={}, dedup_key="d-rb")
        raise ValueError
    with pytest.raises(ValueError): await tx.run_in_transaction(fn)
    assert await collections.raw(specs.OUTBOX_EVENTS).count_documents({"dedup_key": "d-rb"}) == 0

async def test_dispatch_and_redelivery_effect_once(schema, counting_handlers):      # handler h1 menambah penghitung di session
    await pub("d2", topic="t.count"); assert await outbox.dispatch_once() >= 1
    ev = await collections.raw(specs.OUTBOX_EVENTS).find_one({"dedup_key": "d2"})
    assert ev["status"] == "done" and await counter("h1") == 1
    await collections.raw(specs.OUTBOX_EVENTS).update_one({"id": ev["id"]}, {"$set": {"status": "pending", "lease_until": None}})
    await outbox.dispatch_once(); assert await counter("h1") == 1

async def test_concurrent_dispatch_effect_once(schema, counting_handlers):         # Review Focus 5
    await pub("d3", topic="t.count")
    await asyncio.gather(*[outbox.dispatch_once() for _ in range(5)])
    assert await counter("h1") == 1 and await counter("h2") == 1

def test_backoff_schedule():
    assert [outbox.backoff_seconds(n) for n in (1, 2, 3, 4, 10, 11, 20)] == [5, 10, 20, 40, 2560, 3600, 3600]

async def test_failure_backoff_then_dead(schema, failing_handler):
    await pub("d4", topic="t.fail")
    for n in range(1, 11):
        await make_due("d4"); await outbox.dispatch_once()
        ev = await collections.raw(specs.OUTBOX_EVENTS).find_one({"dedup_key": "d4"})
        assert ev["attempts"] == n
    assert ev["status"] == "dead" and "gagal" in ev["last_error"]
    assert await outbox.retry_dead("org-o", ev["id"]) is True

async def test_dead_event_does_not_block_routes(schema, failing_handler):          # Review Focus 5
    await insert_dead_event("org-o"); readiness.invalidate()
    await tx.run_in_transaction(lambda s: flags.enable("org-o", STAFF, session=s))
    assert (await readiness.check(force=True)).ready is True
    await readiness.write_gate("org-o")                                            # tidak melempar
    assert await pub("d5", topic="t.count") is True and await outbox.dispatch_once() >= 1

async def test_wake_after_commit_only(schema, monkeypatch):
    calls = []; outbox.set_waker(lambda: calls.append(1))
    await pub("d6")
    with pytest.raises(ValueError):
        await tx.run_in_transaction(lambda s: _pub_then_fail(s, "d7"))
    assert calls == [1]; outbox.set_waker(None)

async def test_active_lease_not_reclaimed(schema):
    await pub("d8"); await collections.raw(specs.OUTBOX_EVENTS).update_one({"dedup_key": "d8"},
        {"$set": {"lease_until": bizdate.now_utc() + timedelta(seconds=30)}})
    assert await outbox.dispatch_once(org_ids=["org-o"]) == 0 or not await was_processed("d8")
```

- Fixture `counting_handlers` mendaftarkan `@outbox.handler("t.count", "h1")` dan `"h2"`. Tiap handler menaikkan `{name: counter}` di koleksi uji `pd_outbox_probe` lewat session. Fixture melepas pendaftarannya setelah tes.
- Fixture `failing_handler` mendaftarkan `t.fail` yang melempar `RuntimeError("handler gagal")`.
- `make_due(dedup)` mengisi `available_at = now`.
- `_pub_then_fail` memanggil publish lalu `raise ValueError`.
- Di `backend/tests_estate/helpers.py` (bukan di berkas tes, karena Task 11 memakainya): `async def insert_dead_event(org_id: str) -> dict` menulis event `pd_outbox_events` sah berstatus `dead`; `async def was_processed(dedup_key: str) -> bool` bernilai `True` bila event itu `done` atau punya catatan di `pd_event_consumptions`. Impor: `from helpers import STAFF, insert_dead_event, was_processed`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_outbox.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**
  - `wake()` memanggil waker di dalam `try`; galatnya dicatat.
  - Pada uji konkurensi, insert `pd_event_consumptions` ganda dari dispatcher lain menghasilkan `DuplicateKeyError`, yang membatalkan transaksi handler itu. Akibatnya efek handler tetap satu, dan event itu dihitung sukses karena konsumsinya sudah ada.
  - `DuplicateKeyError` pada konsumsi diperlakukan sebagai sukses, bukan kegagalan.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → PASS.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/outbox.py backend/tests_estate/test_pd_outbox.py backend/tests_estate/helpers.py
git commit -m "feat(platform_data): outbox transaksional, dispatcher lease+backoff+dead-letter, konsumsi sekali-efek"
```

---

### Task 11: Penomoran, invarian, catatan migrasi, dan CLI cek T0

**Files:**
- Create: `backend/platform_data/numbering.py`, `invariants.py`, `migrations.py`, `t0_check.py`
- Test: `backend/tests_estate/test_pd_numbering.py`, `test_pd_invariants.py`, `test_pd_migrations.py`

**Interfaces:**
- Produces:
  ```python
  # numbering.py
  DOC_PREFIX = {"bill_ipl": "TGH-IPL", "receipt_ipl": "KWT-IPL", "credit_note_ipl": "NK-IPL", "expense": "KAS", "refund": "RF"}
  SCOPE_RE = re.compile(r"^[A-Z0-9-]{2,16}$")
  async def next_number(session, *, org_id: str, scope: str, doc_type: str, business_date: str) -> str
      # f"{DOC_PREFIX[doc_type]}/{scope}/{YYYY}/{n:06d}"; doc_type/scope/tanggal salah -> ValueError; wajib transaksi
  # invariants.py
  @dataclass(frozen=True)
  class Finding: check: str; severity: Literal["critical", "warning"]; entity_type: str; entity_id: str; detail: str
  def register_check(code: str) -> Callable[[Check], Check]        # Check = Callable[[str], Awaitable[list[Finding]]]
  def unregister_check(code: str) -> None
  async def run(org_id: str, codes: Collection[str] | None = None) -> dict   # {"checked": [...], "open": n, "new": n, "resolved": n}
  # PD-01 terdaftar di modul ini: satu temuan "warning" per event outbox `dead` milik org (entity_type "outbox_event")
  # migrations.py
  async def record_run(org_id: str, name: str, outcome: Literal["ok", "failed"], detail: str | None = None) -> None
  async def tx_probe() -> bool        # insert pd_migration_runs di transaksi lalu batalkan; True bila transaksi jalan dan tak bersisa
  # t0_check.py — `cd backend && python -m platform_data.t0_check`
  #   cetak JSON {"replica_set": bool, "tx_probe": bool}; catat record_run(os.environ.get("DEFAULT_ORG_ID", "org-sipro"),
  #   "t0_check", ok|failed); exit 0 bila keduanya True, selain itu 1
  ```
- `next_number`:
  - `find_one_and_update({org_id, scope, doc_type, year}, {$inc: {value: 1}, $set: {updated_at}, $setOnInsert: {id}}, upsert=True, AFTER, session=s)`.
  - Balapan upsert di dalam transaksi menjadi konflik tulis yang dicoba ulang oleh `with_transaction`.
- `run`:
  - Temuan saat ini di-upsert berdasarkan `(org_id, check, entity_key=f"{type}:{id}")`: `status open`, `last_seen_at now`, dan `$setOnInsert first_seen_at`, `id`.
  - Temuan `open` milik pemeriksa yang sama yang tidak muncul lagi diubah menjadi `resolved` dengan `resolved_at`.
  - Bila pemeriksa sendiri galat, hasilnya menjadi `Finding(code, "warning", "check", code, "pemeriksa gagal: <galat>")`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def num(date="2027-03-05", scope="KWS1", doc="bill_ipl"):
    return await tx.run_in_transaction(lambda s: numbering.next_number(s, org_id="o", scope=scope, doc_type=doc, business_date=date))

async def test_numbering_format_and_year_reset(schema):
    assert await num() == "TGH-IPL/KWS1/2027/000001" and await num() == "TGH-IPL/KWS1/2027/000002"
    assert await num(date="2028-01-01") == "TGH-IPL/KWS1/2028/000001"
    assert (await num(doc="receipt_ipl")).startswith("KWT-IPL/KWS1/2027/")
    for bad in (dict(doc="x"), dict(scope="kecil"), dict(date="2027-3-5")):
        with pytest.raises(ValueError): await num(**bad)

async def test_numbering_gapless_on_abort(schema):
    async def fn(s):
        await numbering.next_number(s, org_id="o", scope="GAP", doc_type="refund", business_date="2027-01-01"); raise ValueError
    with pytest.raises(ValueError): await tx.run_in_transaction(fn)
    assert await num(scope="GAP", doc="refund", date="2027-01-01") == "RF/GAP/2027/000001"

async def test_concurrent_numbers_unique_no_gaps(schema):
    res = await asyncio.gather(*[num(scope="CONC") for _ in range(10)])
    assert sorted(int(r.rsplit("/", 1)[1]) for r in res) == list(range(1, 11))

async def test_invariants_upsert_and_resolve(schema):
    found = [Finding("T-01", "warning", "x", "1", "rusak")]
    invariants.register_check("T-01")(lambda org: _ret(found))
    assert (await invariants.run("o", ["T-01"]))["new"] == 1
    found.clear(); assert (await invariants.run("o", ["T-01"]))["resolved"] == 1
    doc = await collections.raw(specs.DQ_FINDINGS).find_one({"check": "T-01"})
    assert doc["status"] == "resolved" and doc["resolved_at"] is not None
    invariants.unregister_check("T-01")

async def test_pd01_reports_dead_events(schema):
    await insert_dead_event("org-dq")
    out = await invariants.run("org-dq", ["PD-01"])
    assert out["open"] >= 1

async def test_tx_probe_and_cli(schema):
    assert await migrations.tx_probe() is True
    assert await collections.raw(specs.MIGRATION_RUNS).count_documents({"name": "t0_tx_probe"}) == 0
    p = subprocess.run([sys.executable, "-m", "platform_data.t0_check"], cwd=BACKEND, capture_output=True, text=True,
                       env={**os.environ})
    assert p.returncode == 0 and json.loads(p.stdout) == {"replica_set": True, "tx_probe": True}
```

`insert_dead_event` diimpor dari `backend/tests_estate/helpers.py` (Task 10): `from helpers import insert_dead_event`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_numbering.py tests_estate/test_pd_invariants.py tests_estate/test_pd_migrations.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → PASS.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add backend/platform_data/numbering.py backend/platform_data/invariants.py backend/platform_data/migrations.py backend/platform_data/t0_check.py backend/tests_estate
git commit -m "feat(platform_data): nomor dokumen tanpa celah, pemeriksa invarian -> pd_dq_findings, cek T0"
```

---

### Task 12: Kerangka `estate`, `public_api`, hook `server.py` (#1), job, dan `/api/estate/ready`

**Files:**
- Create: `backend/estate/__init__.py` (docstring saja), `public_api.py`, `jobs.py`, `spec_modules.py`
- Create: `backend/estate/api/__init__.py` (`ROUTERS`), `api/errors.py`, `api/deps.py`, `api/ready_v1.py`
- Create: `backend/estate/adapters/__init__.py`, `adapters/staff_auth.py`, `adapters/ALLOWLIST`
- Modify: `backend/server.py` (tiga titik di bawah)
- Modify: `backend/tests_estate/conftest.py` (fixture `app`, `client`, `login`, mengikuti `backend/tests_security/conftest.py`, **tanpa** fixture `auth`; `app` menjeda job estate; impor `estate.public_api` di tingkat modul setelah env diisi)
- Modify: `backend/tests_estate/helpers.py` (tambah fungsi biasa `auth(token)` dan `key()`)
- Test: `backend/tests_estate/test_estate_boot.py`

**Interfaces:**
- Consumes: `readiness`, `flags`, `indexes`, `registry`, `tx`, `outbox`, `invariants`, `idempotency`, `errors`, `repo.Ctx`, `schema.ActorRef`.
- Produces:
  ```python
  # public_api.py
  ROUTE_PREFIXES = ("/api/estate", "/api/resident/v1", "/api/guard/v1", "/api/manager/v1", "/api/partner/v1")
  def register(app: FastAPI) -> None              # include estate.api.ROUTERS + errors.install(app); galat dicatat
  async def startup() -> None                     # tx.detect(); indexes.install_all(registry.load_all()); readiness.invalidate()
  def register_jobs(scheduler) -> None            # jobs.register(scheduler)
  async def ready() -> dict                       # {"ready", "problems": [{"code"}], "warnings": [{"code", "value"}]}
      # galat apa pun -> {"ready": False, "problems": [{"code": "check_failed"}], "warnings": []}
  def owned_collections() -> frozenset[str]       # nama semua spec di registry.load_all(); galat -> frozenset()
  # saat modul ini diimpor: importlib.import_module(m) untuk tiap m di estate.spec_modules.SPEC_MODULES
  #   (mendaftarkan spec estate ke registry); galat impor dicatat, tidak dilempar
  # spec_modules.py — hanya literal, tanpa impor (dibaca AST oleh common.spec_modules di gerbang)
  SPEC_MODULES: tuple[str, ...] = ()              # Task 13 mengisi ("estate.identity.models",)
  async def is_referenced(kind: str, id: str) -> bool            # galat/kind asing -> True
  async def referenced_ids(kind: str, org_id: str) -> set[str] | None   # galat -> None
  # api/errors.py
  def problem_response(err: PDError) -> JSONResponse    # media_type "application/problem+json"
  def install(app: FastAPI) -> None                      # app.add_exception_handler(PDError, ...)
  # adapters/staff_auth.py
  @dataclass(frozen=True)
  class StaffUser: user_id: str; org_id: str; roles: frozenset[str]; raw: Mapping[str, Any] = field(repr=False, compare=False)
  async def current_staff(request: Request) -> StaffUser          # security.get_current_user
  def has_org_role(user: StaffUser, role: Literal["owner", "admin"]) -> bool   # R4
  async def audit(user: StaffUser, action: str, resource: str, entity_id: str | None = None, meta: dict | None = None) -> None
  # api/deps.py
  def ctx_of(user: StaffUser) -> Ctx               # Ctx(org_id=user.org_id, actor=ActorRef(type="staff", id=user.user_id))
  async def require_org_owner(user: StaffUser = Depends(current_staff)) -> StaffUser       # Forbidden
  def gate(*, write: bool, require_enabled: bool = True) -> Callable                     # dependensi -> readiness.*_gate
  @dataclass(frozen=True) class IdemRequest: org_id: str; actor_key: str; route: str; key: str | None; body_hash: str
  def require_idempotency(route: str) -> Callable   # dependensi -> IdemRequest; fungsi hasil diberi atribut _pd_idempotency = True
  # jobs.py
  JOB_IDS = ("estate_outbox_dispatch", "estate_outbox_alerts", "estate_invariants_nightly")
  def register(scheduler) -> list[str]
  async def outbox_dispatch_job() -> None      # return bila not tx.available() atau tidak ada org aktif
  async def outbox_alerts_job() -> None        # per org aktif: invariants.run(org, ["PD-01"]); log peringatan lag > 60 s
  async def invariants_nightly_job() -> None   # per org aktif: invariants.run(org)
  ```
- **`referenced_ids`:** untuk setiap spec yang `legacy_refs`-nya memuat `kind`, hitung `set(await raw(spec).distinct(field, {"org_id": org_id}))` lalu gabungkan semuanya. Koleksi yang belum ada menghasilkan himpunan kosong.
- **`is_referenced`:** `find_one({field: id})` pada spec yang sama (lintas org, karena id legacy unik).
- **Job:**

  | Id | Jenis | Jadwal |
  |---|---|---|
  | `estate_outbox_dispatch` | interval | `seconds=2` |
  | `estate_outbox_alerts` | interval | `seconds=60` |
  | `estate_invariants_nightly` | cron | `hour=19, minute=30` (UTC) |

  - Semua job memakai `max_instances=1, coalesce=True`.
  - Waker: `outbox.set_waker(lambda: scheduler.modify_job("estate_outbox_dispatch", next_run_time=datetime.now(timezone.utc)))`.
- **Fixture uji (`tests_estate/conftest.py`):**
  - `app` (sesi): seperti `tests_security`, lalu **setelah masuk lifespan** `for j in jobs.JOB_IDS: engine._scheduler.pause_job(j)` dan `outbox.set_waker(None)`. Dengan begitu job 2 detik tidak berlomba dengan uji outbox/flag; tes yang butuh job memanggil `jobs.*_job()` langsung. `get_job` tetap mengembalikan job yang dijeda.
  - `client` dan `login` mengikuti `tests_security`. Tidak ada fixture `auth`.
  - `backend/tests_estate/helpers.py` menambah fungsi biasa `def auth(token: str) -> dict` (`{"Authorization": f"Bearer {token}"}`, sama dengan `tests_security`) dan `def key() -> str` (`secrets.token_urlsafe(16)`). Tes memakai `from helpers import auth, key`.
  - `conftest.py` mengimpor `estate.public_api` di tingkat modul (setelah env diisi), supaya `registry.load_all()` di semua tes memuat spec estate.
- **`ready_v1.router`:**
  - `APIRouter(prefix="/api/estate", tags=["estate"])`.
  - `GET /ready` memakai `openapi_extra={"x-authz": "public", "x-money": False}`.
  - Status 200 bila `ready`, selain itu 503. Body = `public_api.ready()`.
- **`ALLOWLIST` awal:**

  ```
  # Modul dan koleksi legacy yang boleh disentuh adapter (G19). Ubah hanya lewat ADR + ulasan penjaga data.
  module security
  module rbac
  ```
- **`server.py`** — tiga blok, masing-masing `try: … except Exception: logger.exception("estate: <langkah> gagal — legacy tetap berjalan")`:
  1. Sesudah `app.include_router(api)` (`:601`): `from estate import public_api as estate_public_api; estate_public_api.register(app)`.
  2. Di lifespan, sesudah blok prune (`:221-226`): `await estate_public_api.startup()`, dengan impor di dalam `try`.
  3. `:424`: ganti `start_scheduler()` menjadi `sched = start_scheduler()`, lalu `estate_public_api.register_jobs(sched)` di dalam `try`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def test_ready_route_and_health(client):
    r = await client.get("/api/estate/ready")
    assert r.status_code == 200 and r.json()["ready"] is True and "problems" in r.json()
    assert (await client.get("/api/health")).status_code == 200

async def test_ready_route_503_hides_names(client, monkeypatch):
    async def red(**_): return readiness.Readiness(False, True, [indexes.Problem("index_missing", "estates", "x")], [])
    monkeypatch.setattr(readiness, "check", red)
    r = await client.get("/api/estate/ready")
    assert r.status_code == 503 and r.json()["problems"] == [{"code": "index_missing"}] and "estates" not in r.text

async def test_estate_jobs_registered(app):
    import engine
    assert all(engine._scheduler.get_job(j) is not None for j in jobs.JOB_IDS)

def test_problem_response_shape():
    r = errors_api.problem_response(errors.EstateDisabled())
    body = json.loads(r.body)
    assert r.status_code == 503 and r.media_type == "application/problem+json"
    assert body == {"type": "urn:estora:problem:estate_disabled", "title": errors.EstateDisabled.message,
                    "status": 503, "code": "estate_disabled", "detail": errors.EstateDisabled.message}

async def test_public_api_never_raises(monkeypatch):
    def boom(*a, **k): raise RuntimeError("rusak")
    monkeypatch.setattr(registry, "load_all", boom); monkeypatch.setattr(indexes, "install_all", boom)
    await public_api.startup()                                       # tidak melempar
    assert public_api.owned_collections() == frozenset()
    assert await public_api.is_referenced("project", "p1") is True   # gagal-tertutup
    assert await public_api.referenced_ids("project", "o") is None
    assert (await public_api.ready())["ready"] is False

def test_register_survives_bad_router(monkeypatch):
    monkeypatch.setattr(estate_api, "ROUTERS", [object()])
    public_api.register(FastAPI())                                   # tidak melempar

def test_server_hooks_are_guarded():
    tree = ast.parse((BACKEND / "server.py").read_text())
    guarded = [n for n in ast.walk(tree) if isinstance(n, ast.Try) and "estate_public_api" in ast.unparse(n)]
    names = {c for t in guarded for c in ("register(app)", "startup()", "register_jobs(") if c in ast.unparse(t.body)}
    assert names == {"register(app)", "startup()", "register_jobs("}
    assert all(any(isinstance(h.type, ast.Name) and h.type.id == "Exception" for h in t.handlers) for t in guarded)

async def test_jobs_noop_when_disabled(app):
    await jobs.outbox_dispatch_job(); await jobs.outbox_alerts_job()        # tanpa org aktif: kembali tanpa galat
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_estate_boot.py -q`. Harapan: FAIL karena `ModuleNotFoundError: estate`.

- [ ] **Step 3: Implementasi sesuai Interfaces, termasuk tiga blok di `server.py`.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q` → semua passed.
  - `MONGO_URL="$SA_URL" python -m pytest tests_security -q` → 133 passed.
  - `MONGO_URL="$SA_URL" python -m pytest tests_ai -q` → 136 passed.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`. G3 sekarang melihat impor di `server.py`, yang termasuk `ALLOWED_IMPORTERS`.

- [ ] **Step 5: Commit**

```bash
git add backend/estate backend/server.py backend/tests_estate/helpers.py backend/tests_estate
git commit -m "feat(estate): public_api, /api/estate/ready, job outbox/invarian, hook server.py terjaga try (perubahan #1)"
```

---

### Task 13: Contoh koleksi `estates`, rute manager, world uji, G10, dan G9

**Files:**
- Create: `backend/estate/identity/__init__.py`, `models.py`, `service.py`, `queries.py`, `design_card.md`
- Create: `backend/estate/adapters/units.py`; Modify: `backend/estate/adapters/ALLOWLIST` (tambah `module db`, `collection projects`)
- Create: `backend/estate/api/manager_v1.py`; Modify: `backend/estate/api/__init__.py` (`ROUTERS`)
- Modify: `backend/estate/spec_modules.py` (`SPEC_MODULES = ("estate.identity.models",)`). `backend/platform_data/registry.py` **tidak** diubah: `platform_data` tidak pernah bergantung pada `estate` (§5.2).
- Create: `backend/platform_data/testing/route_walker.py`, `backend/platform_data/testing/contracts.py`
- Create: `backend/tests_estate/estate_world.py`; Modify: `backend/tests_estate/conftest.py` (fixture `world`)
- Modify: `backend/tests_estate/helpers.py` (tambah `enable(org)`)
- Test: `backend/tests_estate/test_estate_manager.py`, `test_g10_cross_tenant.py`, `test_g09_money_idempotency.py`
- Modify: `quality/schema-snapshot.json`

**Interfaces:**
- Produces:
  ```python
  # identity/models.py
  class EscalationContact(BaseModel): id: str; name: str (1..80); phone_e164: str (pattern r"^\+62[0-9]{8,13}$")
      kind: Literal["on_call_manager", "estate_emergency"]; user_id: str | None = None; order: int (0..99)
  class EstateSettings(BaseModel): due_day: int = Field(10, ge=1, le=28)
  class Estate(BaseModel):
      project_id: str (min 1); code: str (pattern r"^[A-Z0-9-]{2,16}$"); name: str (1..120)
      kind: Literal["perumahan", "apartemen", "campuran"]
      timezone: Literal["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura"] = "Asia/Jakarta"
      status: Literal["setup", "active", "archived"] = "setup"
      go_live_period: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
      escalation_contacts: list[EscalationContact] = Field(default_factory=list, max_length=10)
      settings: EstateSettings = Field(default_factory=EstateSettings)
  ESTATES = register(CollectionSpec(name="estates", model=Estate, owner="estate.identity.service",
      status_field="status", transitions={"setup": frozenset({"active"}), "active": frozenset({"archived"})},
      patchable=frozenset({"name", "kind", "timezone", "go_live_period", "escalation_contacts", "settings"}),
      indexes=(IndexSpec("uq_estates_code", (("org_id", 1), ("code", 1)), unique=True, business_key=True),
               IndexSpec("uq_estates_project", (("org_id", 1), ("project_id", 1)), unique=True)),
      design_card="backend/estate/identity/design_card.md", legacy_refs={"project": "project_id"}))
  # identity/service.py
  async def create_estate(ctx: Ctx, data: Estate, *, session) -> dict   # proyek tak ada -> NotFound("Proyek tidak ditemukan."); kode ganda -> Duplicate
  # identity/queries.py
  async def get_estate(ctx: Ctx, estate_id: str) -> dict | None
  # adapters/units.py
  async def project_exists(org_id: str, project_id: str, *, session=None) -> bool   # db.projects.find_one({"id", "org_id"})
  # api/manager_v1.py  — router = APIRouter(prefix="/api/manager/v1", tags=["estate-manager"])
  class EstateOut(BaseModel): id; code; name; kind; timezone; status; go_live_period: str | None; project_id
  POST /instance/estate-enable   deps: require_org_owner, gate(write=True, require_enabled=False),
                                       require_idempotency("manager.v1.instance.estate-enable")
                                 -> 200 {"estate_enabled": true, "enabled_at": "<ISO>"}   openapi_extra {"x-authz": "org_owner", "x-money": False}
  POST /instance/estate-disable  deps: require_org_owner -> 200 {"estate_enabled": false}  (tanpa gerbang, tanpa kunci; R3)
                                 openapi_extra {"x-authz": "org_owner", "x-money": False}
  GET  /estates/{eid}            deps: require_org_owner, gate(write=False) -> EstateOut | 404 not_found
                                 openapi_extra {"x-authz": "org_owner", "x-money": False, "x-scope": "estate"}
  # testing/route_walker.py
  @dataclass(frozen=True) class RouteInfo: method: str; path: str; authz: str | None; money: bool; scope: str | None
      dependencies: tuple[Callable, ...]      # semua .call di pohon dependant
  def estate_routes(app: FastAPI, prefixes: Sequence[str]) -> list[RouteInfo]
  def fill(path: str, values: Mapping[str, str]) -> str
  # testing/contracts.py
  KNOWN_AUTHZ = frozenset({"public", "org_owner"})          # F2 menambah household_member, estate_staff, on_duty
  def authz_violations(routes: Sequence[RouteInfo]) -> list[str]
  def money_violations(routes: Sequence[RouteInfo], concurrency_marked: set[str]) -> list[str]
      # x-money True tanpa dependensi ber-atribut _pd_idempotency, atau tanpa uji bertanda concurrency(path)
  # tests_estate/estate_world.py
  @dataclass class OrgWorld: org_id: str; owner_token: str; staff_token: str; project_id: str; estate_id: str
  @dataclass class World: a: OrgWorld; b: OrgWorld
  async def build_world(client, login) -> World
  ```
- **Enable** memanggil `idempotency.execute(..., fn=lambda s: (200, body))`, dengan body dibentuk dari `flags.enable(org, actor, session=s)`. Hasilnya `JSONResponse(status, body)`. Setelah sukses, panggil `staff_auth.audit(user, "estate_enable", "instance", org)`. Disable memanggil audit `"estate_disable"`.
- **World:**
  - Org A adalah org seed `org-sipro`, dengan owner `owner@sipro.co.id` dan staf `sales@sipro.co.id`.
  - Org B (`org-uji-b`) dibuat oleh helper. Dokumen `orgs`/`users` meniru field yang ditulis `seed.py:32-40` (hash sandi lewat helper `security` yang dipakai seed), dengan peran `owner` dan `sales`. Sandinya `DEMO_USER_PASSWORD`.
  - Tiap org mendapat proyek `{"id": new_id(), "org_id", "name": "Proyek Uji", "code": ...}` dan kawasan (`create_estate` dalam transaksi).
  - Kedua org dinyalakan lewat `flags.enable`.
- **`design_card.md` identity:** bagian ``## Koleksi `estates` `` dengan tujuh subjudul R9.
  - Pemilik: `estate.identity.service`.
  - Penulis status: `transitions` (`setup→active` di F2 setelah syarat DD-30).
  - Invarian: kode unik per org; satu kawasan per proyek; `settings` tervalidasi.
  - Indeks: dua indeks unik di atas.
  - Retensi: permanen.
  - PII: `escalation_contacts.phone_e164` (nomor petugas).
  - Uji wajib: §10.8 "Koleksi baru" dan "Endpoint baru".

- [ ] **Step 1: Tulis tes gagal**

```python
# test_estate_manager.py
async def test_enable_requires_owner(client, world):
    r = await client.post("/api/manager/v1/instance/estate-enable", headers={**auth(world.a.staff_token), "Idempotency-Key": key()})
    assert r.status_code == 403 and r.headers["content-type"].startswith("application/problem+json") and r.json()["code"] == "forbidden"

async def test_enable_requires_key_and_replays(client, world):
    h = auth(world.a.owner_token)
    assert (await client.post("/api/manager/v1/instance/estate-enable", headers=h)).json()["code"] == "idempotency_key_required"
    k = key(); r1 = await client.post("/api/manager/v1/instance/estate-enable", headers={**h, "Idempotency-Key": k})
    r2 = await client.post("/api/manager/v1/instance/estate-enable", headers={**h, "Idempotency-Key": k})
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json() and r1.json()["estate_enabled"] is True

async def test_enable_refused_when_not_ready(client, world, monkeypatch):
    async def red(**_): return readiness.Readiness(False, True, [indexes.Problem("index_missing", "x", "")], [])
    monkeypatch.setattr(readiness, "check", red); await flags.disable(world.b.org_id, SYSTEM)
    r = await client.post("/api/manager/v1/instance/estate-enable", headers={**auth(world.b.owner_token), "Idempotency-Key": key()})
    assert r.status_code == 503 and r.json()["code"] == "estate_not_ready" and not await flags.is_enabled(world.b.org_id)

async def test_disable_without_key_even_when_not_ready(client, world, monkeypatch):
    monkeypatch.setattr(tx, "_AVAILABLE", False)
    r = await client.post("/api/manager/v1/instance/estate-disable", headers=auth(world.b.owner_token))
    assert r.status_code == 200 and r.json() == {"estate_enabled": False}

async def test_get_estate_dto_disabled_and_cross_org(client, world):
    await enable(world.a)
    r = await client.get(f"/api/manager/v1/estates/{world.a.estate_id}", headers=auth(world.a.owner_token))
    assert r.status_code == 200 and set(r.json()) == {"id", "code", "name", "kind", "timezone", "status", "go_live_period", "project_id"}
    assert (await client.get(f"/api/manager/v1/estates/{world.a.estate_id}", headers=auth(world.b.owner_token))).status_code in (404, 503)
    await flags.disable(world.a.org_id, SYSTEM)
    r = await client.get(f"/api/manager/v1/estates/{world.a.estate_id}", headers=auth(world.a.owner_token))
    assert r.status_code == 503 and r.json()["code"] == "estate_disabled"

async def test_create_estate_rules(world):
    ctx = Ctx(org_id=world.a.org_id, actor=ActorRef(type="staff", id="u"))
    with pytest.raises(errors.NotFound):
        await tx.run_in_transaction(lambda s: service.create_estate(ctx, Estate(project_id="tidak-ada", code="ZZ1", name="x", kind="perumahan"), session=s))
    with pytest.raises(errors.Duplicate):
        await tx.run_in_transaction(lambda s: service.create_estate(ctx, Estate(project_id=world.a.project_id, code="ZZ2", name="x", kind="perumahan"), session=s))

async def test_estates_validator_rejects_stray_field(world):                         # bukti F1 §12.3
    doc = await collections.raw(ESTATES).find_one({"id": world.a.estate_id})
    doc.pop("_id"); doc.update(id="liar-1", code="LIAR1", project_id="p-liar", liar=True)
    with pytest.raises(pymongo.errors.WriteError): await collections.raw(ESTATES).insert_one(doc)

# test_g10_cross_tenant.py
async def test_every_estate_route_declares_authz(app):
    assert contracts.authz_violations(route_walker.estate_routes(app, public_api.ROUTE_PREFIXES)) == []

async def test_cross_tenant_walker(client, world):
    await enable(world.a); await enable(world.b)
    for r in route_walker.estate_routes(client._transport.app, public_api.ROUTE_PREFIXES):
        if r.authz == "public": continue
        assert r.authz == "org_owner", f"tambahkan probe walker untuk x-authz={r.authz} ({r.method} {r.path})"
        path_a = route_walker.fill(r.path, {"eid": world.a.estate_id})
        hdr = {"Idempotency-Key": key()}
        assert (await client.request(r.method, path_a, headers={**auth(world.a.staff_token), **hdr})).status_code == 403
        if r.scope == "estate":
            resp = await client.request(r.method, path_a, headers={**auth(world.b.owner_token), **hdr})
            assert resp.status_code == 404, f"{r.method} {r.path} bocor lintas org"

# test_g09_money_idempotency.py
def test_money_routes_have_idempotency_and_concurrency(app, request):
    marked = {m.args[0] for it in request.session.items for m in it.iter_markers("concurrency")}
    assert contracts.money_violations(route_walker.estate_routes(app, public_api.ROUTE_PREFIXES), marked) == []

def test_money_checker_detects_violation():
    fake = FastAPI(); r = APIRouter(prefix="/api/manager/v1")
    @r.post("/pay", openapi_extra={"x-authz": "org_owner", "x-money": True})
    async def pay(): return {}
    fake.include_router(r)
    v = contracts.money_violations(route_walker.estate_routes(fake, ("/api/manager/v1",)), set())
    assert len(v) == 1 and "/api/manager/v1/pay" in v[0]
```

`auth(token)` dan `key()` adalah fungsi biasa dari `backend/tests_estate/helpers.py` (Task 12), bukan fixture. Task ini menambah ke `helpers.py` `async def enable(org: OrgWorld) -> None`, yang memanggil `flags.enable(org.org_id, STAFF, session=s)` dalam transaksi. Tes mengimpor `from helpers import SYSTEM, auth, enable, key`. Fixture `world` dibuat sekali per sesi lewat `build_world`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_estate_manager.py tests_estate/test_g10_cross_tenant.py tests_estate/test_g09_money_idempotency.py -q`. Harapan: FAIL karena `ImportError`.

- [ ] **Step 3: Implementasi sesuai Interfaces.** Perbarui snapshot skema, karena `estates` sekarang terdaftar: `UPDATE_SNAPSHOTS=1 … tests_estate/test_g16_schema_snapshot.py`.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q` → semua passed.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`. G18 memeriksa kartu `estates`; G19 memeriksa adapter `units`.

- [ ] **Step 5: Commit**

```bash
git add backend/estate backend/estate/spec_modules.py backend/platform_data/testing backend/tests_estate/helpers.py backend/tests_estate quality/schema-snapshot.json
git commit -m "feat(estate): contoh koleksi estates lewat repo, rute manager enable/disable/baca, world A/B, G9 dan G10"
```

---

### Task 14: Perubahan legacy #8 (alat data mengecualikan estate) dan G20

**Files:**
- Create: `backend/estate_refs.py`
- Modify: `backend/tenant_data.py`, `backend/data_mgmt_full_schema.py` (`:16`, `:60-69`), `backend/data_mgmt_full_session.py` (`:11`, `:120`, commit mode replace `:226-231`), `backend/data_mgmt_purge.py` (`preview` `:79-93`, `purge` `:96-123`), `backend/data_mgmt_backup.py` (`restore` sebelum `save_snapshot` `:247-250`)
- Modify router (petakan `EstateReferenced` ke 409):
  - `backend/routers/data_mgmt_router.py`: `_do_restore` `:147-`, `purge` `:203-217`.
  - `backend/routers/data_mgmt_full_router.py`: commit `:118`.
  - `backend/routers/customers_router.py`: `delete_customer` `:290-309`.
  - `backend/routers/projects_router.py`: `delete_project` `:126-148`, `delete_unit` `:221-246`.
  - `backend/routers/deals_router.py`: `delete_deal` `:378-392`.
  - `backend/routers/leads_router.py`: `delete_lead` `:302-321`.
- Modify: `backend/tests_estate/helpers.py` (tambah `owner_user(org)`), `backend/tests_estate/conftest.py` (fixture `refs` → `RefsWorld`), `backend/tests_estate/estate_world.py` (`OrgWorld.any_customer_id`)
- Test: `backend/tests_estate/test_g20_legacy_tools.py`

**Interfaces:**
- Consumes: `estate.public_api.owned_collections/referenced_ids` (Task 12); `probe_spec(..., legacy_refs=...)`, `installed_spec` (Task 5/8); `world` (Task 13).
- Produces:
  ```python
  # backend/estate_refs.py  (legacy; hanya mengimpor estate.public_api, db, dan stdlib)
  REF_COLLECTIONS = {"units": "unit", "customers": "customer", "projects": "project", "unit_handovers": "handover"}
  CHECK_FAILED = "(pemeriksaan rujukan gagal)"
  class EstateReferenced(Exception):
      refs: dict[str, list[str]]                       # kind -> id (maks 50 per kind)
  async def referenced(org: str, kind: str) -> set[str] | None
  async def check_ids(org: str, kind: str, ids: Iterable[str]) -> None
  async def check_wipe(org: str, collection: str, keep_ids: Collection[str] = ()) -> None   # koleksi di luar REF_COLLECTIONS -> no-op
  async def check_delete(org: str, *, projects: Iterable[str] = (), units: Iterable[str] = (),
                         customers: Iterable[str] = (), handover_filter: Mapping[str, Any] | None = None,
                         unit_filter: Mapping[str, Any] | None = None, deal_filter: Mapping[str, Any] | None = None) -> None
  async def preview_refs(org: str, collections: Iterable[str]) -> dict[str, list[str]]
  def message(err: EstateReferenced) -> str
      # "Ditolak: data ini masih dipakai modul kawasan (estate) — proyek: P1, P2 (+3 lagi). Lepaskan rujukannya di modul kawasan dulu."
      # label: unit -> "unit", customer -> "pelanggan", project -> "proyek", handover -> "BAST"; maks 10 id per jenis
  # backend/tenant_data.py
  ESTATE_PREFIXES = ("estate_", "pd_")
  _ESTATE_FALLBACK = frozenset({"estates"})
  def estate_owned() -> frozenset[str]     # public_api.owned_collections() | _ESTATE_FALLBACK; galat -> _ESTATE_FALLBACK
  def is_tenant_collection(name: str) -> bool   # + bukan awalan ESTATE_PREFIXES dan bukan estate_owned()
  # backend/data_mgmt_full_schema.py
  def exportable(name: str) -> bool        # is_tenant_collection(name) and name != "file_blobs"  (pengganti EXCLUDED)
  # backend/data_mgmt_purge.py
  async def assert_no_estate_refs(org: str, groups: Iterable[str], actor: str) -> None   # actor "system:start_empty" -> lewati (R11)
  ```
- **Aturan `referenced`, `check_*`, `preview_refs`:**
  - `referenced(org, kind)` membungkus `public_api.referenced_ids(kind, org)`, dipanggil lewat atribut modul (`from estate import public_api`); galat apa pun → `None`.
  - `check_ids`: `None` → `EstateReferenced({kind: [CHECK_FAILED]})`. Selain itu, irisan id yang diminta dengan id yang dirujuk → `EstateReferenced({kind: sorted(irisan)})`.
  - `check_wipe`: semua id yang dirujuk dikurangi `keep_ids`. Bila masih ada sisa → `EstateReferenced`.
  - `check_delete`:
    - `unit_filter` → id unit tambahan dari `db.units.find({**unit_filter, "org_id": org}, {"id": 1})`; BAST unit itu ikut dicari dengan `{"unit_id": {"$in": <id unit>}}`.
    - `deal_filter` → id deal dari `db.deals.find({**deal_filter, "org_id": org}, {"id": 1})`; BAST-nya dicari dengan `{"deal_id": {"$in": <id deal>}}`.
    - id BAST juga dicari lewat `db.unit_handovers.find({**handover_filter, "org_id": org}, {"id": 1})` bila `handover_filter` diberikan.
    - Lalu jalankan `check_ids` untuk keempat jenis. Semua rujukan dikumpulkan lebih dulu, baru dilempar sekali.
    - Semua pencarian id ada di `estate_refs`, supaya router tidak menambah akses `db.*` (G1 tidak boleh naik).
  - `preview_refs`: tidak melempar. `None` menjadi `[CHECK_FAILED]`.
- **Titik sambung.** Semua pemeriksaan terjadi sebelum penghapusan atau cascade apa pun.

  | Lokasi | Cek |
  |---|---|
  | `projects_router.delete_project` | `check_delete(org, projects=[pid], unit_filter={"project_id": pid})` |
  | `projects_router.delete_unit` | `check_delete(org, units=[uid], handover_filter={"unit_id": uid})` |
  | `customers_router.delete_customer` | `check_delete(org, customers=[cid], handover_filter={"customer_id": cid})` |
  | `deals_router.delete_deal` | `check_delete(org, handover_filter={"deal_id": deal_id})` |
  | `leads_router.delete_lead` | `check_delete(org, deal_filter={"lead_id": lead_id})` |
  | `data_mgmt_purge.purge` dan router purge (sebelum snapshot pra-hapus) | `assert_no_estate_refs`, yaitu `check_wipe` untuk setiap koleksi grup ∩ `REF_COLLECTIONS` |
  | `data_mgmt_purge.preview` | menambah `"estate_refs": preview_refs(...)` dan `"blocked": bool` |
  | `data_mgmt_backup.restore` mode `replace` (sebelum `save_snapshot`) | `check_wipe(org, coll, keep_ids={d.get("id") for d in docs})` untuk setiap koleksi arsip ∩ `REF_COLLECTIONS` |
  | `data_mgmt_full_session.commit` mode `replace` | sebelum menulis apa pun: untuk setiap sheet replace ∩ `REF_COLLECTIONS`, hitung id yang akan dihapus, lalu `check_ids` |

  - Router memetakan `except EstateReferenced as e: raise HTTPException(status_code=409, detail=estate_refs.message(e))`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def test_static_tool_lists_disjoint_from_estate(world):
    owned = public_api.owned_collections()
    purge_colls = {c for g in data_mgmt_purge.GROUPS.values() for c in g["collections"]}
    import_colls = {e["collection"] for e in data_mgmt_schema.ENTITIES}
    assert not (purge_colls | import_colls) & owned
    assert not {n for n in purge_colls | import_colls if n.startswith(("estate_", "pd_"))}

async def test_dump_and_full_list_exclude_estate(world):
    dump = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    names = set(dump["data"]) | {c["collection"] for c in await data_mgmt_full_schema.list_collections(world.a.org_id)}
    assert "estates" not in names and not {n for n in names if n.startswith(("estate_", "pd_"))}

async def test_restore_ignores_estate_collections(world):                          # Review Focus 4
    before = await collections.raw(ESTATES).find_one({"id": world.a.estate_id}, {"_id": 0})
    payload = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    payload["data"]["estates"] = [{**before, "name": "DITIMPA"}]
    payload["data"]["pd_outbox_events"] = [{"id": "x", "org_id": world.a.org_id}]
    for mode in ("merge", "replace"):
        rep = await data_mgmt_backup.restore(payload, world.a.org_id, "uji", mode, await owner_user(world.a))
        assert rep["collections"]["estates"] == {"ignored": True} and rep["collections"]["pd_outbox_events"] == {"ignored": True}
    assert await collections.raw(ESTATES).find_one({"id": world.a.estate_id}, {"_id": 0}) == before

async def test_purge_rejected_whole_when_project_referenced(client, world):         # Review Focus 4
    counts = {c: await db[c].count_documents({"org_id": world.a.org_id}) for c in ("projects", "units", "customers")}
    r = await client.post("/api/data-mgmt/purge", headers=auth(world.a.owner_token),
                          json={"groups": ["transaksi", "proyek"], "confirm": "HAPUS", "snapshot": False})
    assert r.status_code == 409 and world.a.project_id in r.json()["detail"]
    assert counts == {c: await db[c].count_documents({"org_id": world.a.org_id}) for c in counts}
    prev = (await client.get("/api/data-mgmt/purge/preview", headers=auth(world.a.owner_token))).json()
    assert prev["blocked"] is True and world.a.project_id in prev["estate_refs"]["project"]

async def test_start_empty_purge_survives_ref_check_failure(monkeypatch):           # Review Focus 4
    async def boom(*a): raise RuntimeError("rusak")
    monkeypatch.setattr(public_api, "referenced_ids", boom)
    await data_mgmt_purge.purge("org-kosong", list(data_mgmt_purge.GROUPS), "system:start_empty")   # tidak melempar
    with pytest.raises(estate_refs.EstateReferenced):
        await data_mgmt_purge.purge("org-kosong", ["proyek"], "user:uji")

async def test_delete_project_referenced_409_even_with_force(client, world):
    r = await client.delete(f"/api/projects/{world.a.project_id}", params={"force": "true", "reason": "uji hapus paksa proyek"},
                            headers=auth(world.a.owner_token))
    assert r.status_code == 409 and await db.projects.count_documents({"id": world.a.project_id}) == 1

async def test_single_deletes_blocked_for_unit_customer_handover(client, world, refs):
    # refs: RefsWorld(spec, ids); spec = probe_spec("tst_refs", legacy_refs={"unit": "unit_id", "customer": "customer_id",
    # "handover": "handover_id"}, model=<turunan ProbeModel ber-field unit_id/customer_id/handover_id>);
    # fixture membuat unit, pelanggan, deal, BAST legacy + 1 dokumen rujukan
    ids = refs.ids
    for path in (f"/api/projects/{ids.project}/units/{ids.unit}", f"/api/customers/{ids.customer}", f"/api/deals/{ids.deal}"):
        r = await client.delete(path, params={"force": "true", "reason": "uji hapus paksa rujukan"}, headers=auth(world.a.owner_token))
        assert r.status_code == 409, path
    assert await db.unit_handovers.count_documents({"id": ids.handover}) == 1

async def test_restore_replace_refuses_to_drop_referenced(world):
    payload = await data_mgmt_backup.dump_org(world.a.org_id, "uji")
    payload["data"]["projects"] = [p for p in payload["data"]["projects"] if p["id"] != world.a.project_id]
    with pytest.raises(estate_refs.EstateReferenced):
        await data_mgmt_backup.restore(payload, world.a.org_id, "uji", "replace", await owner_user(world.a))
    assert await db.projects.count_documents({"id": world.a.project_id}) == 1

async def test_full_import_replace_refuses_to_drop_referenced(client, world):       # HTTP, pola test_data_tenant.py:211
    h = auth(world.a.owner_token)
    r = await client.get("/api/data-mgmt/full/export.xlsx?collections=projects", headers=h)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content)); ws = wb["projects"]
    col = {c.value: i + 1 for i, c in enumerate(ws[1])}["id"]
    ws.delete_rows(next(i for i in range(2, ws.max_row + 1) if ws.cell(row=i, column=col).value == world.a.project_id))
    buf = io.BytesIO(); wb.save(buf)
    r = await client.post("/api/data-mgmt/full/sessions", headers=h, files={"file": ("t.xlsx", buf.getvalue())})
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/data-mgmt/full/sessions/{r.json()['id']}/commit", headers=h,
                          json={"mode": "replace", "sheets": ["projects"], "skip_errors": True, "confirm": "IMPOR"})
    assert r.status_code == 409 and world.a.project_id in r.json()["detail"]
    assert await db.projects.count_documents({"id": world.a.project_id}) == 1

def test_fallback_covers_unprefixed_owned():
    unprefixed = {n for n in public_api.owned_collections() if not n.startswith(("estate_", "pd_"))}
    assert unprefixed <= tenant_data._ESTATE_FALLBACK

async def test_ref_check_failure_blocks_delete(client, world, monkeypatch):
    async def none(*a): return None
    monkeypatch.setattr(public_api, "referenced_ids", none)
    r = await client.delete(f"/api/customers/{world.a.any_customer_id}", headers=auth(world.a.owner_token))
    assert r.status_code == 409 and "pemeriksaan rujukan gagal" in r.json()["detail"]
```

Catatan untuk implementer:
- Bentuk nyata: `data_mgmt_schema.ENTITIES` adalah list dict; `data_mgmt_purge.GROUPS` berkunci `transaksi`/`proyek`/`mitra`; `dump_org(org, actor, include_files=False, label="")`; `restore(payload, org, actor, mode, actor_user)`. Pola pemanggilannya ada di `backend/tests_security/test_data_tenant.py`.
- Di `restore`, cek rujukan mode `replace` diletakkan tepat setelah `_prescan_replace` (`data_mgmt_backup.py:248`) dan sebelum `save_snapshot`. Koleksi estate sudah otomatis `{"ignored": True}` lewat `is_tenant_collection` yang diperluas.
- `backend/tests_estate/helpers.py` menambah `async def owner_user(org: OrgWorld) -> dict`: dokumen user owner org itu dari `db.users` dengan proyeksi `{"_id": 0, "id": 1, "org_id": 1, "role": 1, "email": 1}`. Tes mengimpor `from helpers import auth, owner_user`.
- `world.a.any_customer_id` ditambahkan ke `OrgWorld` (pelanggan seed org A).
- Fixture `refs` (di `conftest.py`) memakai `installed_spec` dan mengembalikan `RefsWorld(spec, ids)`, dengan `ids = SimpleNamespace(project, unit, customer, deal, handover)`. Model spec-nya turunan `ProbeModel` dengan field `unit_id`, `customer_id`, `handover_id`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_g20_legacy_tools.py -q`. Harapan: FAIL (`ImportError: estate_refs`, lalu asersi 409).

- [ ] **Step 3: Implementasi sesuai Interfaces dan tabel titik sambung.** Pertahankan `TENANT_EXCLUDED` sebagai frozenset, karena tes P0 `tests_security/test_data_tenant.py:73` mengasersikannya.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q` → semua passed.
  - `MONGO_URL="$SA_URL" python -m pytest tests_security -q` → 133 passed, lalu `MONGO_URL="$SA_URL" python -m pytest tests_ai -q` → 136 passed. Selalu satu proses pytest per suite: menggabungkan direktori suite memakai `backend/pytest.ini` (xdist `-n 2`, asyncio strict) dan seed `users.email` bertabrakan.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`. G3 mengizinkan `tenant_data.py` dan `estate_refs.py`. Ratchet G1/G8 **tidak boleh naik**: bila naik, pindahkan pencarian id ke `estate_refs` (`unit_filter`/`deal_filter`), jangan pernah menaikkan baseline di task ini. Bila turun, `--write-baseline` (penurunan tidak butuh alasan).

- [ ] **Step 5: Commit**

```bash
git add backend/estate_refs.py backend/tenant_data.py backend/data_mgmt_full_schema.py backend/data_mgmt_full_session.py \
  backend/data_mgmt_purge.py backend/data_mgmt_backup.py backend/routers/data_mgmt_router.py backend/routers/data_mgmt_full_router.py \
  backend/routers/customers_router.py backend/routers/projects_router.py backend/routers/deals_router.py backend/routers/leads_router.py \
  backend/tests_estate/test_g20_legacy_tools.py backend/tests_estate/conftest.py backend/tests_estate/estate_world.py backend/tests_estate/helpers.py \
  quality/ratchet-baseline.json quality/ratchet-log.md
git commit -m "feat(legacy): alat data mengecualikan koleksi estate, hapus/purge yang dirujuk estate ditolak 409 (perubahan #8, G20)"
```

---

### Task 15: Suite `legacy-standalone`

**Files:**
- Create: `backend/tests_estate_standalone/pytest.ini` (salin isi `tests_estate/pytest.ini` tanpa marker), `conftest.py`, `test_standalone_boot.py`

**Interfaces:**
- Consumes: `server.app`, `estate.public_api`, `estate.jobs`, `platform_data.indexes`, dan `handover_engine.issue/cancel` (`backend/handover_engine.py:299`, `:383`).
- `conftest.py` sama dengan `tests_estate/conftest.py` (fixture `app`, `client`), kecuali:
  - tanpa fixture `world`/`schema`/`probe` (semuanya butuh replica set);
  - konstanta `ORG_ID = "org-sa"` dan fixture `owner_token`: buat user owner `ORG_ID` lewat `security` (pola `estate_world.py`, tanpa estate) lalu kembalikan token akses;
  - DB bernama `pd_sa_test_<hex>`;
  - `pytest_sessionstart` gagal bila `hello` **memuat** `setName`: `pytest.exit("tests_estate_standalone butuh MongoDB TANPA replica set", returncode=3)`;
  - tanpa `PD_TEST_FAILPOINTS`.

- [ ] **Step 1: Tulis tes gagal**

```python
async def test_standalone_boot_and_bast(client, app):                               # Review Focus 1
    assert (await client.get("/api/health")).status_code == 200
    unit_id = await make_unit_with_deal_and_customer()        # insert projects/units/leads/deals/customers seperti tests_ai/test_portal_scope.py:23-48
    h = await handover_engine.issue(ORG_ID, unit_id, "uji", override=True, override_reason="uji standalone tanpa replica set")
    assert h["state"] == "issued"
    c = await handover_engine.cancel(ORG_ID, h["id"], "uji", "uji batal standalone")
    assert c["state"] == "cancelled"

async def test_ready_503_replica_set_required(client):
    r = await client.get("/api/estate/ready")
    assert r.status_code == 503 and {"code": "replica_set_required"} in r.json()["problems"]

async def test_estate_routes_503(client, owner_token):
    r = await client.get("/api/manager/v1/estates/apa-saja", headers=auth(owner_token))
    assert r.status_code == 503 and r.json()["code"] == "estate_disabled"
    r = await client.post("/api/manager/v1/instance/estate-enable", headers={**auth(owner_token), "Idempotency-Key": "standalone-k1"})
    assert r.status_code == 503 and r.json()["code"] == "replica_set_required"
    r = await client.post("/api/manager/v1/instance/estate-disable", headers=auth(owner_token))
    assert r.status_code == 200

async def test_schema_installed_and_jobs_noop(app):
    assert await indexes.verify() == []                       # validator+indeks terpasang walau tanpa RS (R5)
    await jobs.outbox_dispatch_job(); await jobs.outbox_alerts_job()

async def test_legacy_data_tools_work(client, owner_token):
    assert (await client.get("/api/data-mgmt/purge/preview", headers=auth(owner_token))).status_code == 200
    assert (await client.get("/api/data-mgmt/backup.json", headers=auth(owner_token))).status_code == 200
```

`make_unit_with_deal_and_customer` (helper di berkas tes):
- Menulis dokumen minimal yang dibutuhkan `handover_engine._unit/_deal_of/_buyer` (`:98-114`): unit dengan `deal_id`, deal dengan `lead_id`, dan pelanggan.
- Bila `issue` masih menahan, baca `handover_check` dan lengkapi datanya. Jangan mengubah `handover_engine`.

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q`. Harapan: FAIL (berkas baru; helper belum ada).

- [ ] **Step 3: Implementasi `conftest.py` dan helper.** Bila ada tes yang gagal karena perilaku estate (bukan karena harness), perbaiki estate. Jangan longgarkan tesnya.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q` → 5 passed.
  - `MONGO_URL="$RS_URL" python -m pytest tests_estate_standalone -q` → keluar dengan kode 3.

- [ ] **Step 5: Commit**

```bash
git add backend/tests_estate_standalone
git commit -m "test(estate): suite legacy-standalone — boot, BAST, 503 estate, alat data tanpa replica set (DD-25)"
```

---

### Task 16: T0 untuk instance baru (deploy)

**Files:**
- Create: `deploy/compose.instance.rs.yml`, `deploy/ci/compose-ci.env` (hanya nilai non-rahasia: `INSTANCE=ci`, `COMPOSE_PROJECT_NAME=ci`, `DOMAIN=ci.invalid`, `DB_NAME=sipro`)
- Modify: `deploy/lib.sh` (konstanta `COMPOSE_RS_FILE` di sebelah `COMPOSE_FILE`; `dc()` `:38-42`), `deploy/add_instance.sh` (heredoc env: `MONGO_TOPOLOGY=replset`), `deploy/backup.sh` (`backup_cid`/`restore_cid` `:12-27` dan pemanggilnya)
- Test: `backend/tests_estate_standalone/test_deploy_t0.py`

**Interfaces:**
- **`compose.instance.rs.yml`:**

```yaml
services:
  mongo:
    command: ["mongod", "--replSet", "rs0", "--bind_ip_all", "--oplogSize", "1024"]
    logging:
      driver: json-file
      options: {max-size: "20m", max-file: "5"}
    healthcheck:
      test: ["CMD", "mongosh", "--quiet", "--eval",
             "try { rs.status().ok } catch (e) { rs.initiate({_id: 'rs0', members: [{_id: 0, host: 'mongo:27017'}]}) }; quit(db.hello().isWritablePrimary ? 0 : 1)"]
  backend:
    environment:
      MONGO_URL: mongodb://mongo:27017/?replicaSet=rs0
```

- **`dc()`:** tambahkan `-f "$COMPOSE_RS_FILE"` setelah `-f "$COMPOSE_FILE"` bila `[ "$(envget "$f" MONGO_TOPOLOGY)" = "replset" ]`. Gunakan array `files=(...)`.
- **`backup.sh`:**
  - `backup_cid <cid> <db> <folder> <prefix> [topology]`: bila topology `replset`, pakai `mongodump --oplog --archive --gzip` (dump penuh); bila tidak, pakai perintah yang ada sekarang.
  - `restore_cid <cid> <db> <arsip> [topology]`: bila `replset`, pakai `mongorestore --archive --gzip --drop --oplogReplay`; bila tidak, pakai perintah yang ada sekarang.
  - Pemanggil multi-instance mengirim `$(envget "$(inst_env "$inst")" MONGO_TOPOLOGY)`. Stack lama tidak berubah.
- `compose.instance.yml`, `deploy/docker-compose.yml`, dan `update.sh` **tidak diubah** (DD-25).

- [ ] **Step 1: Tulis tes gagal**

```python
DEPLOY = REPO / "deploy"
def test_rs_override_contents():
    rs = yaml.safe_load((DEPLOY / "compose.instance.rs.yml").read_text())
    cmd = rs["services"]["mongo"]["command"]
    assert cmd[cmd.index("--replSet") + 1] == "rs0" and "--bind_ip_all" in cmd and cmd[cmd.index("--oplogSize") + 1] == "1024"
    assert "/dev/null" not in json.dumps(rs) and rs["services"]["mongo"]["logging"]["driver"] == "json-file"
    hc = " ".join(rs["services"]["mongo"]["healthcheck"]["test"])
    assert "rs.initiate" in hc and "isWritablePrimary" in hc
    assert rs["services"]["backend"]["environment"]["MONGO_URL"].endswith("?replicaSet=rs0")

def test_old_instances_untouched():
    base = yaml.safe_load((DEPLOY / "compose.instance.yml").read_text())
    assert "--replSet" not in base["services"]["mongo"]["command"]
    assert "/api/health" in " ".join(base["services"]["backend"]["healthcheck"]["test"])
    assert "/api/estate/ready" not in (DEPLOY / "update.sh").read_text()

def test_scripts_wire_topology():
    lib = (DEPLOY / "lib.sh").read_text(); add = (DEPLOY / "add_instance.sh").read_text(); bk = (DEPLOY / "backup.sh").read_text()
    assert "COMPOSE_RS_FILE" in lib and "MONGO_TOPOLOGY" in lib and "replset" in lib
    assert "MONGO_TOPOLOGY=replset" in add
    assert "--oplog --archive --gzip" in bk and "--oplogReplay" in bk and 'mongodump --db "$2" --archive --gzip' in bk

def test_bash_syntax():
    for f in ("lib.sh", "add_instance.sh", "backup.sh"):
        assert subprocess.run(["bash", "-n", str(DEPLOY / f)]).returncode == 0
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone/test_deploy_t0.py -q`. Harapan: FAIL (berkas override belum ada).

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Perintah yang sama → PASS.
  - `MONGO_URL="$SA_URL" python -m pytest tests_security/test_deploy_config.py -q` → tetap PASS.
  - `docker compose -f deploy/compose.instance.yml -f deploy/compose.instance.rs.yml --env-file deploy/ci/compose-ci.env config -q` → exit 0 (tidak butuh daemon). Peringatan variabel kosong boleh muncul; galat tidak.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS` (G6 memeriksa compose).

- [ ] **Step 5: Commit**

```bash
git add deploy/compose.instance.rs.yml deploy/ci/compose-ci.env deploy/lib.sh deploy/add_instance.sh deploy/backup.sh backend/tests_estate_standalone/test_deploy_t0.py
git commit -m "feat(deploy): T0 opt-in per instance (MONGO_TOPOLOGY=replset), backup --oplog; instance lama tak berubah"
```

---

### Task 17: G12 (gitleaks), G13 (audit dependensi), G15 (ESLint live), G17 (snapshot OpenAPI)

**Files:**
- Create: `.gitleaks.toml`, `.gitleaksignore`, `scripts/gates/g12_secret_scan.sh`, `scripts/gates/gitleaks_staged.sh`
- Create: `scripts/gates/g13_dependency_audit.py`, `quality/audit-exceptions.json`
- Create: `frontend/eslint.config.js`; Modify: `frontend/package.json` (script `"lint:live": "eslint --no-error-on-unmatched-pattern src/prototype/services/live"`)
- Create: `backend/platform_data/testing/openapi_diff.py`, `backend/tests_estate/test_g17_openapi_snapshot.py`, `quality/openapi-estate.json`
- Modify: `backend/tests_estate/helpers.py` (tambah `drop_property`, `add_optional_property`)
- Test: `scripts/gates/tests/test_gate_g13.py`, `test_gate_g15_eslint.py`, `backend/tests_estate/test_pd_openapi_diff.py`

**Interfaces:**
- **`backend/tests_estate/helpers.py`** (dipakai `test_pd_openapi_diff.py` lewat `from helpers import add_optional_property, drop_property`):
  - `def drop_property(doc: dict, name: str) -> dict`: salinan dalam (`copy.deepcopy`) dengan properti `name` dibuang dari setiap skema respons 2xx.
  - `def add_optional_property(doc: dict, name: str) -> dict`: salinan dalam dengan properti `name` (`{"type": "string"}`) ditambahkan ke setiap skema respons 2xx, tanpa masuk `required`.
- **`.gitleaks.toml`:** `[extend] useDefault = true`, ditambah `[allowlist] paths = ['''node_modules''', '''frontend/build''', '''test_reports/''']`.
- **`g12_secret_scan.sh`:** `gitleaks detect --no-git --redact --source . --config .gitleaks.toml --gitleaks-ignore-path .gitleaksignore --exit-code 1`. Bila biner tidak ada: exit 2 dengan pesan.
- **`gitleaks_staged.sh`:** `gitleaks protect --staged --redact --config .gitleaks.toml`. Bila biner tidak ada: cetak peringatan lalu exit 0 (R17).
- **`g13_dependency_audit.py --python backend/requirements.txt [--frontend frontend] [--exceptions quality/audit-exceptions.json] [--today YYYY-MM-DD]`:**
  - Python: saring `emergentintegrations`/`litellm` (regex `^(emergentintegrations|litellm)([=<>@ ]|$)`, sama seperti Dockerfile), lalu jalankan `pip-audit -r <tmp> --format json`.
  - Frontend: `yarn audit --groups dependencies --level high --json`, dijalankan di folder frontend.
  - Entri pengecualian: `{"id", "package", "expires": "YYYY-MM-DD", "reason"}`. `expires` ≤ hari ini + 90 hari.
  - Gagal (exit 1) bila ada kerentanan yang tidak dikecualikan, atau ada pengecualian yang kedaluwarsa.
  - Fungsi murni untuk tes: `evaluate(findings: list[dict], exceptions: list[dict], today: date) -> list[str]`.
- **`eslint.config.js`** (flat config, ESLint 9), ditulis CommonJS (`module.exports = [...]`, karena `frontend/package.json` tidak punya `"type"`), dengan `files: ["**/src/prototype/services/live/**/*.js"]`. Awalan `**/` wajib: dengan `--config frontend/eslint.config.js` dari akar repo (hook pre-commit Task 18), pola `files` dibaca relatif terhadap cwd, sehingga `src/prototype/...` tidak cocok dan pelanggaran lolos dengan exit 0 (terbukti dengan eslint 9.23.0). Pola `**/...` cocok dari `frontend/` maupun dari akar repo:
  - `no-restricted-imports` dengan pola `["**/services/demo/**", "**/store", "**/useStore", "**/fixtures/**", "../store", "../useStore"]`, berpesan "services/live tidak boleh memakai data demo (G15)".
  - `no-restricted-properties` untuk `{object: "Math", property: "random"}` (G7).
- **`openapi_diff.py`:**
  - `estate_subset(openapi: dict, prefixes) -> dict`: path berprefiks estate, ditambah `components.schemas` yang dirujuk; tanpa `info`.
  - `breaking_changes(old: dict, new: dict) -> list[str]`, mencakup:
    - path atau method dihapus;
    - parameter atau field body baru yang wajib;
    - properti respons 2xx dihapus;
    - tipe berubah.

- [ ] **Step 1: Tulis tes gagal**

```python
def test_g13_evaluate():
    ex = [{"id": "GHSA-1", "package": "a", "expires": "2027-02-01", "reason": "r"}]
    f = [{"id": "GHSA-1", "package": "a"}, {"id": "GHSA-2", "package": "b"}]
    assert g13_dependency_audit.evaluate(f, ex, date(2027, 1, 1)) == ["GHSA-2 (b) belum dikecualikan"]
    assert any("kedaluwarsa" in m for m in g13_dependency_audit.evaluate(f[:1], ex, date(2027, 3, 1)))

@pytest.mark.skipif(not (REPO / "frontend/node_modules/.bin/eslint").exists(), reason="node_modules tidak ada")
def test_g15_eslint_blocks_demo_import_in_live():
    probe = REPO / "frontend/src/prototype/services/live/__gate_probe__.js"
    probe.parent.mkdir(exist_ok=True); probe.write_text("import { useProto } from '../useStore';\nexport const x = Math.random();\n")
    try:
        p = subprocess.run(["node_modules/.bin/eslint", "src/prototype/services/live/__gate_probe__.js"], cwd=REPO / "frontend",
                           capture_output=True, text=True)
        assert p.returncode == 1 and "no-restricted-imports" in p.stdout and "no-restricted-properties" in p.stdout
    finally:
        probe.unlink()

def test_openapi_breaking_changes():
    old = {"paths": {"/api/manager/v1/x": {"get": {"responses": {"200": {"content": {"application/json": {"schema": {
        "type": "object", "properties": {"a": {"type": "string"}}}}}}}}}}}
    assert openapi_diff.breaking_changes(old, {"paths": {}}) and openapi_diff.breaking_changes(old, drop_property(old, "a"))
    assert openapi_diff.breaking_changes(old, add_optional_property(old, "b")) == []

def test_openapi_snapshot_matches(app):
    new = openapi_diff.estate_subset(app.openapi(), public_api.ROUTE_PREFIXES); path = REPO / "quality/openapi-estate.json"
    old = json.loads(path.read_text()) if path.exists() else {"paths": {}}
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        br = openapi_diff.breaking_changes(old, new)
        assert not br or os.environ.get("OPENAPI_ALLOW_BREAKING"), f"Perubahan memutus kompatibilitas: {br} — naikkan versi path"
        path.write_text(json.dumps(new, indent=2, sort_keys=True) + "\n")
    assert json.loads(path.read_text()) == json.loads(json.dumps(new)), "OpenAPI estate berubah: UPDATE_SNAPSHOTS=1"
```

- [ ] **Step 2: Jalankan dan pastikan gagal.**
  - `python3 -m pytest scripts/gates/tests -q -k "g13 or g15_eslint"`
  - `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_openapi_diff.py tests_estate/test_g17_openapi_snapshot.py -q`
  - Harapan: FAIL.

- [ ] **Step 3: Implementasi sesuai Interfaces, lalu buat baseline.**
  - **gitleaks:** unduh v8.21.2 linux x64 dari rilis GitHub ke `<scratchpad>/bin/`, lalu jalankan `gitleaks detect --no-git --redact --source . --config .gitleaks.toml --report-format json --report-path <scratchpad>/gl.json`.
  - Tinjau setiap temuan:
    - rahasia aktif sungguhan → **hentikan task** dan laporkan lokasinya (tanpa nilainya) ke controller;
    - selain itu (fixture uji, contoh, sandi demo lama di berkas R8) → masukkan sidik `Fingerprint` ke `.gitleaksignore`, satu per baris, dengan komentar `# <alasan>` di atas tiap kelompok.
  - **pip-audit:** `pip-audit -r <req tersaring> --format json`. Setiap temuan menjadi entri pengecualian dengan `expires` = hari ini + 90 hari dan `reason` "baseline F1: tinjau upgrade".
  - **yarn:** bila `yarn` belum ada, `corepack enable`. Lalu `cd frontend && yarn install --ignore-engines && yarn audit --groups dependencies --level high --json`, dan perlakukan temuannya sama.
  - Jangan commit `frontend/yarn.lock` yang terbentuk dari langkah ini.
  - **Snapshot OpenAPI:** `UPDATE_SNAPSHOTS=1` untuk pembuatan pertama.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Ketiga tes PASS.
  - `bash scripts/gates/g12_secret_scan.sh` (dengan `PATH` berisi gitleaks) → exit 0.
  - `python3 scripts/gates/g13_dependency_audit.py --python backend/requirements.txt --frontend frontend` → exit 0.
  - `cd frontend && npx eslint --no-error-on-unmatched-pattern src/prototype/services/live` → exit 0.
  - `git status --short frontend` tidak memuat `yarn.lock`.

- [ ] **Step 5: Commit**

```bash
git add .gitleaks.toml .gitleaksignore scripts/gates quality/audit-exceptions.json quality/openapi-estate.json \
  frontend/eslint.config.js frontend/package.json backend/platform_data/testing/openapi_diff.py \
  backend/tests_estate/test_g17_openapi_snapshot.py backend/tests_estate/test_pd_openapi_diff.py backend/tests_estate/helpers.py
git commit -m "feat(gates): G12 gitleaks, G13 audit dependensi bertanggal, G15 eslint services/live, G17 snapshot OpenAPI"
```

---

### Task 18: CI GitHub Actions, pre-commit, dan CODEOWNERS

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/CODEOWNERS`, `.pre-commit-config.yaml`, `scripts/dev/install_backend_deps.sh`
- Test: `scripts/gates/tests/test_ci_config.py`

**Interfaces:**
- **`install_backend_deps.sh`:** menyaring `emergentintegrations`/`litellm` dari `backend/requirements.txt` (regex Task 17) ke berkas sementara, lalu `pip install -r <tmp> -r backend/requirements-dev.txt`.
- **`ci.yml`:**
  - `on: [push, pull_request]`; `permissions: contents: read`; `concurrency` per ref.
  - Semua job memakai `ubuntu-latest`, `actions/checkout@v4`, `actions/setup-python@v5` (`python-version: "3.11"`), dan `actions/setup-node@v4` (`node-version: "22"`) untuk job frontend.
  - "deps" di tabel = langkah tersendiri `run: bash scripts/dev/install_backend_deps.sh`.

  | Job | Langkah inti |
  |---|---|
  | `static` | deps; `ruff check`; `python3 scripts/gates/run.py`; `python3 -m pytest scripts/gates/tests -q`; `docker compose -f deploy/compose.instance.yml -f deploy/compose.instance.rs.yml --env-file deploy/ci/compose-ci.env config -q` |
  | `backend-tests` | deps (lebih dulu, karena `mongo_rs_init.py` butuh pymongo); `docker run -d --name mongo -p 27017:27017 mongo:7 --replSet rs0 --bind_ip_all --setParameter enableTestCommands=1`; `python3 scripts/dev/mongo_rs_init.py --host localhost:27017 --timeout 60`; lalu tiga langkah terpisah dengan `MONGO_URL="mongodb://localhost:27017/?replicaSet=rs0"`: `cd backend && python -m pytest tests_estate -q -p no:cacheprovider`, `cd backend && python -m pytest tests_ai -q -p no:cacheprovider`, `cd backend && python -m pytest tests_security -q -p no:cacheprovider` |
  | `legacy-standalone` | `services: mongo: image: mongo:7, ports: ["27017:27017"]`; deps; lalu dua langkah terpisah dengan `MONGO_URL=mongodb://localhost:27017`: `cd backend && python -m pytest tests_estate_standalone -q -p no:cacheprovider`, `cd backend && python -m pytest tests_ai -q -p no:cacheprovider` |
  | `frontend` | `corepack enable`; `cd frontend && yarn install --ignore-engines`; `yarn lint:live`; `CI=true yarn test --watchAll=false`; `DISABLE_ESLINT_PLUGIN=true yarn build` (GitHub mengisi `CI=true`, dan CRA lalu menganggap 7 peringatan `react-hooks/exhaustive-deps` legacy sebagai galat; lint sudah dicakup `lint:live`, komponen legacy tidak disentuh di F1) |
  | `security` | unduh gitleaks v8.21.2 + verifikasi sha256 dari berkas checksums rilis; `bash scripts/gates/g12_secret_scan.sh`; deps; `cd frontend && yarn install --ignore-engines`; `python3 scripts/gates/g13_dependency_audit.py --python backend/requirements.txt --frontend frontend` |
  | `contract` | deps, lalu mongo replica set seperti `backend-tests` (`docker run ...` yang sama, lalu `mongo_rs_init.py --host localhost:27017 --timeout 60`); `cd backend && MONGO_URL=... python -m pytest tests_estate/test_g17_openapi_snapshot.py tests_estate/test_pd_openapi_diff.py -q` (satu suite, dua berkas) |

  - Satu proses pytest per direktori suite, di semua job. Menggabungkan beberapa direktori `tests_*` dalam satu perintah membuat pytest memakai `backend/pytest.ini` (xdist `-n 2`, asyncio strict) alih-alih `pytest.ini` per suite, dan seed `tests_security`/`tests_ai` bertabrakan di `users.email`.

- **`.pre-commit-config.yaml`** (semua `repo: local`, `language: system`):

  | Hook | `entry` | Pemicu |
  |---|---|---|
  | `ruff` | `ruff check --force-exclude` | `types: [python]` dan filter `files` (di bawah tabel; R23) |
  | `gates-fast` | `python3 scripts/gates/run.py --only G1,G2,G3,G4,G5,G6,G7,G8,G11,G19 --files` | `types_or: [python, yaml]` |
  | `gitleaks-staged` | `bash scripts/gates/gitleaks_staged.sh` | `pass_filenames: false` |
  | `file-size` | `python3 scripts/validate_compliance.py` | `pass_filenames: false` |
  | `eslint-live` | `frontend/node_modules/.bin/eslint --config frontend/eslint.config.js --no-error-on-unmatched-pattern` | `files: ^frontend/src/prototype/services/live/` |

  - Hook `ruff` memakai `files: ^(backend/(platform_data|estate|tests_estate|tests_estate_standalone)/|scripts/(gates|dev)/)`. Tanpa filter ini, `pre-commit run --all-files` mengirim path legacy secara eksplisit; `--force-exclude` hanya menghormati `exclude`, bukan `include`, sehingga 7586 pelanggaran legacy ikut terlapor (terbukti dengan ruff 0.17.7).
  - Hook `eslint-live` bergantung pada pola `files: ["**/src/prototype/services/live/**/*.js"]` di `frontend/eslint.config.js` (Task 17); dengan pola tanpa `**/`, hook ini selalu exit 0 dari akar repo.

- **CODEOWNERS:**

```
/quality/                      @pandeyoga
/docs/adr/                     @pandeyoga
/backend/platform_data/        @pandeyoga
/backend/estate/**/models.py   @pandeyoga
/backend/estate/adapters/      @pandeyoga
/backend/estate/public_api.py  @pandeyoga
```

- [ ] **Step 1: Tulis tes gagal**

```python
def test_ci_jobs_and_replica_set():
    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    assert set(ci["jobs"]) == {"static", "backend-tests", "legacy-standalone", "frontend", "security", "contract"}
    text = (REPO / ".github/workflows/ci.yml").read_text()
    assert text.count("--replSet rs0") == 2 and "enableTestCommands=1" in text and "mongo_rs_init.py" in text
    sa = ci["jobs"]["legacy-standalone"]
    assert "replSet" not in json.dumps(sa) and "tests_estate_standalone" in json.dumps(sa)
    assert '"3.11"' in text or "'3.11'" in text
    runs = [s.get("run", "") for j in ci["jobs"].values() for s in j["steps"]]
    for line in (ln for r in runs for ln in r.splitlines() if "pytest" in ln):         # satu suite per proses
        assert len(re.findall(r"\btests_[a-z_]+\b(?!/)", line)) <= 1, line
    for name in ("backend-tests", "contract"):                                       # deps sebelum rs_init
        steps = [s.get("run", "") for s in ci["jobs"][name]["steps"]]
        i_deps = next(i for i, r in enumerate(steps) if "install_backend_deps.sh" in r)
        assert i_deps < next(i for i, r in enumerate(steps) if "mongo_rs_init.py" in r)
    assert any("DISABLE_ESLINT_PLUGIN=true" in r and "yarn build" in r for r in runs)

def test_precommit_and_codeowners():
    pc = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text())
    ids = {h["id"] for r in pc["repos"] for h in r["hooks"]}
    assert ids == {"ruff", "gates-fast", "gitleaks-staged", "file-size", "eslint-live"}
    ruff_hook = next(h for r in pc["repos"] for h in r["hooks"] if h["id"] == "ruff")
    assert re.search(ruff_hook["files"], "backend/platform_data/x.py") and not re.search(ruff_hook["files"], "backend/server.py")
    owners = (REPO / ".github/CODEOWNERS").read_text()
    for p in ("/quality/", "/docs/adr/", "/backend/platform_data/", "/backend/estate/**/models.py",
              "/backend/estate/adapters/", "/backend/estate/public_api.py"):
        assert p in owners
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `python3 -m pytest scripts/gates/tests/test_ci_config.py -q`. Harapan: FAIL karena berkas belum ada.

- [ ] **Step 3: Implementasi sesuai Interfaces.**

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Tes CI PASS.
  - `pre-commit validate-config` → OK.
  - `pre-commit run --all-files` → semua hook `Passed`, atau `Skipped` bila tidak ada berkas yang cocok.
  - `bash scripts/dev/install_backend_deps.sh` → sukses.

- [ ] **Step 5: Commit**

```bash
git add .github .pre-commit-config.yaml scripts/dev/install_backend_deps.sh scripts/gates/tests/test_ci_config.py
git commit -m "ci: GitHub Actions (static, backend-tests RS, legacy-standalone, frontend, security, contract), pre-commit, CODEOWNERS"
```

---

### Task 19: AGENTS.md, CLAUDE.md, `docs/engineering`, ADR 0001–0013, dan runbook

**Files:**
- Create: `AGENTS.md`, `CLAUDE.md`
- Create: `docs/engineering/data-layer.md`, `money.md`, `time.md`, `tenancy-and-authz.md`, `outbox-and-idempotency.md`, `testing.md`, `demo-vs-live.md`, `design-card-template.md`
- Create: `docs/engineering/runbooks/t0-replica-set.md`, `restore.md`, `outbox-failure.md`, `dq-findings.md`, `personal-data-incident.md`
- Create: `docs/adr/README.md` (indeks) dan `docs/adr/0001-*.md` … `0013-*.md`
- Test: `scripts/gates/tests/test_docs_present.py`

**Interfaces (isi wajib):**
- **`AGENTS.md`** — tujuh bagian bernomor, sesuai §10.1:
  1. `## 1. Peta repo`
  2. `## 2. Aturan keras`: tiap aturan memuat rujukan ADR dan gerbangnya, termasuk "estate tidak boleh membuat legacy gagal" dan "alat data legacy tidak menyentuh koleksi estate".
  3. `## 3. Membuat koleksi atau endpoint baru`: kartu desain → `CollectionSpec` → indeks → uji wajib §10.8 → snapshot (`UPDATE_SNAPSHOTS=1`).
  4. `## 4. Menjalankan gerbang dan tes`: `scripts/gates/run.sh`, replica set lewat `scripts/dev/mongo_rs_init.py`, ketiga suite.
  5. `## 5. Ratchet`: baseline tidak boleh naik, cara menurunkannya, `RATCHET_ALLOW_INCREASE`.
  6. `## 6. Butuh persetujuan penjaga data`: koleksi baru, skema uang, daftar adapter/legacy.
  7. `## 7. Larangan bagi agen`: mengubah baseline demi meloloskan pelanggaran, mematikan gerbang, menulis koleksi legacy dari estate.
- **`CLAUDE.md`:** baris pertama `@AGENTS.md`. Sesudahnya catatan alat: perintah pytest per suite dan `ruff`.
- **ADR:**
  - Nama berkas `NNNN-<slug>.md`, dengan judul `# NNNN. <judul §10.3 persis>`.
  - Subjudul wajib: `## Status` (isi "Diterima — 2026-12-12"), `## Konteks`, `## Keputusan`, `## Akibat`, `## Gerbang`.
  - Kutip DD/PK dari spec dan rulings rencana ini (misalnya ADR 0013 memuat R3, R6, R7, dan R14).
  - **ADR 0012 (Alat data legacy)** wajib memuat, di `## Keputusan`, daftar tertutup perubahan legacy #8 persis seperti dikerjakan Task 14:
    - helper: `backend/estate_refs.py` (baru), `backend/tenant_data.py`;
    - alat data: `backend/data_mgmt_full_schema.py`, `backend/data_mgmt_full_session.py`, `backend/data_mgmt_purge.py`, `backend/data_mgmt_backup.py`;
    - router: `backend/routers/data_mgmt_router.py`, `data_mgmt_full_router.py`, `customers_router.py`, `projects_router.py`, `deals_router.py`, `leads_router.py`.
  - Di `## Konteks`/`## Akibat` ADR 0012 menyatakan deviasinya dari spec §5.4 #8 dan DD-27, dengan maksud spec tetap terjaga (tidak ada rujukan estate yang menggantung; purge/force-delete → 409):
    - lebih ketat: hapus **non-force** atas baris yang dirujuk estate juga ditolak 409;
    - `backend/force_delete.py` tidak diubah, karena router memeriksa rujukan sebelum memanggilnya;
    - `backend/data_mgmt_import.py` tidak diubah, karena hanya meng-upsert koleksi `ENTITIES` legacy (dijaga `test_static_tool_lists_disjoint_from_estate`);
    - file di luar daftar §5.4 #8 (`tenant_data.py`, `estate_refs.py`, enam router) adalah bagian dari daftar tertutup ini; importir `estate.public_api` tetap dibatasi R25/G3.
- **`t0-replica-set.md`:** langkah §9.1 secara utuh, dengan perintah konkret:
  - `bash deploy/backup.sh <inst>`;
  - menyetel `MONGO_TOPOLOGY=replset` di `deploy/instances/<inst>.env`;
  - `dc <inst> up -d mongo`;
  - `dc <inst> exec backend python -m platform_data.t0_check`;
  - `curl -fsS https://<domain>/api/estate/ready`;
  - rollback: hapus `MONGO_TOPOLOGY` dan matikan `estate.enabled` lewat `POST /api/manager/v1/instance/estate-disable`.
- **`personal-data-incident.md`:** batas notifikasi 3×24 jam (UU PDP), peran, langkah, dan templat catatan.
- **`design-card-template.md`:** tujuh subjudul R9, masing-masing dengan pertanyaan panduan.

- [ ] **Step 1: Tulis tes gagal**

```python
ADR_TITLES = {1: "Tenancy", 2: "Replica set", 3: "Ledger kawasan", 4: "Tanggal bisnis", 5: "Uang", 6: "Satu penulis",
              7: "Skema dulu", 8: "Batas estate", 9: "Idempotensi", 10: "Auth aplikasi penghuni", 11: "Demo vs live",
              12: "Alat data legacy", 13: "Estate opsional"}
def test_adrs_complete():
    files = sorted((REPO / "docs/adr").glob("0*.md")); assert len(files) == 13
    for n, f in enumerate(files, 1):
        t = f.read_text(); assert t.startswith(f"# {n:04d}. {ADR_TITLES[n]}")
        for h in ("## Status", "## Konteks", "## Keputusan", "## Akibat", "## Gerbang"): assert h in t, (f, h)

def test_adr_0012_closed_list_and_deviation():
    t = next((REPO / "docs/adr").glob("0012-*.md")).read_text()
    for p in ("estate_refs.py", "tenant_data.py", "data_mgmt_full_schema.py", "data_mgmt_full_session.py",
              "data_mgmt_purge.py", "data_mgmt_backup.py", "data_mgmt_router.py", "data_mgmt_full_router.py",
              "customers_router.py", "projects_router.py", "deals_router.py", "leads_router.py",
              "force_delete.py", "data_mgmt_import.py", "§5.4", "DD-27"):
        assert p in t, p

def test_agents_and_claude():
    a = (REPO / "AGENTS.md").read_text()
    assert [l for l in a.splitlines() if re.match(r"^## [1-7]\. ", l)].__len__() == 7
    assert (REPO / "CLAUDE.md").read_text().splitlines()[0] == "@AGENTS.md"

def test_engineering_docs_and_runbooks():
    for p in ("data-layer", "money", "time", "tenancy-and-authz", "outbox-and-idempotency", "testing", "demo-vs-live",
              "design-card-template", "runbooks/t0-replica-set", "runbooks/restore", "runbooks/outbox-failure",
              "runbooks/dq-findings", "runbooks/personal-data-incident"):
        assert (REPO / f"docs/engineering/{p}.md").stat().st_size > 400, p
    assert "3×24 jam" in (REPO / "docs/engineering/runbooks/personal-data-incident.md").read_text()
    assert "t0_check" in (REPO / "docs/engineering/runbooks/t0-replica-set.md").read_text()
```

- [ ] **Step 2: Jalankan dan pastikan gagal.** Perintah: `python3 -m pytest scripts/gates/tests/test_docs_present.py -q`. Harapan: FAIL.

- [ ] **Step 3: Tulis dokumen sesuai Interfaces.**
  - Bahasa Indonesia, kalimat pendek, tanpa nilai rahasia.
  - Aturan di AGENTS.md cocok dengan Global Constraints rencana ini.

- [ ] **Step 4: Jalankan dan pastikan lulus.**
  - Tes dokumen PASS.
  - `python3 scripts/gates/run.py` → `GERBANG LULUS`.

- [ ] **Step 5: Commit**

```bash
git add AGENTS.md CLAUDE.md docs/engineering docs/adr scripts/gates/tests/test_docs_present.py
git commit -m "docs: AGENTS.md/CLAUDE.md, panduan engineering, ADR 0001-0013, runbook T0/restore/outbox/DQ/insiden PDP"
```

---

### Task 20: Verifikasi akhir, push branch, dan pemeriksaan CI

**Files:** tidak ada berkas baru. Perbaikan hanya dilakukan bila verifikasi gagal, dengan satu commit `fix(f1): …` per masalah.

- [ ] **Step 1: Jalankan semua pemeriksaan lokal dan catat hasilnya.** Harapan: semua lulus.

```bash
python3 scripts/gates/run.py && python3 -m pytest scripts/gates/tests -q && ruff check && python3 scripts/validate_compliance.py
cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q
for s in tests_estate_standalone tests_ai tests_security; do MONGO_URL="$SA_URL" python -m pytest "$s" -q -p no:cacheprovider || exit 1; done
cd ../frontend && npx eslint --no-error-on-unmatched-pattern src/prototype/services/live && CI=true npx craco test --watchAll=false
```

- [ ] **Step 2: Cocokkan peta bukti §12.3 (tabel di bawah).** Setiap baris harus menunjuk ke tes yang lulus.

- [ ] **Step 3: Push.**
  - `git push -u origin claude/gifted-planck-e3eoi2`. Bila galat jaringan, coba ulang maksimal 4× dengan jeda bertingkat.
  - Bila push ditolak karena berkas workflow (token tanpa izin `workflow`): **hentikan task**, laporkan ke controller, dan jangan mencari jalan lain. Pemilik repo perlu memberi izin atau mendorong `.github/workflows/ci.yml` sendiri.

- [ ] **Step 4: Periksa hasil CI.**
  - `gh api repos/pandeyoga/dadada/commits/$(git rev-parse HEAD)/check-runs --jq '.check_runs[] | [.name, .status, .conclusion] | @tsv'`.
  - Tunggu dengan jeda wajar; bila belum selesai, periksa lagi dalam 5–10 menit.
  - Job yang gagal diperbaiki lewat commit baru, lalu push. Jangan menonaktifkan atau melewati tes.

- [ ] **Step 5: Tulis ringkasan ke laporan task.** Isinya:
  - hasil keenam job CI;
  - jumlah tes per suite;
  - isi ratchet baseline per gerbang;
  - jumlah entri `.gitleaksignore` dan `audit-exceptions.json`.

---

## Peta bukti §12.3 (F1)

| Bukti yang diminta | Tes |
|---|---|
| Repo menolak query tanpa scope | Task 6 `test_scope_required`, `test_get_and_find_never_cross_org` |
| Validator menolak field liar | Task 8 `test_validator_rejects_stray_field_and_wrong_type`; Task 13 `test_estates_validator_rejects_stray_field` |
| Indeks hilang → `/api/estate/ready` merah dan tulis estate 503 | Task 8 `test_ready_red_on_missing_index_blocks_writes_only`; Task 12 `test_ready_route_503_hides_names` |
| Outbox `dead` tidak memblokir rute | Task 10 `test_dead_event_does_not_block_routes`; Task 8 `test_warnings_do_not_block` |
| Transaksi gagal → tidak ada sisa | Task 3 `test_exception_aborts_all`, `test_non_transient_error_leaves_nothing`; Task 9 `test_completion_is_inside_business_transaction`; Task 10 `test_publish_rolls_back_with_tx`; Task 11 `test_numbering_gapless_on_abort` |
| Outbox sekali-efek | Task 10 `test_dispatch_and_redelivery_effect_once`, `test_concurrent_dispatch_effect_once` |
| G1–G20 berjalan di CI dengan baseline | Task 1, 2, 5, 17 (statis); Task 13 (G9, G10); Task 5 (G16); Task 17 (G17); Task 14 (G20); Task 18 (job CI); Task 20 (hasil CI) |
| Job `legacy-standalone` hijau | Task 15; Task 18 job `legacy-standalone`; Task 20 |
| Alat data legacy mengecualikan estate (G20) | Task 14 |
| T0 di dev/CI | Task 3 (`mongo_rs_init.py`, conftest gagal cepat); Task 16 (compose); Task 18 (CI replica set) |
| Contoh koleksi `estates` lewat repo | Task 13 |
