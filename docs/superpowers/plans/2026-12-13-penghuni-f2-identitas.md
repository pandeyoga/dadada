# Aplikasi Penghuni F2 (Identitas dan Rumah Tangga): Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Warga sungguhan diundang ke rumah tangga, masuk dengan nomor HP, lalu melihat rumah tangga dan anggotanya. Pengelola menyiapkan kawasan dan mengirim undangan. Legacy (termasuk BAST) tetap jalan apa pun keadaan estate.

**Architecture:**
- Koleksi A (kawasan, cakupan, operator, buku, staf) dan B (orang, kepemilikan, rumah tangga, anggota, perangkat, batch undangan, tautan tertunda) di `backend/estate/identity/`, semua lewat `platform_data` (repo terscope, transaksi, transisi CAS, outbox).
- BAST legacy memanggil `estate.public_api.record_handover_event` setelah tulisnya sendiri (perubahan legacy #2). Event outbox membentuk rumah tangga lewat `estate_scopes`. `handover_reconcile` menangkap event yang terlewat dan BAST lama.
- Login warga memakai ulang OTP dan kode staf P0 lewat adapter `identity` (perubahan legacy #4). Token `resident_app` 15 menit + refresh berputar per perangkat (`app_devices`). Otorisasi dibaca dari DB setiap permintaan.
- Prototipe: `GET /app-config` memilih mode demo/live. Host non-demo mendapat rute live saja (perubahan legacy #7).

**Tech Stack:** Python 3.11, FastAPI 0.136.3 (ditahan), pydantic 2 strict, motor/pymongo, PyJWT, cryptography (Fernet), APScheduler, MongoDB 7 replica set; React (CRA/craco), axios, jest.

**Spec:** `docs/superpowers/specs/2026-12-12-aplikasi-penghuni-fondasi-data-design.md`.
- Dipakai: baris F2 di §13, bukti F2 di §12.3, §5.4 (adapter, perubahan legacy #2, #4, #7), §5.6 (topik `handover.*`, `member.invited`, `step_up.staff_code_used`), §5.7, §5.8, §6.2 A+B, §6.3, §6.4, §7.1, §7.2 (anggota), §7.4 (setup, rumah tangga, kode masuk), §8.1–§8.3, §11 (N-15, N-18, N-19, N-20, N-24, M-07, M-08, M-13, M-15, M-16), §14 ("Dipastikan builder lebih dulu di F2").
- Baseline kode: `62eb96b` (main). Rujukan `berkas:baris` mengacu ke commit itu.
- Aturan kerja: `AGENTS.md` (dibaca utuh sebelum tugas pertama). Format rencana mengikuti `docs/superpowers/plans/2026-12-12-penghuni-f1-fondasi.md`.

## Ruling (ambiguitas spec yang diputuskan rencana ini)

**R1. Yang ditunda dari F2.**
- `security_posts`, `security_shifts` → F4 (hanya dipakai `require_on_duty`).
- `POST /auth/buyer-token`, `buyer_eligible`, `mint_buyer_token` → F6 (mode Pembeli).
- `POST /estates/{eid}/ownerships` + verifikasi (kepemilikan manual, N-16, N-17) → F6, sebelum pilot.
- `PUT /households/{hid}/bill-to`, `GET /households/{hid}/home`, `estate_accounts` → F3 (butuh tagihan).
- Butir uang "Sebelum F2" di `docs/engineering/f1-follow-ups.md` (uji properti alokasi, `OpenItem`, `apply_bp`) pindah ke bagian baru "Sebelum F3". F2 tidak punya kode uang.
- Pengiriman WA undangan dan pemberitahuan *step-up* → F5 (template #5). Di F2 keduanya in-app.
- `household_members.invite.token_hash` dan tautan undangan → F5. F2 menerima undangan lewat kecocokan nomor (R11).
- N-19 sebagian → F6: pencabutan perangkat oleh pengelola dan ganti nomor lewat pengelola (menulis `portal_users.phone` legacy, butuh fungsi legacy baru). §7 belum punya rutenya. F2 memenuhi: cabut perangkat sendiri, deteksi pakai ulang refresh, dan cabut anggota oleh pemilik/pengelola (akses langsung hilang karena otorisasi dibaca dari DB).

**R2. Ditarik maju dari E/F:** `resident_notifications` dan `access_audit_logs`. Bukti F2 butuh notifikasi pemilik (DD-31), dan rute kode masuk §7.4 wajib tercatat di `access_audit_logs`.

**R3. Org login warga = org instance** (`db.ORG_ID`, sama dengan portal legacy). Token membawa `org_id`; rute lain membaca org dari token. Multi-org per instance bukan tujuan (§1.3).

**R4. Rahasia F2 tanpa nilai bawaan:** `APP_TOKEN_SECRET` (≥ 32 karakter) dan `ESTATE_FIELD_KEY` (kunci Fernet).
- Bila hilang atau tidak sah, startup legacy tetap jalan. DD-25 mengalahkan kalimat §5.7 "start ditolak di produksi".
- Rute yang memakainya menjawab 503 `config_missing`.
- `/api/estate/ready` menambah peringatan `config_missing` (angka), bukan masalah yang memblokir (DD-26).

**R5. OTP ber-`purpose`** (`login`/`step_up`, DD-05).
- Tetap satu dokumen `portal_otps` per `portal_user_id`; indeks unik lama tidak berubah. Permintaan baru (purpose apa pun) menggantikan yang lama.
- Verifikasi wajib purpose sama; dokumen tanpa `purpose` = `login`.
- OTP master tidak pernah memenuhi `step_up`.
- `portal_login_codes` mendapat `purpose` dan `reason`. Kode `step_up` wajib alasan ≥ 10 karakter.

**R6. Undangan menulis `portal_users` lewat fungsi legacy** `portal_otp.ensure_portal_user_for_invite`, bukan langsung dari estate. Dipanggil sebelum transaksi estate. Bila transaksi batal, identitas tanpa keanggotaan tertinggal; itu aman (login hanya melihat daftar kosong). Dicatat di ADR 0015.

**R7. Filter parsial tidak memakai kesamaan `null`.** Indeks "aktif" memakai field status eksplisit:
- `operator_terms.status`, `app_devices.status`, `occupancy_periods.status`, `estate_pending_links.status`;
- nama field `from`/`to` → `starts_on`/`ends_on`;
- `share_pct` → `share_bp` (aturan #6, basis poin).
- Kondisi `$in` di `partialFilterExpression` didukung MongoDB ≥ 6.0. Bila server menolak, ganti dengan field boolean turunan dan catat di kartu desain.

**R8. Kunci bisnis `estate_operators` = `(org_id, legal_name)` unik**, ditambah `(org_id, kind)` tidak unik. Indeks unik `(kind)` di spec akan menolak paguyuban kedua di org dengan dua kawasan.

**R9. Refresh token** = `<device_doc_id>.<rahasia urlsafe 32 byte>`; disimpan sha256 hex di `refresh_hash`.
- Rotasi lewat CAS `version`.
- Hash tidak cocok, atau kalah CAS, berarti pakai ulang: perangkat dicabut (`revoked_by="refresh_reuse"`). Balapan klien yang jujur ikut terkena; klien wajib *single-flight* (§8.3).

**R10. Peran org `owner` lolos semua cek peran kawasan** (`require_estate_role`). `PUT /estates/{eid}/staff` hanya untuk org owner: menghindari pengelola memberi peran ke dirinya sendiri dan menyelesaikan bootstrap.

**R11. Penerimaan undangan** = login dengan nomor yang sama dengan `persons.phone_e164` undangan + undangan `invited` dan `expires_at > now` (72 jam). Penerima hanya melihat `unit_code` sebelum menerima (N-24).

**R12. Live vs *backfill*:** rumah tangga `bast_live` bila `issued_at` BAST ≥ `valid_from` cakupan yang menaunginya **dan** ≥ `estate.enabled_at` org. Selain itu `bast_backfill` (tanpa undangan otomatis, DD-28).

**R13. BAST terbit ulang setelah batal** (unit sama, rumah tangga lama `suspended`):
- Pemilik sama dan masih ada anggota pemilik `active`: `ownership_id` diganti, `suspended→active`.
- Selain itu: rumah tangga lama `suspended→ended`, rumah tangga baru `pending_activation`.
- Tabel transisi §6.4 tidak ditambah.

**R14. Penanda rute estate wajib eksplisit.**
- `x-money`: bool.
- `x-scope` ∈ `none`, `org`, `account`, `estate`, `household`. Path dengan `{eid}` atau `/api/manager/v1/households/{hid}` → `estate`. Path `/api/resident/v1/households/{hid}` → `household`.
- `x-authz` ∈ `public`, `org_owner`, `estate_admin`, `resident`, `household_member`, `device_cookie`.
- Setiap label `x-authz` punya *probe* G10 di `backend/tests_estate/g10_probes.py`. Label tanpa probe gagal.

**R15. Frontend F2.**
- Hanya `services/api/session.js` yang dipindah ke `services/demo/session.js` dan dijadikan fasad. Layar `U2` (Masuk) dipakai ulang lewat fasad.
- Anggota, undangan, *step-up*, setup, dan rumah tangga pengelola memakai layar live baru di `surfaces/live/`. Model demo (keluarga/penyewa/ART tanpa masa berlaku dan izin) tidak cocok dengan peran R5.
- Dalam mode live, rute yang belum live dialihkan ke beranda live. Label demo di layar §7.7 menyusul di F6.
- `rdg_device_id` (uuid perangkat) disimpan di localStorage. Itu pengenal perangkat, bukan data live (§8.2).

**R16. Kode masuk dari staf tidak pernah tersimpan polos.** Rute `login-code` memakai `Idempotency-Key`, tetapi respons yang disimpan tidak memuat `code`. Putar ulang menjawab tanpa `code` dengan `replayed: true`; staf membuat kode baru.

**R17. `handover_engine.today_str()` memakai `Asia/Jakarta`** (konstanta `BUSINESS_TZ`). Legacy tidak mengenal zona kawasan.

**R18. `estate_pending_links` tidak berscope kawasan** (kawasan belum diketahui saat dibuat). Pengelola membacanya lewat `project_id` kawasan.

**R19. `app-config.estate`** hanya diisi bila org instance punya tepat satu kawasan `active`: `{name, emergency_numbers}` dari kontak `estate_emergency`. Selain itu `null`. Klien selalu menambah 112.

**R20. Cakupan baru memproses ulang tautan tertunda.** `create_scope` menerbitkan `scope.created`. Handler-nya menerbitkan ulang `handover.issued` untuk tautan `open` proyek itu dengan `dedup_key` `handover:{hid}:issued:relink:{version tautan}`.

**R21. `member.invited`** di F2 punya satu handler: notifikasi in-app bila penerima sudah punya login. WA menyusul di F5.

**R22. Penggabungan `persons` (P1) wajib mengosongkan `phone_e164` orang yang digabung.** Indeks unik nomor cukup parsial pada nomor bertipe string.

## Global Constraints

- Python 3.11 (sintaks dan API ≤ 3.11). FastAPI tetap 0.136.3.
- Model baru: `ConfigDict(extra="forbid", strict=True)`. Koleksi platform berawalan `pd_`. Indeks diawali `("org_id", 1)` kecuali TTL satu field dan indeks `global_scope` yang ada di daftar izin.
- Mongo hanya lewat `platform_data` (`repo.scoped`, `collections`). Semua tulis estate di `tx.run_in_transaction`. Field status hanya lewat `transitions.transition`.
- Legacy hanya lewat `estate/adapters/` + `adapters/ALLOWLIST`. Estate tidak menulis koleksi legacy (kecuali lewat fungsi legacy R6).
- Rute estate: `x-authz`, `x-money`, `x-scope` eksplisit (R14). Rute tulis dengan kolom Idem ✓ di spec wajib `Idempotency-Key`. Galat `application/problem+json` berkode stabil.
- Milik org lain atau rumah tangga lain → 404. Body tidak memilih scope (`extra="forbid"`).
- DTO keluar tanpa `_id`, tanpa field `*_enc`, `*_hash`, `*_hmac`. Nomor HP warga di DTO pengelola dan anggota lain: masked `+62812****7890` (4 digit pertama setelah `+62`, 4 digit terakhir).
- Waktu: `*_at` datetime aware UTC (`bizdate.now_utc()`); `*_date`/`*_on` = `YYYY-MM-DD` zona kawasan; `period` = `YYYY-MM`. Dilarang `datetime.utcnow`, `date.today`, `datetime.now()` tanpa zona.
- Tanpa modul `random`; token dan kode dari `secrets`. Tanpa `Math.random` di klien live.
- Env tanpa nilai bawaan untuk nama `*SECRET*`, `*KEY*`, `*TOKEN*`, `*PASSWORD*`, `*OTP*`, `*PEPPER*`.
- Angka tetap F2:
  - token akses `resident_app` 900 detik;
  - perangkat kedaluwarsa setelah 30 hari tidak aktif;
  - *step-up* berlaku 300 detik;
  - undangan berlaku 72 jam (undangan pemilik yang kedaluwarsa diulang lewat batch undangan Task 9; koreksi tinjauan akhir F2, I-1);
  - undangan anggota tertunda ≤ 10 per rumah tangga;
  - kontak darurat ≤ 10;
  - kode staf 8 digit, 10 menit; OTP 6 digit, 5 menit (P0);
  - timeout hook BAST 2 detik;
  - retensi notifikasi 180 hari; `access_audit_logs` 2 tahun; anggota penyewa/ART dicabut atau kedaluwarsa → `purge_after` +1 tahun.
- Cookie refresh: nama `rdg_refresh`, `HttpOnly`, `SameSite=Strict`, `Path=/api/resident/v1/auth`, `Secure` bila `COOKIE_SECURE=true`, `Max-Age` 30 hari.
- Ukuran berkas: `.py` ≤ 800 baris; JS ≤ 500; berkas di `utils/`/`services/` frontend ≤ 300.
- Teks pengguna dan pesan galat dalam Bahasa Indonesia.
- Uji: satu proses pytest per direktori suite (`tests_estate` di replica set, `tests_estate_standalone`/`tests_security`/`tests_ai` di standalone). Jangan gabungkan dua direktori `tests_*`.
- Koleksi baru: bagian ``## Koleksi `<nama>` `` di `design_card.md` paket dengan tujuh subjudul (G18). Snapshot G16/G17 diperbarui di tugas yang mengubahnya (perintah di AGENTS.md §3 langkah 7).
- Tidak mengubah baseline ratchet, snapshot, `audit-exceptions`, atau `.gitleaksignore` untuk meloloskan pelanggaran. Bila angka ratchet **turun**, jalankan `python3 scripts/gates/run.py --write-baseline` dan commit hasilnya.
- Setiap tugas berakhir dengan `ruff check` bersih dan `scripts/gates/run.sh` → `GERBANG LULUS`.
- Commit per path (tanpa `git add -A`). Pesan commit diakhiri trailer atribusi yang diberikan pengendali.

## Review Focus

1. **Format nomor HP berbeda untuk orang yang sama** (`0812-3456-7890`, `62812…`, `+62 812 …`). Harus menjadi satu `persons`, satu `portal_users`, dan login yang sama bisa menerima undangannya. Uji di Task 11 (`test_invite_phone_formats_map_to_one_person`) dan Task 3 (`test_ensure_portal_user_for_invite_normalizes_phone`).
2. **BAST dibatalkan lalu terbit lagi** untuk unit yang sama (pembeli sama, lalu pembeli lain). Tidak boleh melanggar indeks unik rumah tangga terbuka per unit dan tidak boleh meninggalkan dua rumah tangga hidup. Uji di Task 8 (`test_reissue_same_owner_reactivates`, `test_reissue_other_buyer_ends_old_household`).
3. **Batas hari di zona kawasan.** BAST 23:30 WIB tanggal 31 Januari dicatat 31 Januari dan IPL mulai `YYYY-02`, bukan berdasarkan tanggal UTC. Uji di Task 7 (`test_today_str_uses_jakarta_date`) dan Task 8 (`test_ipl_start_period_month_after_local_bast`).
4. **Akses setelah perangkat dicabut** (oleh pemilik akun lain, pengelola, atau deteksi pakai ulang). Token akses yang belum kedaluwarsa harus langsung ditolak 401, karena otorisasi dibaca dari DB. Uji di Task 10 (`test_access_token_dies_with_device`).
5. **Satu orang di dua rumah tangga** (mis. pemilik di rumah A, penyewa di rumah B). `GET /me` memuat keduanya. Izin dan BOLA dievaluasi per `hid`, sehingga izin di A tidak berlaku di B. Uji di Task 11 (`test_one_person_two_households_permissions_isolated`).

---

## Peta berkas

| Path | Tanggung jawab |
|---|---|
| `backend/platform_data/{schema,repo,idempotency,outbox,errors,readiness}.py` | Pengerasan "Sebelum F2" (Task 1) |
| `backend/platform_data/crypto.py` | Enkripsi field Fernet + masking (Task 1) |
| `backend/platform_data/testing/{route_walker,contracts}.py`, `scripts/gates/g01_router_no_db.py` | Penanda rute dan G1 (Task 2) |
| `backend/portal_otp.py` | Perubahan legacy #4 (Task 3) |
| `backend/handover_engine.py`, `backend/indexes.py` | Perubahan legacy #2 (Task 7) |
| `backend/estate/identity/models.py` | Koleksi A + `estates` (Task 4) |
| `backend/estate/identity/household_models.py` | Koleksi B (Task 6) |
| `backend/estate/identity/roles.py` | Batas izin per peran (murni, Task 6) |
| `backend/estate/identity/service.py`, `setup_service.py` | Penulis koleksi A (Task 4) |
| `backend/estate/identity/household_service.py` | Handler BAST, rumah tangga, batch (Task 8, 9) |
| `backend/estate/identity/member_service.py` | Anggota, undangan, penyapu (Task 8, 11) |
| `backend/estate/identity/tokens.py`, `auth_service.py` | Token, perangkat, *step-up* (Task 10) |
| `backend/estate/identity/queries.py` | Baca identitas |
| `backend/estate/communication/`, `backend/estate/compliance/` | Notifikasi warga, log akses (Task 12) |
| `backend/estate/adapters/{identity,units,handover,customers}.py` + `ALLOWLIST` | Jalan ke legacy |
| `backend/estate/api/manager_setup_v1.py`, `manager_households_v1.py` | Rute pengelola (Task 5, 9, 12) |
| `backend/estate/api/resident_auth_v1.py`, `resident_v1.py`, `deps_resident.py` | Rute warga (Task 10, 11, 12) |
| `backend/estate/handler_modules.py` | Daftar modul handler outbox yang dimuat `public_api` |
| `backend/tests_estate/estate_world.py`, `g10_probes.py` | Dunia uji dan probe G10 |
| `frontend/src/prototype/services/{mode.js,live/,demo/session.js}` | Mode dan klien live (Task 13) |
| `frontend/src/prototype/surfaces/live/` | Layar live (Task 14, 15) |
| `docs/adr/0015-perubahan-legacy-f2.md` | ADR perubahan legacy #2/#4 dan importir baru `public_api` |

---

### Task 1: Pengerasan `platform_data` sebelum F2

**Files:**
- Modify: `backend/platform_data/schema.py`, `repo.py`, `idempotency.py`, `outbox.py`, `errors.py`, `readiness.py`, `backend/estate/api/errors.py` (field `extra` dan header di problem+json), `backend/platform_data/specs.py` (status awal spec platform), `backend/estate/identity/models.py` (status awal `estates`), `backend/estate/identity/service.py` (buang cek khusus `setup`)
- Create: `backend/platform_data/crypto.py`, `backend/tests_estate/test_pd_crypto.py`
- Modify tests: `backend/tests_estate/test_estate_boot.py`, `backend/tests_estate/test_pd_schema.py`, `test_pd_repo.py`, `test_pd_idempotency.py`, `test_pd_outbox.py`, `test_pd_readiness.py`, `backend/tests_estate/conftest.py`, `backend/tests_estate_standalone/conftest.py`
- Modify: `docs/engineering/f1-follow-ups.md` (hapus butir yang selesai)

**Interfaces:**
- Produces:
  - `CollectionSpec.initial_states: frozenset[str] = frozenset()`.
  - `schema.GLOBAL_SCOPE_INDEXES: frozenset[str] = {"uq_outbox_dedup", "ix_outbox_claim", "uq_devices_refresh"}`.
  - `outbox.publish_standalone(*, org_id: str, topic: str, aggregate: Mapping[str, str], payload: Mapping[str, Any], dedup_key: str) -> bool`.
  - `crypto.encrypt(plain: str) -> str`, `crypto.decrypt(token: str) -> str`, `crypto.mask_tail(value: str, keep: int = 4) -> str`, `crypto.mask_phone(e164: str) -> str`, `crypto.key_configured() -> bool`.
  - Galat baru di `platform_data.errors`:

    | Kelas | HTTP | Kode | Pesan |
    |---|---|---|---|
    | `Unauthenticated` | 401 | `unauthenticated` | "Sesi berakhir. Silakan masuk lagi." |
    | `InvalidCode` | 400 | `invalid_code` | "Kode salah atau sudah tidak berlaku." |
    | `StepUpRequired` | 403 | `step_up_required` | "Verifikasi ulang diperlukan." |
    | `InvalidRequest` | 422 | `invalid_request` | — |
    | `LimitReached` | 409 | `limit_reached` | — |
    | `ConfigMissing` | 503 | `config_missing` | "Layanan belum dikonfigurasi." |
    | `ScopeConflict(InvalidRequest)` | 422 | `scope_conflict` | "Cakupan bertabrakan dengan cakupan aktif lain." |

  - `PDError.headers: ClassVar[dict[str, str]] = {}`; `Unauthenticated.headers = {"WWW-Authenticate": "Bearer"}`.
  - `problem_response(err)` menambah `err.extra` ke body (hanya status < 500; kunci `type`, `title`, `status`, `code`, `detail` tidak boleh ditimpa) dan memasang `err.headers`.

- [ ] **Step 1: Tulis uji yang gagal**

```python
# test_pd_schema.py
def test_status_spec_requires_initial_states(): ...   # status_field tanpa initial_states -> ValueError match="initial_states"
def test_initial_states_must_be_literal_values(): ... # {"zzz"} -> ValueError match="initial_states"
def test_global_scope_only_for_allowlisted_index(): ... # IndexSpec("ix_x", (("phone",1),), global_scope=True) -> ValueError match="global_scope"
# test_pd_repo.py
async def test_insert_rejects_non_initial_status(probe_repo): ...  # status "done" pada spec initial {"open"} -> IllegalTransition
def test_scoped_rejects_non_string_estate_id(): ...   # Ctx(estate_id={"$ne": None}) -> ScopeError
def test_scoped_rejects_non_actorref(): ...           # actor=dict -> ScopeError
def test_scoped_rejects_spec_without_base_fields(): ...
async def test_find_rejects_server_side_js(probe_repo): ...  # {"$where": "1"} dan bersarang di $or -> ValueError
# test_pd_idempotency.py
async def test_complete_and_abandon_filter_by_unique_scope(monkeypatch): ...  # filter yang ditangkap ⊇ {org_id, actor_key, route, key, id}
def test_key_with_trailing_newline_rejected(): ...    # "abcdefgh\n" -> IdempotencyKeyRequired
def test_body_hash_deep_json_falls_back_to_raw(): ... # 5000 lapis "[" -> tidak RecursionError
# test_pd_outbox.py
async def test_publish_standalone_upsert_once(): ...  # True lalu False, tanpa sesi; dedup tersimpan f"{org}:{key}"
# test_pd_crypto.py
def test_roundtrip_and_nondeterministic(): ...        # decrypt(encrypt(x)) == x; dua enkripsi berbeda
def test_missing_or_bad_key_raises_config_missing(monkeypatch): ...
def test_masks(): assert crypto.mask_phone("+6281234567890") == "+62812****7890"; assert crypto.mask_tail("1234567890") == "•••• 7890"
# test_estate_boot.py
def test_problem_response_carries_extra_and_headers(): ...  # InvalidRequest("x", missing=["book"]) -> body["missing"] == ["book"]; Unauthenticated -> header WWW-Authenticate; extra di 5xx tidak dikirim; extra {"code": "z"} tidak menimpa code
# test_pd_readiness.py
async def test_config_missing_is_warning_not_problem(monkeypatch): ...  # APP_TOKEN_SECRET kosong -> ready tetap True, warnings memuat code "config_missing"
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_pd_schema.py tests_estate/test_pd_repo.py tests_estate/test_pd_idempotency.py tests_estate/test_pd_outbox.py tests_estate/test_pd_crypto.py tests_estate/test_pd_readiness.py -q -p no:cacheprovider`
Expected: FAIL (atribut/fungsi belum ada).

- [ ] **Step 3: Implementasi**

`schema._check`:
- `status_field` ada ⇒ `initial_states` tidak kosong dan ⊆ nilai Literal.
- Tanpa `status_field` ⇒ `initial_states` kosong.
- `global_scope=True` hanya untuk nama di `GLOBAL_SCOPE_INDEXES`.

Isi `initial_states` semua spec terdaftar yang punya `status_field`. `estates` = `{"setup"}`. Spec platform: nilai awal sesuai penulisnya. `create_estate` tidak lagi memeriksa status sendiri.

`repo`:
- `insert` menolak `doc[status_field] ∉ initial_states` dengan `IllegalTransition`.
- `scoped()` menolak:
  - `estate_id` yang bukan `None` dan bukan `str` tidak kosong;
  - `actor` yang bukan `ActorRef`;
  - spec `base_fields=False`.
- `_filter` menelusuri filter pemanggil (dict/list bersarang) dan menolak kunci `$where`, `$function`, `$accumulator` dengan `ValueError`.

`idempotency`:
- `Begun` membawa `scope: dict` (`org_id`, `actor_key`, `route`, `key`).
- `complete(session, begun, status, body)` dan `abandon(begun)` memfilter `{**scope, "id": record_id, "status": "in_progress"}`. Sesuaikan `execute` dan pemanggil (`manager_v1` tidak memanggil langsung).
- `KEY_RE.fullmatch`.
- `body_hash` menangkap `RecursionError`.
- `assert` diganti `RuntimeError` eksplisit.

`outbox.publish_standalone`: satu `update_one(upsert)` tanpa sesi, dokumen sama dengan `publish`, lalu `wake()`.

`crypto`:
- Fernet dari env `ESTATE_FIELD_KEY` dibaca tiap panggilan (tanpa nilai bawaan, tanpa cache global).
- Kunci tidak sah → `ConfigMissing("ESTATE_FIELD_KEY")`.

`readiness._warnings`: tambah `{"code": "config_missing", "value": n}` dengan `n` = jumlah dari {`APP_TOKEN_SECRET` < 32 karakter, `ESTATE_FIELD_KEY` tidak sah}. Ditambahkan hanya bila `n > 0`.

Conftest kedua suite estate:
- `os.environ["APP_TOKEN_SECRET"] = secrets.token_urlsafe(48)`;
- `os.environ["ESTATE_FIELD_KEY"] = Fernet.generate_key().decode()`.

- [ ] **Step 4: Jalankan uji, lalu seluruh suite estate**

Run: perintah Step 2, lalu `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q -p no:cacheprovider` dan `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q -p no:cacheprovider`.
Expected: PASS semua. Bila G16 gagal karena spec berubah, perbarui snapshot (perintah AGENTS §3.7).

- [ ] **Step 5: Gerbang, follow-up, commit**

Hapus dari bagian "Sebelum F2" di `docs/engineering/f1-follow-ups.md` butir yang selesai:
- status awal;
- `scoped()`;
- `global_scope`;
- indeks `id` idempotensi.

Juga hapus butir di bagian lain yang ikut selesai:
- filter operator;
- `fullmatch`/`RecursionError`/`assert`;
- `base_fields=False`.

Pindahkan tiga butir uang ke bagian baru "Sebelum F3".

```bash
ruff check && scripts/gates/run.sh
git add backend/platform_data backend/estate backend/tests_estate backend/tests_estate_standalone/conftest.py docs/engineering/f1-follow-ups.md quality/schema-snapshot.json
git commit -m "feat(platform_data): status awal, scope ketat, publish tanpa transaksi, enkripsi field"
```

---

### Task 2: Penanda rute eksplisit, probe G10, G1 diperketat

**Files:**
- Modify: `backend/platform_data/testing/route_walker.py`, `backend/platform_data/testing/contracts.py`, `backend/estate/api/ready_v1.py`, `backend/estate/api/manager_v1.py`, `scripts/gates/g01_router_no_db.py`, `backend/tests_estate/test_g10_cross_tenant.py`, `backend/tests_estate/test_g09_money_idempotency.py`
- Create: `backend/tests_estate/g10_probes.py`
- Modify tests: `scripts/gates/tests/test_gate_g01.py`
- Modify (bila G1 menaikkan hitungan legacy): `quality/ratchet-baseline.json`, `quality/ratchet-log.md`

**Interfaces:**
- Produces:
  - `RouteInfo.money: bool | None`, `RouteInfo.scope: str | None` (None = tidak dideklarasikan).
  - `route_walker.foreign_routes(app, prefixes) -> list[str]` (rute non-`APIRoute` di bawah awalan).
  - `contracts.KNOWN_AUTHZ = frozenset({"public", "org_owner", "estate_admin", "resident", "household_member", "device_cookie"})`.
  - `contracts.KNOWN_SCOPES = frozenset({"none", "org", "account", "estate", "household"})`.
  - `contracts.marker_violations(routes) -> list[str]`.
  - `g10_probes.PROBES: dict[str, Probe]` dengan `Probe = Callable[[AsyncClient, World, RouteInfo], Awaitable[None]]`; `g10_probes.fill_values(world) -> dict[str, str]`.

- [ ] **Step 1: Tulis uji yang gagal**

```python
# test_g10_cross_tenant.py
async def test_every_estate_route_declares_markers(app):
    assert contracts.marker_violations(route_walker.estate_routes(app, public_api.ROUTE_PREFIXES)) == []
async def test_marker_checker_detects_missing_and_wrong(): ...  # tanpa x-money; x-scope "aneh"; {eid} dengan x-scope "none" -> 3 pelanggaran
def test_prefix_requires_segment_boundary(): ...  # "/api/estatex/y" tidak ikut awalan "/api/estate"
async def test_every_authz_label_has_probe(app): ...  # setiap r.authz != "public" ada di PROBES
async def test_cross_tenant_walker(client, world): ...  # untuk tiap rute: await PROBES[r.authz](client, world, r)
# scripts/gates/tests/test_gate_g01.py (tambahan)
def test_alias_import_of_db_flagged(): ...        # "from db import db as _d" di backend/estate/api/x.py
def test_attribute_access_after_package_import(): ...  # "import platform_data" lalu "platform_data.repo.scoped"
def test_dynamic_import_flagged(): ...            # importlib.import_module("db"), __import__("motor"), argumen non-literal
def test_pymongo_motor_bson_imports_flagged(): ...
def test_subscript_on_db_flagged(): ...           # db["units"]
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider` dan `python3 -m pytest scripts/gates/tests/test_gate_g01.py -q`
Expected: FAIL.

- [ ] **Step 3: Implementasi**

`route_walker`:
- Awalan cocok bila `path == p or path.startswith(p + "/")`.
- `money` = `extra["x-money"]` bila bool, selain itu `None`.

`contracts.marker_violations`, aturan:
- `money is None` → pelanggaran.
- `scope` ∉ `KNOWN_SCOPES` → pelanggaran.
- `{eid}` di path atau awalan `/api/manager/v1/households/{hid}` ⇒ scope `estate`.
- Awalan `/api/resident/v1/households/{hid}` ⇒ scope `household`.

`money_violations` memperlakukan `money is None` sebagai pelanggaran.

G9: kumpulkan penanda `@pytest.mark.concurrency("<route>")` dari AST berkas `tests_estate/test_*.py`, bukan dari `session.items`.

`g10_probes`:
- Pindahkan probe `org_owner` F1 ke sini.
- `PROBES` awal: `{"org_owner": probe_org_owner}`. Probe label lain ditambah tugas yang pertama memakai labelnya.
- `fill_values(world)` membangun nilai param path dari dunia uji. Param tak dikenal → `KeyError` dengan pesan "tambahkan nilai {param} di g10_probes.fill_values".

Rute F1: `x-scope` `none` untuk `/api/estate/ready`, `estate-enable`, `estate-disable`. `GET /estates/{eid}` sudah `estate`.

G1, tangkap juga:
- impor ber-alias modul terlarang;
- `import platform_data` lalu atribut submodul terlarang;
- `importlib.import_module(...)`/`__import__(...)` dengan literal terlarang atau argumen non-literal;
- `import pymongo|motor|bson`;
- subskrip `db[...]`.

- [ ] **Step 4: Jalankan uji dan gerbang**

Run: perintah Step 2, lalu `python3 scripts/gates/run.py`.
Expected: PASS.
- Bila G1 legacy naik karena pencocok lebih tajam, jalankan `RATCHET_ALLOW_INCREASE="G1 diperketat (alias/impor dinamis): pengukuran, bukan pelanggaran baru" python3 scripts/gates/run.py --write-baseline`. Sebut kenaikan itu di laporan tugas untuk ulasan penjaga data.
- Bila ada angka turun, `--write-baseline` biasa.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/platform_data/testing backend/estate/api backend/tests_estate scripts/gates quality/ratchet-baseline.json quality/ratchet-log.md quality/openapi-estate.json
git commit -m "feat(gates): penanda x-money/x-scope wajib, probe G10 per x-authz, G1 tangkap alias dan impor dinamis"
```

---

### Task 3: Perubahan legacy #4: API fungsi OTP ber-purpose + ADR 0015

**Files:**
- Modify: `backend/portal_otp.py`
- Create: `backend/tests_security/test_portal_otp_purpose.py`, `docs/adr/0015-perubahan-legacy-f2.md`
- Modify: `docs/adr/README.md` (indeks ADR), `scripts/gates/tests/test_docs_present.py` (bila mematok daftar ADR)

**Interfaces:**
- Produces (semua di `portal_otp`):
  - `PURPOSES = ("login", "step_up")`, `STEP_UP_REASON_MIN = 10`.
  - `async find_login(org_id: str, phone: str) -> dict | None`: hanya `portal_users` aktif dengan `{org_id, phone: normalize_phone_e164(phone)}`. Tanpa provisi dari `customers`/`leads`.
  - `async ensure_portal_user_for_invite(org_id: str, phone: str, name: str) -> dict`: cari `(org_id, phone)`; bila tidak ada, buat `{customer_id: None, lead_id: None, source: "estate_invite", is_active: True}`. Balapan `DuplicateKeyError` → baca ulang.
  - `async issue_challenge(pu: dict, purpose: str) -> str | None`.
  - `class ChallengeResult(NamedTuple): method: str; record_id: str | None; reason: str | None`, dengan `method` ∈ `"otp"`/`"staff"`/`"master"`.
  - `async verify_challenge(pu: dict, code: str, purpose: str) -> ChallengeResult`.
  - `async issue_staff_code(pu, actor, purpose: str = "login", reason: str | None = None) -> dict`.
  - `issue_otp(pu)` = `issue_challenge(pu, "login")`; `verify(pu, code)` = `verify_challenge(pu, code, "login").method`. Perilaku portal lama tidak berubah.

- [ ] **Step 1: Tulis uji yang gagal** (suite legacy, mongod standalone)

```python
async def test_step_up_otp_cannot_login(pu): ...          # issue_challenge(pu,"step_up") lalu verify_challenge(...,"login") -> HTTPException 400 GENERIC_FAIL
async def test_login_otp_cannot_step_up(pu): ...
async def test_new_request_supersedes_other_purpose(pu): ... # kode step_up lama gagal setelah issue_challenge(pu,"login")
async def test_master_otp_never_satisfies_step_up(monkeypatch, pu): ... # DEMO_MODE + PORTAL_MASTER_OTP diset -> step_up gagal, login sukses "master"
async def test_staff_step_up_code_requires_reason(pu, staff): ...  # reason None/"pendek" -> ValueError
async def test_staff_code_purpose_and_reason_returned(pu, staff): ... # verify_challenge(..., "step_up") -> ChallengeResult("staff", rec_id, reason)
async def test_staff_login_code_rejected_for_step_up(pu, staff): ...
async def test_legacy_issue_otp_verify_unchanged(pu): ...  # issue_otp + verify -> "otp"; dokumen tersimpan purpose "login"
async def test_find_login_does_not_provision(): ...        # nomor ada di customers saja -> None; portal_users tetap kosong
async def test_ensure_portal_user_for_invite_normalizes_phone(): ... # "0812-3456-7890" lalu "+62 812 3456 7890" -> id sama, satu baris
async def test_ensure_portal_user_for_invite_reuses_existing_buyer(): ... # portal_users pembeli dengan phone sama -> dipakai, customer_id tidak hilang
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security/test_portal_otp_purpose.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi** (R5)

- `issue_challenge` menulis `purpose` ke dokumen upsert yang sama.
- `verify_challenge` menambah `purpose` (atau `{"$in": [None, "login"]}` untuk login) ke filter OTP dan kode staf.
- OTP master diperiksa hanya bila `purpose == "login"`.
- `issue_staff_code` menyimpan `purpose`, `reason`. Kode `step_up` tanpa alasan ≥ `STEP_UP_REASON_MIN` → `ValueError("Alasan wajib minimal 10 huruf untuk kode verifikasi.")`.
- Audit legacy `use portal_login_code` tetap; meta menambah `purpose`.
- Respons gagal tetap satu `GENERIC_FAIL`.

ADR 0015 "Perubahan legacy F2: hook BAST (#2) dan API fungsi OTP (#4)" memuat:
- importir baru `estate.public_api`: `backend/handover_engine.py`;
- R5;
- R6 (penulisan `portal_users` lewat fungsi legacy);
- indeks unik parsial `uq_handover_unit_issued`;
- `today_str` zona `Asia/Jakarta` (R17);
- CAS di `cancel()`.

Status ADR: diterima. Rujuk spec §5.4 #2/#4 dan ADR 0008/0013.

- [ ] **Step 4: Jalankan uji + suite legacy terkait**

Run: perintah Step 2, lalu `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider`.
Expected: PASS semua (portal lama tidak berubah).

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/portal_otp.py backend/tests_security/test_portal_otp_purpose.py docs/adr scripts/gates/tests/test_docs_present.py quality/ratchet-baseline.json quality/ratchet-log.md
git commit -m "feat(legacy-otp): purpose login/step_up, kode staf beralasan, login tanpa provisi (perubahan #4, ADR 0015)"
```

---

### Task 4: Koleksi A: cakupan, operator, ketentuan, buku, penugasan staf

**Files:**
- Modify: `backend/estate/identity/models.py`, `backend/estate/identity/service.py`, `backend/estate/identity/design_card.md`, `backend/estate/identity/queries.py`, `backend/estate/adapters/units.py`, `backend/estate/adapters/staff_auth.py`, `backend/estate/adapters/ALLOWLIST`
- Create: `backend/estate/identity/setup_service.py`, `backend/tests_estate/test_identity_setup.py`
- Modify: `quality/schema-snapshot.json`

**Interfaces:**
- Consumes: Task 1 (`initial_states`, `crypto`).
- Produces, model dan spec di `models.py` (semua indeks diawali `org_id`):

  | Spec | Model | Field | Indeks | Status |
  |---|---|---|---|---|
  | `SCOPES` (`estate_scopes`, `estate_scoped`) | `EstateScope` | `project_id`, `cluster_id: str \| None`, `cluster_key` (= `cluster_id` atau `"*"`), `status`, `valid_from: datetime`, `valid_to: datetime \| None` | `uq_scopes_active` (`project_id`, `cluster_key`) unik bisnis, parsial `status=active`; `ix_scopes_estate` (`estate_id`, `status`) | `active→ended`; `legacy_refs={"project": "project_id"}` |
  | `SCOPE_LOCKS` (`estate_scope_locks`) | — | `project_id`, `touched_at` (patchable) | `uq_scope_locks_project` unik bisnis | — |
  | `OPERATORS` (`estate_operators`, org-level) | `EstateOperator` | `kind: Literal["developer","badan_pengelola","ppprs","paguyuban","vendor"]`, `legal_name`, `tax_profile{is_pkp, pkp_since?, npwp_masked?, npwp_enc?}`, `bank_accounts: list[BankAccount]` ≤ 10 | `uq_operators_legal_name` unik bisnis; `ix_operators_kind` (R8) | — |
  | `TERMS` (`operator_terms`, `estate_scoped`) | `OperatorTerm` | `operator_id`, `book_id`, `valid_from` (date), `valid_to?`, `scope_services[]`, `basis_doc{type, ref, file_id?}`, `status` | `uq_terms_active` (`estate_id`) unik bisnis, parsial `status=active` | `active→ended` |
  | `BOOKS` (`ledger_books`, `estate_scoped`) | `LedgerBook` | `operator_id`, `code` (`^[A-Z0-9-]{2,24}$`), `currency: Literal["IDR"]`, `period_locked_until?`, `tax_settings{is_pkp, price_includes_ppn, ppn_rate_bp 0..10000, dpp_method: Literal["nilai_lain_11_12","harga_jual"], effective_from}`, `status` | `uq_books_code` unik bisnis | `active→closed` |
  | `STAFF` (`estate_staff_assignments`, `estate_scoped`) | `StaffAssignment` | `user_id`, `roles` (`satpam`/`pengelola_admin`/`pengelola_finance`/`teknisi_kawasan`, 1..4, unik), `valid_from`, `valid_until?`, `status` | `uq_staff_active` (`estate_id`, `user_id`) unik bisnis, parsial `status=active`; `ix_staff_user` (`user_id`, `status`) | `active→ended` |

  `BankAccount` = `{id, bank_code, number_masked, number_enc, holder_name, purpose: Literal["collection","refund_payout","expense"]}`.

- Produces, fungsi `setup_service` (semua `*, session` kecuali baca):
  - `create_scope(ctx, estate_id, cluster_id: str | None) -> dict`: proyek = `estate.project_id` (D-10).
  - `end_scope(ctx, estate_id, scope_id, version) -> dict`.
  - `create_operator(ctx, data: OperatorIn) -> dict` dan `add_bank_account(ctx, operator_id, data: BankAccountIn, version) -> dict` (nomor dienkripsi, `number_masked = crypto.mask_tail`). `OperatorIn` dan `BankAccountIn` adalah model input di `setup_service.py` dengan nomor polos.
  - `create_book(ctx, estate_id, operator_id, code, tax: TaxSettings | None) -> dict`: bawaan dari `tax_profile.is_pkp`; PKP → `ppn_rate_bp=1200`, selain itu 0; `price_includes_ppn=False`; `dpp_method="nilai_lain_11_12"`; `effective_from = go_live_period` atau periode berjalan.
  - `create_term(ctx, estate_id, data: TermIn) -> dict`.
  - `put_staff(ctx, estate_id, items: list[AssignmentIn]) -> list[dict]`: semantik ganti-himpunan; user wajib staf org (`staff_auth.staff_user_exists`).
  - `setup_status(ctx, estate_id) -> SetupStatus`: `has_scope`, `has_operator_term`, `has_book`, `has_go_live_period`, `has_escalation_contact`, `missing: list[str]`, `can_activate`.
- Produces, di `service.py`:
  - `patch_estate(ctx, estate_id, fields: EstatePatch, version, *, session)`: `go_live_period` hanya saat `setup`, selain itu `InvalidRequest`.
  - `activate_estate(ctx, estate_id, version, *, session)`: `setup→active`; syarat (DD-30/§6.2) = ketentuan operator aktif + buku aktif + `go_live_period` + ≥ 1 kontak eskalasi. Kurang → `InvalidRequest("Setup belum lengkap: …", missing=[...])`.
- Produces, adapter:
  - `units.cluster_exists(org_id, project_id, cluster_id) -> bool`;
  - `staff_auth.staff_user_exists(org_id, user_id) -> bool` (baca `users`, aktif, bukan `PLATFORM_ROLES`).
  - ALLOWLIST + `collection clusters`, `collection users`.

- [ ] **Step 1: Tulis uji yang gagal** (`test_identity_setup.py`)

```python
@pytest.mark.parametrize("spec_name", ["estate_scopes","estate_scope_locks","estate_operators","operator_terms","ledger_books","estate_staff_assignments"])
async def test_validator_rejects_stray_field(spec_name): ...  # insert mentah {"x": 1} -> WriteError
async def test_scope_same_cluster_twice_conflicts(setup_world): ...   # Duplicate
async def test_whole_project_vs_cluster_conflict(setup_world): ...    # cluster aktif lalu "*" -> ScopeConflict; dan sebaliknya
@pytest.mark.concurrency("identity.create_scope")
async def test_concurrent_scope_writes_one_wins(setup_world): ...     # gather 6× ("*" dan cluster campur) -> tepat satu sukses, sisanya StateConflict/Duplicate/ScopeConflict
async def test_scope_for_unknown_cluster_404(setup_world): ...
async def test_bank_account_stored_encrypted(setup_world): ...         # dokumen mentah: tidak ada digit nomor polos; number_masked "•••• 7890"; decrypt == nomor
async def test_operator_legal_name_unique(setup_world): ...
async def test_book_defaults_from_operator_pkp(setup_world): ...       # PKP -> 1200 bp; non-PKP -> 0
async def test_one_active_term_per_estate(setup_world): ...
async def test_put_staff_replaces_set(setup_world): ...                # user lama -> ended, baru -> active, roles diperbarui
async def test_put_staff_rejects_foreign_user(setup_world): ...        # user org B -> NotFound
@pytest.mark.parametrize("missing", ["term","book","go_live_period","escalation_contact"])
async def test_activate_refuses_incomplete(setup_world, missing): ...  # InvalidRequest, extra["missing"] memuat butir itu
async def test_activate_complete_then_go_live_locked(setup_world): ... # active; patch go_live_period -> InvalidRequest
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_identity_setup.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi**

`create_scope`, dalam satu transaksi:
- ambil-atau-buat kunci `estate_scope_locks(project_id)` (insert; `Duplicate` → baca);
- `repo.patch(lock, {"touched_at": now}, expected_version)`. Dua penulis bersamaan saling konflik (`StateConflict`);
- cek bentrok `"*"` vs cluster → `ScopeConflict` (Task 1);
- insert scope;
- `outbox.publish(topic="scope.created", dedup_key=f"scope.created:{scope_id}")`. Handler-nya di Task 8; sampai itu event selesai tanpa handler.

Kartu desain: satu bagian per koleksi dengan tujuh subjudul. Bagian `estates` diperbarui: transisi `setup→active` kini dibuka.

- [ ] **Step 4: Jalankan uji, suite estate, perbarui snapshot G16**

Run: perintah Step 2, lalu perintah snapshot AGENTS §3.7, lalu `tests_estate` penuh.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate/test_identity_setup.py quality/schema-snapshot.json
git commit -m "feat(estate): koleksi cakupan, operator, ketentuan, buku, penugasan staf + aktivasi kawasan"
```

---

### Task 5: Rute setup kawasan pengelola

**Files:**
- Create: `backend/estate/api/manager_setup_v1.py`, `backend/tests_estate/test_manager_setup_api.py`
- Modify: `backend/estate/api/__init__.py` (`ROUTERS`), `backend/estate/api/deps.py`, `backend/estate/adapters/staff_auth.py` (`audit_safe`), `backend/tests_estate/g10_probes.py`, `quality/openapi-estate.json`

**Interfaces:**
- Consumes: Task 4 services; `require_org_owner`, `require_idempotency`, `gate` (F1).
- Produces:
  - `deps.require_estate_role(*roles: str) -> Callable[..., Awaitable[EstateStaff]]`, dengan `EstateStaff(user: StaffUser, estate_id: str)`. Estate di org lain atau tidak ada → 404. Org owner lolos (R10). Penugasan `active` dengan jendela berlaku dan irisan peran → lolos. Selain itu 403.
  - `staff_auth.audit_safe(...)`: seperti `audit`, menelan dan mencatat galat (log).
  - Probe G10 `estate_admin`: staf org sama tanpa penugasan → 403; owner org B dengan `eid`/`hid` org A → 404.

Rute (prefix `/api/manager/v1`; semua `x-money: False`; tulis wajib `Idempotency-Key`; DTO tanpa `*_enc`):

| Metode, path | x-authz | x-scope | Body / respons |
|---|---|---|---|
| `GET /estates` · `POST /estates` | org_owner | none | `EstateIn` (model `Estate` tanpa `status`) → `EstateOut` |
| `PATCH /estates/{eid}` | org_owner | estate | `EstatePatch{name?, kind?, timezone?, go_live_period?, escalation_contacts?, settings?, version}` |
| `GET /estates/{eid}/scopes` · `POST /estates/{eid}/scopes` | org_owner | estate | `{cluster_id: str \| None}` |
| `POST /estates/{eid}/scopes/{sid}/end` | org_owner | estate | `{version}` |
| `GET /operators` · `POST /operators` | org_owner | none | `OperatorIn{kind, legal_name, tax_profile{is_pkp, pkp_since?, npwp?}}` → `OperatorOut` (rekening `number_masked` saja) |
| `POST /operators/{oid}/bank-accounts` | org_owner | org | `{bank_code, number, holder_name, purpose, version}` |
| `GET /estates/{eid}/books` · `POST /estates/{eid}/books` | org_owner | estate | `{operator_id, code, tax_settings?}` |
| `POST /estates/{eid}/terms` | org_owner | estate | `TermIn` |
| `GET /estates/{eid}/staff` · `PUT /estates/{eid}/staff` | org_owner | estate | `{assignments: [{user_id, roles, valid_until?}]}` |
| `GET /estates/{eid}/setup-status` | org_owner | estate | `SetupStatusOut` |
| `POST /estates/{eid}/activate` | org_owner | estate | `{version}` |

`EstateOut` F1 ditambah `version`, `escalation_contacts`, `settings`. Menambah field respons tidak memutus kompatibilitas.

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_full_setup_then_activate(client, world): ...  # POST estates..scopes..operators..bank..books..terms..PATCH kontak+go_live..activate -> 200 status active
async def test_activate_incomplete_problem(client, world): ... # 422 problem+json code invalid_request, body["missing"] tidak kosong
async def test_non_owner_staff_forbidden(client, world): ...   # staff_token -> 403 di semua rute tulis setup
async def test_dto_never_leaks_secrets(client, world): ...     # rekursif: tidak ada kunci berakhiran _enc/_hash/_hmac atau "_id"
async def test_post_operator_idempotent_replay(client, world): ... # kunci sama -> body sama, satu dokumen
async def test_require_estate_role_unit(world): ...            # owner lolos; pengelola_admin aktif lolos; berakhir/kedaluwarsa -> 403; estate org B -> 404
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_manager_setup_api.py tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi**

Router hanya memanggil service/queries dan `deps.ctx_of`. G1 berlaku; router tidak mengimpor `platform_data.repo`.

Tulis: `idempotency.execute` dengan `fn(session)` yang memanggil service dan mengembalikan `(status, dto.model_dump(mode="json"))`. Audit legacy setelah commit memakai `audit_safe`.

Probe `estate_admin` ditambah di `g10_probes.py` walau belum ada rute ber-label itu (dipakai Task 9).

- [ ] **Step 4: Jalankan uji dan snapshot G17**

Run: perintah Step 2, lalu perintah snapshot AGENTS §3.7, lalu `tests_estate` penuh.
Expected: PASS. G17 hanya penambahan (tidak memutus).

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate/api backend/estate/adapters/staff_auth.py backend/tests_estate quality/openapi-estate.json
git commit -m "feat(estate): rute setup kawasan (cakupan, operator, rekening, buku, ketentuan, staf, aktivasi)"
```

---

### Task 6: Koleksi B, batas izin peran, adapter unit/BAST/pelanggan

**Files:**
- Create: `backend/estate/identity/household_models.py`, `backend/estate/identity/roles.py`, `backend/estate/adapters/handover.py`, `backend/estate/adapters/customers.py`, `backend/tests_estate/test_identity_household_schema.py`, `backend/tests_estate/test_identity_roles.py`
- Modify: `backend/estate/spec_modules.py`, `backend/estate/adapters/units.py`, `backend/estate/adapters/ALLOWLIST`, `backend/estate/identity/design_card.md`, `quality/schema-snapshot.json`

**Interfaces:**
- Produces, spec di `household_models.py` (semua indeks diawali `org_id`; R7):

  | Spec (koleksi) | Model, field pokok | Indeks | Status (`initial` → transisi) |
  |---|---|---|---|
  | `PERSONS` (`persons`, org-level) | `Person{full_name, phone_e164?: ^\+[1-9][0-9]{7,14}$, email?, is_minor, birth_year?, guardian_person_ids[], customer_id?, portal_user_id?, deceased_at?, merged_into?}` | `uq_persons_phone` unik bisnis parsial `phone_e164 $type string`; `uq_persons_customer` unik parsial; `legacy_refs customer` | — |
  | `OWNERSHIPS` (`unit_ownerships`, estate) | `UnitOwnership{unit_id, basis, handover_id?, deal_id?, parties[{person_id, role: owner/co_owner, share_bp?}] ≥1, valid_from (date), valid_to?, status, evidence_file_ids[], verified_by_user_id?}` | `uq_ownership_unit_open` (`unit_id`) unik parsial `status $in [active, disputed]`; `uq_ownership_handover` unik bisnis parsial string; `legacy_refs unit, handover` | `{pending_verification, active}`; `pending_verification→active`, `active→ended/disputed`, `disputed→active` |
  | `HOUSEHOLDS` (`households`, estate) | `Household{unit_id, unit_code, ownership_id, status, occupancy: owner_occupied/rented/vacant/unknown, bill_to{type: owner/tenant, person_id, name_snapshot}, ipl_start_period, onboarding{source: bast_live/bast_backfill/manual, invite_batch_id?}, emergency_contacts[{name, phone_e164, relation}] ≤10, started_on, ended_on?, status_reason?, status_event_id?}` | `uq_households_unit_open` (`unit_id`) unik bisnis parsial `status $in [pending_activation, active, suspended]`; `ix_households_estate_status`; `legacy_refs unit` | `{pending_activation}`; `pending_activation→active/suspended/ended`, `active→suspended/ended`, `suspended→active/ended`. Patchable: `ownership_id`, `occupancy`, `emergency_contacts`, `onboarding` |
  | `INVITE_BATCHES` (`invite_batches`, estate) | `InviteBatch{household_ids[1..500], requested_by, status, sent_count}` | `uq_invite_batches_id` (`id`) unik bisnis; `ix_invite_batches_status` | `{draft}`; `draft→sending→sent` |
  | `MEMBERS` (`household_members`, estate) | `HouseholdMember{household_id, unit_id, person_id, role: owner/co_owner/adult_member/minor/tenant_lead/tenant_member/helper, resides, permissions[] ⊆ roles.PERMISSIONS, valid_from?, valid_until?, lease_ref?, invite{status: pending/accepted/expired/revoked, expires_at, invited_by: ActorRef, invited_by_member_id?, accepted_at?}, status, revoked_at?, revoked_by?: ActorRef, revoked_reason?, purge_after?}` | `uq_members_open` (`household_id`, `person_id`) unik bisnis parsial `status $in [invited, active]`; `ix_members_person` (`person_id`, `status`); `ttl_members_purge` (`purge_after`) | `{invited}`; `invited→active/expired/revoked`, `active→revoked/expired`. Patchable: `permissions`, `valid_until`, `valid_from`, `invite`, `revoked_reason`, `purge_after`, `revoked_at`, `revoked_by` |
  | `OCCUPANCY` (`occupancy_periods`, estate) | `OccupancyPeriod{household_id, unit_id, occupant_type: owner/tenant, starts_on, ends_on?, status}` | `uq_occupancy_open` (`unit_id`) unik bisnis parsial `status=open` | `{open}`; `open→closed` |
  | `CONSENTS` (`consent_records`, org-level, append-only) | `ConsentRecord{person_id, given_by_person_id, purpose: pdp_resident_app/guardian_minor, text_version, action: given/withdrawn, channel: app/staff, evidence{ip_hash?, device_id?, file_id?}, at}` | `uq_consent_event` (`person_id`, `purpose`, `at`) unik bisnis | — |
  | `DEVICES` (`app_devices`, org-level) | `AppDevice{portal_user_id, device_id: ^[A-Za-z0-9_-]{8,64}$, platform: web/android/ios, name ≤60, refresh_hash, refresh_family, refresh_rotated_at, step_up_at?, step_up_method?: otp/staff_code, step_up_ref?, last_seen_at, idle_expires_at, status, revoked_at?, revoked_by?: self/owner/manager/refresh_reuse/logout}` | `uq_devices_user_device` (`portal_user_id`, `device_id`) unik bisnis parsial `status=active`; `uq_devices_refresh` (`refresh_hash`) unik `global_scope` | `{active}`; `active→revoked`. Patchable: `refresh_*`, `step_up_*`, `last_seen_at`, `idle_expires_at`, `name` |
  | `PENDING_LINKS` (`estate_pending_links`, org-level, R18) | `PendingLink{handover_id, unit_id, project_id, cluster_id?, reason: no_scope/no_party_phone/conflict, detail?, status}` | `uq_pending_handover` (`handover_id`) unik bisnis; `ix_pending_project_status` | `{open}`; `open→resolved` |

  Nilai `basis` (`unit_ownerships`): `bast_developer`, `ajb_resale`, `waris`, `hibah`, `lelang`, `koreksi`.

- Produces, `roles.py` (murni):
  - `PERMISSIONS = ("bills.view", "bills.pay", "members.manage", "guests.invite", "sos.send")`.
  - `OWNER_ROLES = frozenset({"owner", "co_owner"})`; `INVITABLE_ROLES = frozenset({"co_owner", "adult_member", "tenant_lead", "tenant_member", "helper"})`; `TIME_BOUND_ROLES = frozenset({"tenant_lead", "tenant_member", "helper"})`.
  - `role_bounds(role: str, *, resides: bool, bill_to_type: str) -> frozenset[str]`.
  - `can_manage(actor_role: str, target_role: str) -> bool`.
- Produces, adapter:
  - `units`: `UnitRef(id, code, project_id, cluster_id)`, `get_unit(org_id, unit_id) -> UnitRef | None`, `list_units(org_id, project_id, cluster_id: str | None = None) -> list[UnitRef]`.
  - `handover`: `HandoverRef(id, org_id, unit_id, project_id, deal_id, customer_id, buyer_name, buyer_phone, state, handed_over_at, issued_at, cancelled_at)`, `from_doc(doc: Mapping) -> HandoverRef`, `get_handover(org_id, hid) -> HandoverRef | None`, `for_units(org_id, unit_ids: list[str], state: str) -> list[HandoverRef]`.
  - `customers`: `Party(name, phone_e164, customer_id)`, `buyer_party(org_id, *, customer_id, deal_id, fallback_name, fallback_phone) -> Party` (nomor dinormalisasi `core_utils.normalize_phone_e164`; kosong → `None`).
  - ALLOWLIST + `module core_utils`, `collection units`, `collection unit_handovers`, `collection customers`, `collection deals`.

Batas izin (R5 §4.1, dipersempit ke `PERMISSIONS`):

| Peran | `bills.view`/`bills.pay` | `members.manage` | `guests.invite` | `sos.send` |
|---|---|---|---|---|
| `owner`, `co_owner` | bila `bill_to_type == "owner"` | ✓ | bila `resides` | ✓ |
| `adult_member` | `bills.view` saja | — | ✓ | ✓ |
| `minor` | — | — | — | ✓ |
| `tenant_lead` | bila `bill_to_type == "tenant"` | ✓ | ✓ | ✓ |
| `tenant_member` | — | — | ✓ | ✓ |
| `helper` | — | — | — | ✓ |

`can_manage`:
- `owner`/`co_owner` mengelola semua peran kecuali `owner`.
- `tenant_lead` mengelola `tenant_member` dan `helper`.
- Selain itu `False`.

- [ ] **Step 1: Tulis uji yang gagal**

```python
# test_identity_household_schema.py
@pytest.mark.parametrize("name", [...9 koleksi B...])
async def test_validator_rejects_stray_field(name): ...
async def test_one_open_household_per_unit(): ...         # dua pending_activation unit sama -> Duplicate; ended + baru -> OK
async def test_one_open_membership_per_person(): ...
async def test_device_refresh_hash_unique_global(): ...
async def test_insert_status_must_be_initial(): ...       # households "active" langsung -> IllegalTransition
# test_identity_roles.py
def test_bounds_table(): ...                               # tabel di atas, termasuk resides=False menghapus guests.invite pemilik
@given(role=st.sampled_from(ROLES), resides=st.booleans(), bt=st.sampled_from(["owner","tenant"]))
def test_bounds_subset_of_permissions(role, resides, bt): assert role_bounds(role, resides=resides, bill_to_type=bt) <= set(PERMISSIONS)
def test_can_manage(): ...
# adapter (test_identity_household_schema.py)
async def test_buyer_party_prefers_customer_and_normalizes(world): ...
async def test_handover_from_doc_and_for_units(world): ...
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_identity_household_schema.py tests_estate/test_identity_roles.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi**

- Model dan spec sesuai tabel.
- Validator `Person`: `is_minor ⇒ guardian_person_ids` tidak kosong, lewat `model_validator`. Penulis juga memeriksanya (tidak tertuang di `$jsonSchema`).
- Tambah `"estate.identity.household_models"` ke `SPEC_MODULES`.
- Kartu desain: satu bagian per koleksi (PII: `persons.phone_e164`, `email`, `emergency_contacts`; retensi anggota penyewa/ART 1 tahun via `purge_after`).

- [ ] **Step 4: Jalankan uji, snapshot G16, suite penuh**

Run: perintah Step 2, perintah snapshot AGENTS §3.7, `tests_estate` penuh.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate quality/schema-snapshot.json
git commit -m "feat(estate): koleksi orang, kepemilikan, rumah tangga, anggota, perangkat; batas izin peran; adapter BAST/pelanggan"
```

---

### Task 7: Perubahan legacy #2: hook BAST tanpa transaksi

**Files:**
- Modify: `backend/handover_engine.py`, `backend/indexes.py`, `backend/estate/public_api.py`, `scripts/gates/g03_legacy_touch_estate.py`, `scripts/gates/tests/test_gate_g03.py`
- Create: `backend/tests_estate/test_handover_hook.py`, `backend/tests_estate_standalone/test_handover_hook_standalone.py`
- Modify: `quality/ratchet-baseline.json`, `quality/ratchet-log.md` (bila angka turun)

**Interfaces:**
- Consumes: `outbox.publish_standalone` (Task 1), `flags.is_enabled`, `tx.available`.
- Produces:
  - `public_api.HOOK_TIMEOUT_S = 2.0`.
  - `async public_api.record_handover_event(handover: Mapping, state: str) -> None`: tidak pernah melempar. Menerbitkan topik `handover.{state}` dengan `dedup_key=f"handover:{id}:{state}"`, `aggregate={"type": "unit_handover", "id": id}`, `payload={"handover_id", "unit_id", "source": "hook"}`. Hanya bila `state ∈ {"issued", "cancelled"}`, `tx.available()`, dan `flags.is_enabled(org_id)`.
  - `handover_engine.BUSINESS_TZ = "Asia/Jakarta"`; `today_str(now: datetime | None = None) -> str`.
  - `handover_engine.duplicate_issued_units(org: str | None = None) -> list[dict]`.
  - `indexes`: unik parsial `uq_handover_unit_issued` di `unit_handovers` (`org_id`, `unit_id`), `partialFilterExpression={"state": "issued"}`. Gagal (ada duplikat) → log peringatan dengan jumlah grup dari `duplicate_issued_units`, tidak melempar.
  - G3: `ALLOWED_IMPORTERS` + `"backend/handover_engine.py"`.

- [ ] **Step 1: Tulis uji yang gagal**

```python
# tests_estate/test_handover_hook.py (estate menyala untuk org A)
async def test_issue_and_cancel_publish_events(world, bast_unit): ...  # issue -> event handover.issued; cancel -> handover.cancelled; dedup sesuai
async def test_issue_replay_does_not_duplicate_event(world, bast_unit): ...
async def test_hook_exception_never_breaks_bast(world, bast_unit, monkeypatch): ... # publish_standalone melempar RuntimeError -> issue() tetap mengembalikan dokumen BAST
async def test_hook_timeout_bounded(world, bast_unit, monkeypatch): ...  # publish_standalone tidur 5 s -> issue() selesai < 3 s
async def test_hook_noop_when_estate_disabled(world, bast_unit): ...
async def test_cancel_is_cas(world, bast_unit): ...       # gather 2× cancel -> tepat satu sukses, satu ValueError
async def test_duplicate_issue_race_returns_replay(world, bast_unit): ... # gather 2× issue -> satu dokumen, satu replay
def test_today_str_uses_jakarta_date():
    from datetime import UTC, datetime
    assert he.today_str(datetime(2026, 1, 31, 16, 30, tzinfo=UTC)) == "2026-01-31"   # 23:30 WIB
    assert he.today_str(datetime(2026, 1, 31, 17, 30, tzinfo=UTC)) == "2026-02-01"   # 00:30 WIB
# tests_estate_standalone/test_handover_hook_standalone.py
async def test_bast_issue_without_replica_set_succeeds_no_event(app_sa, unit_sa): ... # issue OK, pd_outbox_events kosong, tidak ada log exception dari hook
```

`bast_unit` = fixture: unit uji milik org A dengan `deal_id` + `customers` bernomor HP, dibuat di `estate_world` helper `make_bast_unit(org, project_id, cluster_id=None, phone=...)`. Data legacy ditulis langsung oleh kode uji. BAST diterbitkan dengan `he.issue(org, unit_id, actor, override=True, override_reason="uji otomatis F2")`.

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_handover_hook.py -q -p no:cacheprovider`, lalu `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone/test_handover_hook_standalone.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi**

`handover_engine`:
- `_estate_event(doc, state)`: `try:` impor malas `from estate import public_api` lalu `await public_api.record_handover_event(doc, state)`; `except Exception: logger.exception(...)`. Dipanggil setelah semua tulis legacy di `issue()` (sebelum `return doc`) dan di `cancel()` (dengan dokumen hasil baca ulang). Tidak dipanggil untuk jalur replay.
- `issue()`: tangkap `DuplicateKeyError` pada `insert_one` → kembalikan `{**await active_handover(org, unit_id), "replay": True}`.
- `cancel()`: `update_one({"id": hid, "org_id": org, "state": ISSUED}, …)`; `matched_count == 0` → `ValueError(f"{doc.get('number')} sudah dibatalkan sebelumnya.")` sebelum menyentuh `units`.
- `today_str` memakai `ZoneInfo(BUSINESS_TZ)`.

`public_api.record_handover_event`:
- `asyncio.wait_for(_record(...), HOOK_TIMEOUT_S)`;
- `except BaseException` selain `CancelledError` milik pemanggil → `log.exception`, kembali `None`. `asyncio.TimeoutError` dicatat sebagai peringatan.

- [ ] **Step 4: Jalankan uji + suite legacy BAST**

Run: perintah Step 2, lalu `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider` (memuat `test_portal_scope.py` yang menyentuh BAST), lalu `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider`, lalu `python3 -m pytest scripts/gates/tests/test_gate_g03.py -q` dan `python3 scripts/gates/run.py`.
Expected: PASS. Bila G11 untuk `handover_engine.py` turun, `--write-baseline`.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/handover_engine.py backend/indexes.py backend/estate/public_api.py scripts/gates backend/tests_estate/test_handover_hook.py backend/tests_estate/estate_world.py backend/tests_estate_standalone/test_handover_hook_standalone.py quality/ratchet-baseline.json quality/ratchet-log.md
git commit -m "feat(legacy-bast): hook record_handover_event tanpa transaksi, cancel CAS, tanggal lokal (perubahan #2)"
```

---

### Task 8: BAST → rumah tangga: handler, tautan tertunda, rekonsiliasi

**Files:**
- Create: `backend/estate/identity/household_service.py`, `backend/estate/identity/member_service.py`, `backend/estate/handler_modules.py`, `backend/tests_estate/test_handover_households.py`
- Modify: `backend/estate/public_api.py` (muat `HANDLER_MODULES`), `backend/estate/jobs.py`, `backend/estate/identity/queries.py`, `backend/platform_data/bizdate.py` (`next_period`), `backend/estate/api/manager_v1.py` (bangunkan rekonsiliasi setelah *enable*), `backend/tests_estate/test_estate_boot.py` (daftar job)

**Interfaces:**
- Consumes: adapter Task 6, spec B, `flags.get(org)["estate"]["enabled_at"]`.
- Produces:
  - `bizdate.next_period(period: str) -> str`.
  - `household_service.on_handover_issued(event, session)` (handler `handover.issued` / `identity.on_handover_issued`).
  - `household_service.on_handover_cancelled(event, session)` (handler `handover.cancelled` / `identity.on_handover_cancelled`).
  - `household_service.on_scope_created(event, session)` (handler `scope.created` / `identity.relink_pending`, R20).
  - `household_service.ipl_start_period(handed_over_on: str, go_live_period: str | None) -> str` = `max(next_period(period_of(handed_over_on)), go_live_period or "")`.
  - `member_service.invite_owner(ctx, household: dict, person_id: str, *, invited_by: ActorRef, session) -> dict`: member `owner`, `resides=True`, izin = `role_bounds("owner", resides=True, bill_to_type="owner")`, `invite.expires_at = now + 72 jam`. Menerbitkan `member.invited` (`dedup_key=f"member.invited:{member_id}:1"`). Lewati bila sudah ada keanggotaan terbuka. Undangan yang kedaluwarsa diulang lewat batch undangan Task 9 (koreksi tinjauan akhir F2, I-1).
  - `queries.find_active_scope(ctx_org, project_id, cluster_id) -> dict | None` (cluster dulu, lalu `"*"`).
  - `jobs.JOB_IDS` + `"estate_handover_reconcile"` (interval 15 menit); `jobs.reconcile_handovers_once(org_id) -> int`; `jobs.wake_reconcile()`.
  - `estate/handler_modules.py`: `HANDLER_MODULES: tuple[str, ...] = ("estate.identity.household_service",)`; `public_api` mengimpornya seperti `SPEC_MODULES` (galat dicatat).

Algoritme `on_handover_issued` (satu transaksi, aktor `ActorRef(type="system", id="handover")`):
1. `h = handover.get_handover(org, payload.handover_id)`. `None` atau `state != "issued"` → selesai.
2. `unit = units.get_unit(org, h.unit_id)`. Cakupan = `find_active_scope(...)`. Tidak ada → upsert tautan `no_scope`, selesai.
3. `party = customers.buyer_party(...)`. `party.phone_e164 is None` → tautan `no_party_phone`, selesai.
4. Orang: cari `persons` dengan `phone_e164`. Tidak ada → insert (dengan `customer_id`). Ada dengan `customer_id` lain yang bukan `None` → tautan `conflict`, selesai.
5. `unit_ownerships` dengan `handover_id` sudah ada → selesai (idempoten).
6. Rumah tangga terbuka di unit:
   - tidak ada → lanjut;
   - `suspended` → R13;
   - `pending_activation`/`active` dengan kepemilikan lain → tautan `conflict`, selesai.
7. Insert kepemilikan `active` (`basis="bast_developer"`, `valid_from=h.handed_over_at`, pihak `[{person_id, role: "owner"}]`).
8. Insert rumah tangga `pending_activation`:
   - `ipl_start_period` dihitung dengan `ipl_start_period()`;
   - `bill_to={"type": "owner", ...}`;
   - `occupancy="unknown"`;
   - `started_on=h.handed_over_at`;
   - `onboarding.source` menurut R12.
9. Bila `bast_live` → `invite_owner`.
10. Tautan `open` untuk BAST itu → `resolved`.

`on_handover_cancelled`:
- Kepemilikan `handover_id` → `active→ended` (`valid_to` = tanggal lokal batal).
- Rumah tangga terbuka dengan `ownership_id` itu → `suspended` (`status_reason="handover_cancelled"`, `status_event_id=event.id`).
- Anggota non-pemilik `invited`/`active` → `revoked` (`revoked_reason="handover_cancelled"`).
- Tidak ada kepemilikan → tautan `open` → `resolved` (`detail="dibatalkan"`).

Rekonsiliasi, per org menyala:
- Unit di semua cakupan aktif → `handover.for_units(…, "issued")`. Yang belum punya kepemilikan dan belum punya tautan `open` → `outbox.publish` (`dedup_key=f"handover:{id}:issued"`, `source="reconcile"`).
- `for_units(…, "cancelled")` yang kepemilikannya masih `active` → `handover.cancelled`.
- Maksimal 100 publish per transaksi.
- `manager_v1.estate_enable` memanggil `jobs.wake_reconcile()` setelah commit.

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_live_bast_creates_household_and_owner_invite(hh_world): ... # person, ownership active, household pending_activation, bast_live, member owner invited, event member.invited
async def test_ipl_start_period_month_after_local_bast(hh_world): ...    # handed_over_at "2026-01-31" -> "2026-02"
async def test_go_live_period_later_wins(hh_world): ...                  # go_live "2026-06", BAST 2026-01-31 -> "2026-06"
async def test_unscoped_bast_pending_then_relinked_as_backfill(hh_world): ... # tautan no_scope; create_scope -> resolved; household bast_backfill tanpa anggota
async def test_old_bast_via_reconcile_is_backfill_no_invite(hh_world): ...    # BAST sebelum enable -> reconcile_handovers_once -> household backfill, 0 anggota
async def test_missing_phone_pending_link(hh_world): ...
async def test_cancel_suspends_and_revokes_non_owner(hh_world): ...      # tambah adult_member active via service; cancel -> household suspended, adult revoked, owner tetap
async def test_reissue_same_owner_reactivates(hh_world): ...             # owner active -> issue ulang -> household sama active, ownership_id baru
async def test_reissue_other_buyer_ends_old_household(hh_world): ...     # household lama ended, baru pending_activation
async def test_handler_twice_single_effect(hh_world): ...                # panggil on_handover_issued 2× (transaksi terpisah) -> satu ownership/household/member
async def test_missed_hook_caught_by_reconcile(hh_world): ...            # hapus event handover.issued (M-13) -> reconcile menerbitkan ulang -> household ada
```

`hh_world` = fixture di `test_handover_households.py`: kawasan org A aktif + cakupan + estate menyala, memakai helper Task 7 (`make_bast_unit`).

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_handover_households.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai algoritme di atas. Handler didaftarkan dengan `@outbox.handler(topic, name)` saat modul dimuat.

- [ ] **Step 4: Jalankan uji, suite estate penuh, suite standalone**

Run: perintah Step 2, `tests_estate` penuh, `tests_estate_standalone` penuh.
Expected: PASS. Daftar job di `test_estate_boot.py` memuat `estate_handover_reconcile`.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/platform_data/bizdate.py backend/tests_estate
git commit -m "feat(estate): BAST membentuk rumah tangga lewat cakupan, tautan tertunda, rekonsiliasi BAST lama"
```

---

### Task 9: Batch undangan dan rute rumah tangga pengelola

**Files:**
- Create: `backend/estate/api/manager_households_v1.py`, `backend/tests_estate/test_manager_households_api.py`
- Modify: `backend/estate/identity/household_service.py`, `backend/estate/identity/queries.py`, `backend/estate/api/__init__.py`, `backend/estate/api/deps.py`, `backend/tests_estate/estate_world.py` (rumah tangga di dunia uji), `backend/tests_estate/g10_probes.py` (`fill_values`: `hid`, `batch_id`), `quality/openapi-estate.json`

**Interfaces:**
- Consumes: `member_service.invite_owner` (Task 8), `deps.require_estate_role` (Task 5).
- Produces:
  - `household_service.create_invite_batch(ctx, estate_id, household_ids: list[str], *, session) -> dict`. Tolak dengan `InvalidRequest("…", invalid_ids=[...])` (422) rumah tangga yang bukan milik kawasan, bukan `pending_activation`, atau sudah punya undangan pemilik terbuka. Koreksi tinjauan akhir F2 (I-1): syarat `bast_backfill` dihapus, jadi batch juga mengundang ulang pemilik yang undangannya (72 jam, BAST live atau batch lama) kedaluwarsa; `HouseholdOut.owner_invite_open` menandai rumah tangga yang masih punya anggota pemilik terbuka.
  - `household_service.send_invite_batch(ctx, estate_id, batch_id) -> dict`. Dapat dilanjutkan:
    - tx `draft→sending` (dilewati bila sudah `sending`);
    - satu tx per rumah tangga: lewati bila sudah ada pemilik terbuka; `invite_owner` + patch `onboarding.invite_batch_id`;
    - tx `sending→sent` dengan `sent_count`.
  - `household_service.suspend_household(ctx, hid, reason, version, *, session)` (koreksi tinjauan akhir F2, I-2: hanya dari `active`; `pending_activation` → `IllegalTransition`, karena rumah tangga itu tidak bisa dihidupkan lagi); `reinstate_household(...)` (`suspended→active` hanya bila ada anggota pemilik `active`, selain itu `InvalidRequest`).
  - `queries.list_households(ctx, estate_id, *, status: str | None, cursor: str | None, limit: int) -> Page`, dengan `Page = {"items": [...], "next_cursor": str | None}` dan urutan `id` naik.
  - `queries.household_detail(ctx, hid) -> dict | None`.
  - `queries.list_pending_links(ctx_org, project_id, status="open") -> list`.
  - `queries.household_estate_id(org_id, hid) -> str | None`.
  - `deps.require_household_staff(*roles) -> Callable[..., Awaitable[EstateStaff]]`: seperti `require_estate_role`, untuk path `/api/manager/v1/households/{hid}`; `estate_id` dari `queries.household_estate_id`; tidak ditemukan atau org lain → 404.
  - `failpoints` baru: `"invite_batch.after_household"`.

Rute (prefix `/api/manager/v1`; `x-money: False`; tulis Idem ✓):

| Metode, path | x-authz | x-scope | Catatan |
|---|---|---|---|
| `GET /estates/{eid}/pending-links` | estate_admin (`pengelola_admin`) | estate | `[{id, handover_id, unit_code?, reason, detail, created_at}]` |
| `POST /estates/{eid}/invite-batches` | estate_admin | estate | `{household_ids}` → batch. Juga jalan undang ulang pemilik yang undangannya kedaluwarsa (I-1) |
| `POST /estates/{eid}/invite-batches/{batch_id}/send` | estate_admin | estate | `{}` → batch |
| `GET /estates/{eid}/households?status&cursor&limit` | estate_admin | estate | `limit` 1..100, bawaan 50 |
| `GET /households/{hid}` | estate_admin | estate | anggota dengan `phone_masked` |
| `POST /households/{hid}/suspend` · `/reinstate` | estate_admin | estate | `{reason (≥10), version}` |

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_batch_flow_invites_owners(client, world_bf): ...     # 3 household backfill -> batch draft -> send -> sent, sent_count 3, 3 owner invited
async def test_batch_rejects_live_or_foreign_household(client, world_bf): ... # 422 invalid_ids
async def test_batch_resume_after_crash(client, world_bf, failpoint): ...    # failpoint setelah household ke-1 -> status sending; send lagi -> sent, total 3 undangan (tanpa ganda)
@pytest.mark.concurrency("manager.v1.invite-batches.send")
async def test_concurrent_send_no_duplicate_invites(client, world_bf): ...    # gather 5 send (kunci beda) -> undangan pemilik tepat 3
async def test_households_list_pagination(client, world_bf): ...
async def test_household_detail_masks_phone(client, world_bf): ...    # "+62812****7890"; tanpa phone_e164 polos
async def test_suspend_reinstate_rules(client, world_bf): ...         # reinstate tanpa owner active -> 422
async def test_pending_links_listed_by_estate_project(client, world_bf): ...
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_manager_households_api.py tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces.

Dunia uji (`estate_world.py`):
- kawasan aktif per org (cakupan, operator, buku, ketentuan, kontak, `go_live_period`);
- org A: dua unit BAST → `rumah tangga 1` dan `rumah tangga 2`;
- org B: satu unit BAST (unit, deal, customer milik org B ditulis kode uji);
- dispatch outbox;
- simpan `household_ids` dan `member_ids` di `OrgWorld`.

- [ ] **Step 4: Jalankan uji, snapshot G17, suite penuh**

Run: perintah Step 2, perintah snapshot AGENTS §3.7, `tests_estate` penuh.
Expected: PASS (walker memeriksa `estate_admin` dengan `hid`/`batch_id`).

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate quality/openapi-estate.json
git commit -m "feat(estate): batch undangan backfill dan rute rumah tangga pengelola"
```

---

### Task 10: Auth warga: OTP/kode staf, perangkat, refresh berputar, *step-up*, app-config

**Files:**
- Create: `backend/estate/adapters/identity.py`, `backend/estate/identity/tokens.py`, `backend/estate/identity/auth_service.py`, `backend/estate/api/deps_resident.py`, `backend/estate/api/resident_auth_v1.py`, `backend/tests_estate/test_resident_auth.py`, `backend/tests_estate_standalone/test_resident_standalone.py`
- Modify: `backend/estate/adapters/ALLOWLIST` (`module portal_otp`, `module runtime_config`, `collection portal_users`; uji mengimpor `portal_security` langsung, bukan lewat adapter), `backend/estate/api/__init__.py`, `backend/tests_estate/estate_world.py` (warga + perangkat), `backend/tests_estate/g10_probes.py` (`resident`, `device_cookie`, `did`), `.github/CODEOWNERS` (`backend/estate/api/deps_resident.py`, `backend/estate/adapters/identity.py`), `quality/openapi-estate.json`

**Interfaces:**
- Consumes: Task 3 (`portal_otp`), Task 6 (`DEVICES`), Task 1 (errors).
- Produces, adapter `identity` (setiap `HTTPException` legacy diterjemahkan ke `PDError`):
  - `instance_org_id() -> str`; `demo_mode() -> bool`.
  - `LoginRef(portal_user_id, org_id, name, phone_e164)`.
  - `find_login(org_id, phone) -> LoginRef | None`; `get_login(org_id, portal_user_id) -> LoginRef | None` (aktif saja); `ensure_login_for_invite(org_id, phone, name) -> LoginRef`.
  - `check_otp_request_limits(ip, phone)`, `check_otp_verify_limits(ip)`: 429 legacy → `RateLimited`.
  - `OtpIssue(dev_code: str | None, deliver: Callable[[], Awaitable[None]] | None)`.
  - `async otp_issue(org_id, login: LoginRef | None, purpose) -> OtpIssue`. Logika = `portal_router.request_otp`: konfigurasi WA dibaca untuk setiap permintaan; kode hanya diterbitkan bila login ada dan (`demo` atau `deliverable`); `dev_code` hanya bila `simulated` dan `demo`.
  - `VerifyResult(method: Literal["otp", "staff_code"], challenge_id: str | None, reason: str | None)`.
  - `async otp_verify(org_id, portal_user_id, code, purpose) -> VerifyResult`. Gagal → `InvalidCode`; `"master"` dipetakan ke `"otp"`.
  - `async issue_staff_code(org_id, portal_user_id, staff: StaffUser, purpose, reason) -> StaffCode(id, code, expires_at)`.
- Produces, `tokens` (env `APP_TOKEN_SECRET` < 32 karakter → `ConfigMissing`; HS256):
  - `ACCESS_TTL_SECONDS = 900`.
  - `mint_access(*, org_id, portal_user_id, device_doc_id, now) -> str`, klaim `{sub, org_id, did, type: "resident_app", iat, exp}`.
  - `decode_access(token) -> AccessClaims(sub, org_id, did, exp)`: `type` lain → `Unauthenticated`.
  - `new_refresh(device_doc_id) -> tuple[str, str]` (token, sha256 hex); `split_refresh(token) -> tuple[str, str] | None`.
- Produces, `auth_service`:
  - `IDLE_DAYS = 30`; `STEP_UP_SECONDS = 300`.
  - `SessionOut(access_token, expires_in, refresh_token, device_doc_id)`.
  - `login(org_id, login: LoginRef, device: DeviceIn) -> SessionOut`: perangkat aktif `(portal_user_id, device_id)` diputar dengan `refresh_family` baru; bila tidak ada, insert.
  - `refresh(org_id, token) -> SessionOut` (R9).
  - `logout(org_id, token) -> None` (tidak pernah galat).
  - `revoke_device(ctx, device_doc_id, by) -> None`.
  - `list_devices(org_id, portal_user_id) -> list`.
  - `verify_step_up(org_id, *, portal_user_id, device_doc_id, code) -> datetime`: set `step_up_at`, `step_up_method`, `step_up_ref`. Bila `staff_code` → publish `step_up.staff_code_used` (`dedup_key=f"step_up:{challenge_id}"`, payload `{portal_user_id, reason}`).
- Produces, `deps_resident`:
  - `ResidentPrincipal(org_id, portal_user_id, device_doc_id, login: LoginRef, step_up_at: datetime | None, step_up_method: str | None)`.
  - `require_resident(request) -> ResidentPrincipal`: Bearer → `decode_access` → perangkat `active`, `idle_expires_at > now`, `portal_user_id` cocok → `get_login` aktif. Selain itu 401 `unauthenticated` dengan header `WWW-Authenticate: Bearer`.
  - `resident_gate(write: bool)`: readiness per org token.
  - `public_gate(write: bool)`: readiness org instance.
  - `require_resident_idempotency(route) -> IdemRequest` (`actor_key=f"resident:{portal_user_id}"`, penanda `_pd_idempotency`).
  - `require_step_up(principal)`: `now - step_up_at ≤ 300 s`, selain itu `StepUpRequired`.

Rute (prefix `/api/resident/v1`; `x-money: False`; tanpa Idem kecuali disebut):

| Metode, path | x-authz | x-scope | Body → respons |
|---|---|---|---|
| `GET /app-config` | public | none | `{demo_allowed, estate_enabled, api_version: "v1", estate: {name, emergency_numbers[]} \| null}` (R19). `demo_allowed = demo_mode() and host ∈ {localhost, 127.0.0.1, ""} ∪ ^(demo\|trial)\.` dari header `Host` tanpa port |
| `POST /auth/otp/request` | public | none | `{phone}` → selalu 200 `{sent: true, masked, dev_code, message}`; gerbang baca `estate_disabled` |
| `POST /auth/otp/verify` | public | none | `{phone, code, device{device_id, platform, name}}` → `{access_token, expires_in: 900, profile{name, phone_masked}}` + `Set-Cookie rdg_refresh` |
| `POST /auth/refresh` | device_cookie | none | — → seperti verify, cookie diputar |
| `POST /auth/logout` | device_cookie | none | — → 204, cookie dihapus |
| `POST /auth/step-up/request` | resident | account | — → `{sent: true, dev_code, message}` |
| `POST /auth/step-up/verify` | resident | account | `{code}` → `{step_up_until}` |
| `GET /me/devices` · `DELETE /me/devices/{did}` | resident | account | `did` milik akun lain → 404 |

Pesan `otp/request` sama untuk nomor terdaftar dan tidak: "Bila nomor terdaftar, kode dikirim lewat WhatsApp. Belum menerima? Minta kode masuk ke pengelola kawasan."

Probe G10:
- `resident`: tanpa token → 401; token warga org B pada `did` org A → 404.
- `device_cookie`: tanpa cookie → 401.

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_otp_request_uniform_for_unknown_phone(client, world): ... # body sama kecuali "masked"; dev_code None; portal_users dan portal_otps tidak bertambah
async def test_login_with_staff_code_creates_device(client, world): ...  # kode staf purpose login via adapter -> 200, cookie flags (HttpOnly, SameSite=Strict, Path), app_devices active
async def test_step_up_code_cannot_login(client, world): ...
async def test_access_token_dies_with_device(client, world): ...         # cabut perangkat (DELETE /me/devices/{did} dari perangkat kedua) -> token lama 401
async def test_refresh_rotates_and_reuse_revokes(client, world): ...     # refresh OK; token lama dipakai lagi -> 401 + perangkat revoked; token baru ikut 401
async def test_parallel_refresh_one_wins(client, world): ...             # gather 5 -> tepat 1×200; perangkat akhirnya revoked
async def test_idle_expired_device_refused(client, world): ...
async def test_step_up_with_staff_code_sets_window(client, world): ...   # 200, step_up_until ≈ now+300; event step_up.staff_code_used
async def test_step_up_login_code_refused(client, world): ...            # kode staf purpose login -> 400 invalid_code
async def test_missing_app_token_secret_503(client, world, monkeypatch): ... # verify -> 503 config_missing; /api/health tetap 200
async def test_portal_token_rejected_and_vice_versa(client, world): ...  # create_portal_token -> resident 401; resident token -> /api/portal/me 401 (§14)
async def test_invite_only_login_sees_no_buyer_data_in_portal(client, world): ... # login portal hasil ensure_portal_user_for_invite -> /api/portal/overview data [] ; tidak ada customers/portal_users baru (§14)
async def test_app_config_demo_allowed_matrix(client, monkeypatch): ...  # DEMO_MODE x Host: (true, demo.x)->true, (true, app.x)->false, (false, localhost)->false
async def test_estate_disabled_routes_503_app_config_200(client, world): ...
# tests_estate_standalone/test_resident_standalone.py
async def test_resident_routes_without_replica_set(app_sa): ... # app-config 200 estate_enabled false; otp/verify 503 (replica_set_required atau estate_disabled); /api/health 200
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_resident_auth.py tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider` dan suite standalone untuk berkas barunya.
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces dan R3, R4, R9.

- Rute publik mengambil IP dari `request.client.host`.
- Cookie disetel di router (`JSONResponse.set_cookie`), bukan di service.
- `refresh`/`logout` membaca cookie `rdg_refresh` saja; body diabaikan.
- Dunia uji: dua warga org A (pemilik `rumah tangga 1` dan `rumah tangga 2`) dan satu warga org B mendapat login dan perangkat:
  - login lewat adapter `ensure_login_for_invite`, `issue_staff_code` + rute `otp/verify`;
  - token disimpan di `OrgWorld.residents`.
  Keanggotaan diaktifkan di Task 11.

- [ ] **Step 4: Jalankan uji, snapshot G17, kedua suite estate**

Run: perintah Step 2, snapshot AGENTS §3.7, `tests_estate` dan `tests_estate_standalone` penuh.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate backend/tests_estate_standalone .github/CODEOWNERS quality/openapi-estate.json
git commit -m "feat(estate): auth warga (OTP/kode staf, perangkat, refresh berputar, step-up, app-config)"
```

---

### Task 11: Undangan dan anggota rumah tangga (warga)

**Files:**
- Modify: `backend/estate/identity/member_service.py`, `backend/estate/identity/household_service.py` (aktivasi saat pemilik menerima, hunian), `backend/estate/identity/queries.py`, `backend/estate/api/deps_resident.py`, `backend/estate/jobs.py`, `backend/estate/api/__init__.py`, `backend/tests_estate/estate_world.py` (pemilik menerima undangan), `backend/tests_estate/g10_probes.py` (`household_member`, `hid`, `mid`, `iid`), `quality/openapi-estate.json`
- Create: `backend/estate/api/resident_v1.py`, `backend/tests_estate/test_resident_members.py`

**Interfaces:**
- Consumes: Task 10 (`ResidentPrincipal`, `require_step_up`, `require_resident_idempotency`, `identity.ensure_login_for_invite`), `roles` (Task 6), `invite_owner` (Task 8).
- Produces, `member_service`:
  - `INVITE_TTL_HOURS = 72`; `PENDING_LIMIT = 10`; `CONSENT_TEXT_VERSION = "pdp-2026-12"`.
  - `MemberInviteIn{full_name, phone, role ∈ INVITABLE_ROLES, resides: bool, permissions: list[str] | None, valid_until: str | None}`.
  - `invite_member(ctx, *, actor_member: dict, household: dict, data: MemberInviteIn, session) -> dict`. Aturan:
    - `minor`/`owner` → `InvalidRequest`;
    - peran di `TIME_BOUND_ROLES` tanpa `valid_until` → `InvalidRequest`;
    - izin ⊄ batas → `InvalidRequest`;
    - `can_manage` salah → `Forbidden`;
    - rumah tangga bukan `active` → `InvalidRequest`;
    - undangan tertunda ≥ 10 → `LimitReached`;
    - keanggotaan terbuka ganda → `Duplicate`.
    Orang dicari per nomor (dibuat bila tidak ada). Publish `member.invited`.
  - `accept_invitation(ctx, *, portal_user_id: str, phone_e164: str, device_id: str, member_id: str, consent_text_version: str, session) -> dict` (R11):
    - `invited→active`, `invite.status="accepted"`, `accepted_at`, `valid_from` = hari ini zona kawasan bila kosong;
    - isi `persons.portal_user_id` bila kosong;
    - insert `consent_records` (`purpose="pdp_resident_app"`, `channel="app"`, `evidence.device_id`);
    - pemilik dan rumah tangga `pending_activation` → `active` + `occupancy_periods` `open` (`occupant_type="owner"`, `occupancy="owner_occupied"`) bila `resides`.
  - `update_member(ctx, *, actor_member: dict, household: dict, member_id: str, permissions: list[str] | None, valid_until: str | None, version: int, session) -> dict`: hanya mempersempit izin dan memajukan `valid_until`.
  - `revoke_member(ctx, *, actor_member: dict, household: dict, member_id: str, version: int, session) -> dict`: pemilik `active` terakhir → `InvalidRequest`. Penyewa/ART → `purge_after = now + 365 hari`.
  - `EmergencyContactIn{name (1..80), phone, relation (1..40)}`; nomor dinormalisasi ke `phone_e164`, tidak sah → `InvalidRequest`.
  - `set_emergency_contacts(ctx, *, household: dict, contacts: list[EmergencyContactIn], version: int, session) -> dict`.
  - Service tidak mengimpor `estate.api`. Router meneruskan `mp.member` dan `mp.household` dari `MemberPrincipal`.
  - `sweep_validity(org_id, now) -> dict`:
    - undangan lewat 72 jam → `invited→expired`;
    - `valid_until < hari ini` zona kawasan → `active→expired`.
- Produces, `queries`:
  - `memberships_for_login(org_id, portal_user_id, phone) -> list` (melalui `persons` dengan `portal_user_id` atau nomor).
  - `invitations_for_login(...) -> list`.
- Produces, `deps_resident`:
  - `MemberPrincipal(principal, household: dict, member: dict, estate: dict)`.
  - `require_member(permission: str | None = None)`: path `{hid}`; rumah tangga ≠ `ended`; anggota `active`; `valid_from ≤ hari ini ≤ valid_until` (zona kawasan); `permission ∈ member.permissions ∩ role_bounds(...)`. Gagal apa pun → 404 bila bukan anggota, 403 bila anggota tanpa izin.
- Produces, `jobs`: `estate_member_validity_sweep` (15 menit).

Rute (prefix `/api/resident/v1`; `x-money: False`):

| Metode, path | x-authz | x-scope | Idem | Catatan |
|---|---|---|---|---|
| `GET /me` | resident | account | — | `{profile{name, phone_masked}, capabilities{resident, buyer: false, partner: false}, households[{id, unit_code, estate_name, role, status}]}` |
| `GET /me/invitations` | resident | account | — | `[{id, estate_name, unit_code, role, expires_at}]` |
| `POST /invitations/{iid}/accept` | resident | account | ✓ | `{consent: {text_version}}` |
| `GET /households/{hid}/members` | household_member | household | — | `[{id, name, role, status, phone_masked, permissions, valid_until}]` |
| `POST /households/{hid}/members` | household_member (`members.manage` + *step-up*) | household | ✓ | `MemberInviteIn` |
| `PATCH /households/{hid}/members/{mid}` | household_member (`members.manage` + *step-up*) | household | ✓ | `{permissions?, valid_until?, version}` |
| `DELETE /households/{hid}/members/{mid}` | household_member (`members.manage` + *step-up*) | household | ✓ | `{version}` di query |
| `GET /households/{hid}/emergency-contacts` · `PUT` | household_member (PUT: `members.manage`) | household | PUT ✓ | `{contacts[≤10], version}` |

Probe `household_member`: pemilik `rumah tangga 2` pada `hid` `rumah tangga 1` → 404; warga org B → 404.

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_exit_criterion_invite_login_see_household(client, world): ... # pemilik undang adult_member -> login staf-code penerima -> /me/invitations -> accept -> /me 1 household -> /members memuat keduanya
async def test_invite_phone_formats_map_to_one_person(client, world): ...    # undang "0812-…"; login dibuat "+62812…"; persons 1, portal_users 1, accept OK
async def test_invitation_shows_unit_only_before_accept(client, world): ...   # tidak ada nama/anggota lain di /me/invitations
async def test_invite_requires_step_up(client, world): ...                    # 403 step_up_required; setelah step-up 200
async def test_pending_invite_limit(client, world): ...                       # ke-11 -> 409 limit_reached
async def test_tenant_needs_valid_until_and_minor_refused(client, world): ...
async def test_permissions_cannot_exceed_bounds(client, world): ...
async def test_revoke_last_owner_refused(client, world): ...
async def test_one_person_two_households_permissions_isolated(client, world): ... # pemilik hh1 = tenant_member hh2: /me 2 household; undang di hh2 -> 403 (tanpa members.manage)
@pytest.mark.concurrency("resident.v1.invitations.accept")
async def test_concurrent_accept_single_activation(client, world): ...        # gather 5 (kunci beda) -> tepat 1×200, sisanya 409
async def test_owner_accept_activates_household_and_occupancy(client, world): ...
async def test_sweep_expires_invites_and_tenants_at_estate_midnight(world): ... # undangan > 72 jam -> expired; valid_until "2026-03-31": sweep 2026-03-31T16:59Z tetap active, 17:01Z expired
async def test_bola_other_household_404(client, world): ...                    # (juga lewat probe G10)
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_resident_members.py tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces.

- `identity.ensure_login_for_invite` dipanggil di router sebelum `idempotency.execute` (R6).
- Dunia uji: pemilik `rumah tangga 1/2` (org A) dan pemilik org B menerima undangannya lewat `accept_invitation`, sehingga ketiganya anggota `active`.

- [ ] **Step 4: Jalankan uji, snapshot G17, suite penuh**

Run: perintah Step 2, snapshot AGENTS §3.7, `tests_estate` penuh.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate quality/openapi-estate.json
git commit -m "feat(estate): undangan dan anggota rumah tangga warga, step-up, penyapu masa berlaku"
```

---

### Task 12: Notifikasi warga, log akses, kode masuk dari pengelola

**Files:**
- Create: `backend/estate/communication/{__init__.py,models.py,service.py,design_card.md}`, `backend/estate/compliance/{__init__.py,models.py,service.py,design_card.md}`, `backend/tests_estate/test_notifications_audit.py`
- Modify: `backend/estate/spec_modules.py`, `backend/estate/handler_modules.py`, `backend/estate/api/resident_v1.py`, `backend/estate/api/manager_households_v1.py`, `backend/tests_estate/g10_probes.py` (`nid`), `quality/schema-snapshot.json`, `quality/openapi-estate.json`

**Interfaces:**
- Consumes: event `step_up.staff_code_used` (Task 10), `member.invited` (Task 8/11), `identity.issue_staff_code` (Task 10).
- Produces, spec:

  | Spec (koleksi) | Field | Indeks |
  |---|---|---|
  | `NOTIFICATIONS` (`resident_notifications`, org-level, `retention="180d"`) | `{portal_user_id, household_id?, kind: step_up_notice/member_invited/household_status, title, body, ref{type, id}, dedup_key, read_at?, purge_after}` | `uq_notif_dedup` (`dedup_key`) unik bisnis; `ix_notif_user` (`portal_user_id`, `read_at`, `created_at`); `ttl_notif_purge` (`purge_after`) |
  | `ACCESS_AUDIT` (`access_audit_logs`, org-level, append-only, `retention="2y"`) | `{actor: ActorRef, action: reveal_phone/export/view_receipt_other/staff_login_code, target{type, id}, reason, at, ip_hash?, purge_after}` | `uq_access_audit` (`actor.id`, `action`, `at`) unik bisnis; `ix_access_target` (`target.id`, `at`); `ttl_access_purge` |

- Produces, service:
  - `communication.service.notify(ctx, *, portal_user_id, household_id, kind, title, body, ref, dedup_key, session) -> bool` (`Duplicate` → `False`).
  - `communication.service.mark_read(ctx, portal_user_id, nid, *, session)`; `mark_all_read(ctx, portal_user_id, *, session) -> int`.
  - `compliance.service.record_access(ctx, *, action, target, reason, ip_hash, session) -> dict`.
- Produces, handler:
  - `communication.service.on_step_up_staff_code(event, session)` (`step_up.staff_code_used` / `communication.step_up_notice`): untuk setiap rumah tangga tempat orang itu anggota `active`, tiap anggota `owner`/`co_owner` `active` yang punya login → `notify`.
    - `kind="step_up_notice"`, judul "Verifikasi akun dengan kode dari pengelola".
    - Isi menyebut nama akun dan alasannya.
    - `dedup_key=f"{event.id}:{portal_user_id}"`.
  - `communication.service.on_member_invited(event, session)` (`member.invited` / `communication.member_invited_inapp`, R21): bila penerima sudah punya login → `notify(kind="member_invited")`.

Rute:

| Metode, path | x-authz | x-scope | Idem | Catatan |
|---|---|---|---|---|
| `GET /api/resident/v1/me/notifications?cursor&limit` | resident | account | — | terbaru dulu |
| `POST /api/resident/v1/me/notifications/{nid}/read` | resident | account | — | milik lain → 404 |
| `POST /api/resident/v1/me/notifications/read-all` | resident | account | — | `{updated}` |
| `POST /api/manager/v1/households/{hid}/members/{mid}/login-code` | estate_admin | estate | ✓ (R16) | `{purpose: login/step_up, reason?}` → `{code, expires_at, ttl_minutes: 10, login_with}` |

Aturan rute `login-code`:
- `step_up` tanpa alasan ≥ 10 → 422.
- Dalam transaksi yang sama: `record_access(action="staff_login_code", target={"type": "household_member", "id": mid}, reason=reason or "login")`.
- Respons tersimpan tanpa `code`; putar ulang → `{replayed: true, expires_at, ttl_minutes: 10}`.
- Kode diterbitkan sebelum transaksi, lewat adapter. Bila transaksi gagal, kode sudah tergantikan oleh permintaan berikutnya dan tidak pernah tampil.

- [ ] **Step 1: Tulis uji yang gagal**

```python
async def test_step_up_staff_code_notifies_all_owners(client, world): ... # hh1: owner + co_owner + adult; adult step-up via kode staf -> owner & co_owner dapat notifikasi, adult tidak
async def test_otp_step_up_does_not_notify(client, world): ...
async def test_login_code_audited_without_plain_code(client, world): ...   # access_audit_logs 1 baris + reason; string kode tidak ada di dokumen mana pun di DB uji (scan pd_idempotency_keys, access_audit_logs, pd_outbox_events)
async def test_login_code_replay_has_no_code(client, world): ...
async def test_step_up_code_requires_reason(client, world): ...
async def test_notifications_read_and_bola(client, world): ...           # nid milik warga lain -> 404
async def test_member_invited_inapp_when_login_exists(client, world): ...
async def test_notify_dedup_on_redelivery(world): ...                    # handler 2× -> 1 notifikasi
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate/test_notifications_audit.py tests_estate/test_g10_cross_tenant.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces. Kartu desain kedua paket baru.

- [ ] **Step 4: Jalankan uji, snapshot G16/G17, suite penuh**

Run: perintah Step 2, snapshot AGENTS §3.7, `tests_estate` penuh.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
ruff check && scripts/gates/run.sh
git add backend/estate backend/tests_estate quality/schema-snapshot.json quality/openapi-estate.json
git commit -m "feat(estate): notifikasi warga, log akses, kode masuk staf dengan notifikasi pemilik (DD-31)"
```

---

### Task 13: Prototipe: mode demo/live, `app-config`, gerbang host (#7), klien live

**Files:**
- Create: `frontend/src/prototype/services/mode.js`, `frontend/src/prototype/services/live/{http.js,auth.js,household.js,manager.js,errors.js}`, `frontend/src/prototype/services/demo/session.js` (isi lama `services/api/session.js`), `frontend/src/prototype/components/ModeRibbon.js`, `frontend/src/prototype/__tests__/live/{mode.test.js,http.test.js,facade.test.js}`
- Modify: `frontend/src/prototype/services/api/session.js` (fasad), `frontend/src/prototype/PrototypeApp.js`, `frontend/src/prototype/__tests__/session.test.js` (impor dari `services/demo/session`), `frontend/src/prototype/__tests__/routes.test.js`, `frontend/src/prototype/__tests__/host.test.js`

**Interfaces:**
- Consumes: `GET /api/resident/v1/app-config`, rute auth Task 10.
- Produces:
  - `mode.js`:
    - `loadAppConfig(fetcher = defaultFetcher) -> Promise<AppConfig>`, dengan `AppConfig = {demoAllowed, estateEnabled, estate, emergencyNumbers}` dan `emergencyNumbers` selalu diawali `"112"`.
    - `getMode() -> "demo" | "live" | null`.
    - `chooseMode(m)`: `"demo"` ditolak bila `!demoAllowed`; disimpan di `sessionStorage["rdg_mode"]`.
    - `subscribeMode(fn) -> unsubscribe`.
  - `live/http.js`:
    - `appApi` (axios, `baseURL = ${BACKEND_URL}/api/resident/v1`, `withCredentials: true`).
    - `setAccessToken(t)`, `getAccessToken()`: memori saja.
    - Interseptor 401: satu `POST /auth/refresh` bersamaan (*single-flight*), lalu ulang sekali. Refresh gagal → `onSessionEnded()`. Tanpa respons = galat jaringan, bukan sesi mati.
    - `newIdempotencyKey() -> string` (`v4` dari paket `uuid` yang sudah terpasang; jsdom di jest tidak punya `crypto.randomUUID`).
  - `live/auth.js`: `requestOtp(phone)`, `verifyOtp(phone, code)` (perangkat dari `deviceInfo()`), `refreshSession()`, `logout()`, `stepUpRequest()`, `stepUpVerify(code)`, `getMe()`, `deviceInfo() -> {device_id, platform: "web", name}` (`rdg_device_id` = `uuid` v4 tanpa tanda hubung, disimpan di localStorage, R15).
  - `live/household.js`: `listMembers(hid)`, `inviteMember(hid, body, key)`, `updateMember(hid, mid, body, key)`, `revokeMember(hid, mid, version, key)`, `listInvitations()`, `acceptInvitation(iid, key)`, `getEmergencyContacts(hid)`, `putEmergencyContacts(hid, body, key)`.
  - `live/manager.js`: memakai `apiClient` staf (`F/services/apiClient.js`) untuk rute `/manager/v1` Task 5/9/12, satu fungsi per rute.
  - `live/errors.js`: `messageFor(problem) -> string`, peta kode → pesan §8.4:
    - `state_conflict` → "Data sudah berubah, muat ulang";
    - `replica_set_required`/`estate_not_ready`/`estate_disabled`/`config_missing` → "Layanan sedang pemeliharaan";
    - `step_up_required` → "Verifikasi ulang diperlukan";
    - `invalid_code` → "Kode salah atau sudah tidak berlaku.";
    - `rate_limited` → "Terlalu sering. Coba lagi nanti.";
    - `limit_reached`, `invalid_request` → `detail` dari server.
  - Fasad `services/api/session.js`: ekspor nama yang sama dengan sekarang (`requestOtp`, `verifyOtp`, `setPersona`, `logout`, `simulateBast`, `setLocation`, `homePathFor`).
    - `getMode() === "live"` → `live/auth` (nomor dari `requestOtp` diingat di memori untuk `verifyOtp(code)`); `homePathFor()` live → `/app/warga` bila `me.households` tidak kosong, selain itu `/app/undangan`.
    - Selain itu → `services/demo/session`.
    - `setPersona`/`simulateBast`/`setLocation` hanya demo; dalam live melempar `Error("Hanya untuk demo")`.

`PrototypeApp.js` (perubahan #7):
- Memuat `loadAppConfig()` sekali.
- Host non-prototipe tidak lagi `Navigate to "/"`; mendapat rute live saja (Task 14/15 mengisi komponennya).
- Launcher `/app/demo` dan `window.__rdgDemo` hanya bila `demoAllowed` dan mode demo.
- `demoAllowed` + mode belum dipilih → layar pilih "Demo" / "Masuk".
- `ModeRibbon` (pita "Mode demo" / "Data asli") tampil di atas layar.
- Store demo tidak dibaca dalam mode live.

- [ ] **Step 1: Tulis uji yang gagal** (jest)

```js
test("live tidak mengimpor demo/store", ...)              // facade.test: jest.mock("../../services/demo/session") tidak dipanggil saat mode live
test("verifyOtp live memakai nomor dari requestOtp", ...)
test("chooseMode demo ditolak bila demoAllowed false", ...)
test("single-flight: 3 permintaan 401 bersamaan -> 1 refresh, 3 diulang", ...)   // http.test dengan adapter axios tiruan
test("galat jaringan tidak memicu refresh atau logout", ...)
test("token akses tidak pernah masuk localStorage", ...)  // setelah verifyOtp: localStorage hanya berisi rdg_device_id
test("host produksi: tanpa launcher, rute live", ...)    // routes.test: hostname "app.contoh.id", appConfig {demoAllowed:false} -> /app/demo tidak dirender
test("host demo + demoAllowed: layar pilih mode", ...)
test("emergencyNumbers selalu diawali 112", ...)
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd frontend && CI=true yarn test --watchAll=false src/prototype/__tests__`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces. Uji demo lama tetap hijau (impor diarahkan ke `services/demo/session`).

- [ ] **Step 4: Jalankan uji, lint live, G15**

Run: `cd frontend && CI=true yarn test --watchAll=false src/prototype/__tests__ && yarn lint:live`, lalu dari akar `python3 scripts/gates/run.py --only G7,G15`.
Expected: PASS. Hitungan `useProto(` tidak naik.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/prototype
git commit -m "feat(prototipe): mode demo/live dari app-config, gerbang host live (perubahan #7), klien live"
```

---

### Task 14: Prototipe: login live, beranda rumah tangga, anggota, undangan, *step-up*

**Files:**
- Create: `frontend/src/prototype/surfaces/live/{LiveHome.js,LiveMembers.js,LiveInvitations.js,StepUpSheet.js,LiveUnavailable.js}`, `frontend/src/prototype/lib/useLive.js`, `frontend/src/prototype/__tests__/live/{screens.test.js,stepup.test.js}`
- Modify: `frontend/src/prototype/PrototypeApp.js` (rute live), `frontend/src/prototype/surfaces/demo/Login.js` (dalam mode live: `homePathFor` lewat fasad tanpa `getState()`; tampilkan `dev_code` bila ada; tautan "Pakai kode dari pengelola" mengganti input ke 8 digit untuk kode staf, M-08)

**Interfaces:**
- Consumes: `live/auth`, `live/household`, `live/errors`, `mode` (Task 13).
- Produces:
  - `useLive(queryKey, fn)` (react-query; `staleTime` 30 s; galat → `messageFor`).
  - `StepUpSheet({ open, onVerified, onClose })`: meminta kode OTP atau kode dari pengelola (8 digit).
  - `withStepUp(action)`: tangkap `step_up_required` → buka sheet → ulangi aksi dengan **kunci idempotensi yang sama** (§8.3).

Rute live (mode live atau host non-prototipe):

| Path | Komponen |
|---|---|
| `/app/masuk` | `Login` (U2, fasad) |
| `/app/warga` | `LiveHome` |
| `/app/warga/anggota` | `LiveMembers` |
| `/app/undangan` | `LiveInvitations` |
| `/app/pengelola/setup`, `/app/pengelola/rumah-tangga` | Task 15 |
| lainnya | → `/app/warga` bila masuk, selain itu `/app/masuk` |

- `estateEnabled === false` → semua rute warga live menampilkan `LiveUnavailable` ("Aplikasi penghuni belum aktif di kawasan ini").
- `LiveHome`: daftar rumah tangga dari `GET /me` (unit, kawasan, peran, status), tautan ke anggota, kartu undangan tertunda. Tanpa data demo.
- `LiveMembers`:
  - daftar anggota;
  - form undang: nama, nomor, peran (pilihan berlabel Indonesia: Pemilik bersama, Anggota dewasa, Penyewa utama, Anggota penyewa, Asisten rumah tangga), tinggal di rumah, berlaku sampai (wajib untuk penyewa/ART), izin (centang, dibatasi peran);
  - cabut dengan konfirmasi;
  - aksi lewat `withStepUp`.
- `LiveInvitations`: daftar undangan (unit, kawasan, peran, kedaluwarsa) + teks persetujuan PDP versi `pdp-2026-12` + tombol "Terima".
- Tulis (undang, terima, cabut) saat luring: tombol nonaktif dengan alasan "Sedang luring". Tanpa antrean diam-diam (§8.4).

- [ ] **Step 1: Tulis uji yang gagal**

```js
test("login live: OTP -> verifikasi -> /app/warga", ...)                 // appApi tiruan
test("login live dengan kode pengelola 8 digit", ...)                     // verifyOtp dipanggil dengan 8 digit
test("tanpa rumah tangga -> /app/undangan; terima -> /app/warga", ...)
test("undang tanpa step-up -> sheet; setelah verifikasi aksi diulang dengan kunci sama", ...)
test("penyewa tanpa tanggal berlaku: tombol kirim nonaktif", ...)
test("luring: tombol undang nonaktif dengan alasan", ...)
test("estate_enabled false -> pesan belum aktif", ...)
test("galat state_conflict -> pesan muat ulang", ...)
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd frontend && CI=true yarn test --watchAll=false src/prototype/__tests__/live`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces. Komponen memakai primitif UI prototipe yang ada (`Screen`, `MobileShell`, `GlassCard`).

- [ ] **Step 4: Jalankan uji, lint, G15, build**

Run: `cd frontend && CI=true yarn test --watchAll=false src/prototype/__tests__ && yarn lint:live && yarn build`, lalu `python3 scripts/gates/run.py --only G7,G14,G15`.
Expected: PASS, build sukses. Jangan commit `frontend/build`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/prototype
git commit -m "feat(prototipe): login live, rumah tangga, anggota, undangan, step-up"
```

---

### Task 15: Prototipe: layar setup kawasan dan rumah tangga pengelola

**Files:**
- Create: `frontend/src/prototype/surfaces/live/manager/{EstateSetup.js,SetupOperator.js,SetupContacts.js,HouseholdsAdmin.js,LoginCodeSheet.js}`, `frontend/src/prototype/__tests__/live/manager.test.js`
- Modify: `frontend/src/prototype/PrototypeApp.js`, `frontend/src/prototype/services/live/manager.js`

**Interfaces:**
- Consumes: `live/manager.js` (Task 13), rute Task 5, 9, 12. Sesi staf = `apiClient` yang ada. Belum masuk → tautan ke `/login` aplikasi staf.
- Produces:
  - `/app/pengelola/setup` → `EstateSetup`:
    - langkah berurutan dari `GET /estates/{eid}/setup-status`: kawasan (buat bila belum ada) → cakupan → operator + rekening + PKP (NPWP opsional) → buku (pajak bawaan dari PKP, bisa diubah) → ketentuan operator → `go_live_period` → daftar eskalasi (≥ 1) → aktifkan;
    - butir yang kurang ditampilkan dari `missing`;
    - tombol "Aktifkan" hanya saat `can_activate`.
  - `/app/pengelola/rumah-tangga` → `HouseholdsAdmin`:
    - daftar rumah tangga (filter status, kursor);
    - detail dengan anggota (nomor masked);
    - tautan tertunda;
    - pilih rumah tangga *backfill* → buat batch → kirim;
    - tangguhkan/aktifkan lagi (alasan ≥ 10);
    - `LoginCodeSheet`: pilih `login`/`step_up`, alasan wajib untuk `step_up`, tampilkan kode sekali dengan hitung mundur 10 menit dan peringatan "jangan kirim lewat kanal umum". Kode tidak disimpan di state global atau storage.
  - Setiap aksi tulis membuat `Idempotency-Key` per aksi pengguna dan memakainya ulang saat percobaan ulang.

- [ ] **Step 1: Tulis uji yang gagal**

```js
test("setup: butir missing tampil; Aktifkan nonaktif sampai can_activate", ...)
test("rekening: hanya nomor masked yang tampil setelah simpan", ...)
test("batch: pilih 2 rumah tangga backfill -> buat -> kirim -> status terkirim", ...)
test("kode step_up tanpa alasan: tombol nonaktif; kode tampil sekali lalu hilang saat ditutup", ...)
test("putar ulang (replayed) tidak menampilkan kode dan menyarankan buat baru", ...)
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Run: `cd frontend && CI=true yarn test --watchAll=false src/prototype/__tests__/live/manager.test.js`
Expected: FAIL.

- [ ] **Step 3: Implementasi** sesuai Interfaces. Berkas JS ≤ 500 baris; pecah per langkah bila perlu.

- [ ] **Step 4: Jalankan uji, lint, build, G14/G15**

Run: perintah Step 4 Task 14.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/prototype
git commit -m "feat(prototipe): layar setup kawasan dan rumah tangga pengelola (batch undangan, kode masuk)"
```

---

### Task 16: Dokumen, tindak lanjut, dan bukti F2

**Files:**
- Modify: `AGENTS.md` (peta repo: paket dan rute F2, label `x-authz`/`x-scope`, env `APP_TOKEN_SECRET`/`ESTATE_FIELD_KEY`), `docs/engineering/tenancy-and-authz.md` (auth warga, `require_member`, *step-up*, R9/R10), `docs/engineering/data-layer.md` (`initial_states`, `publish_standalone`, daftar izin `global_scope`, `crypto`), `docs/engineering/testing.md` (probe G10, dunia uji warga), `docs/engineering/demo-vs-live.md` (mode, `app-config`, R15), `docs/engineering/f1-follow-ups.md` (hapus butir selesai di Task 2: penanda, G1, G9, awalan walker), `docs/engineering/runbooks/` (runbook baru `estate-f2-pilot.md`), `deploy/add_instance.sh` (bangkitkan `APP_TOKEN_SECRET=$(openssl rand -hex 32)` dan `ESTATE_FIELD_KEY=$(openssl rand -base64 32 | tr '+/' '-_')` seperti `PORTAL_OTP_PEPPER` di baris 67), `deploy/compose.instance.yml` dan `deploy/docker-compose.yml` (teruskan `APP_TOKEN_SECRET: ${APP_TOKEN_SECRET:-}` dan `ESTATE_FIELD_KEY: ${ESTATE_FIELD_KEY:-}`), `backend/tests_estate_standalone/test_deploy_t0.py` (cek tekstual kedua env), `scripts/gates/tests/test_docs_present.py`
- Create: `docs/engineering/runbooks/estate-f2-pilot.md`, `docs/superpowers/plans/2026-12-13-penghuni-f2-bukti.md`

**Interfaces:**
- Consumes: semua tugas sebelumnya.
- Produces:
  - Runbook pilot F2:
    - set dua env (cara membangkitkan: `python -c "import secrets;print(secrets.token_urlsafe(48))"` dan `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`, nilainya tidak pernah ditulis ke repo);
    - urutan setup kawasan;
    - menyalakan estate;
    - memeriksa tautan tertunda;
    - batch undangan;
    - kode masuk saat WA belum resmi (M-08);
    - rotasi `APP_TOKEN_SECRET` (hanya token akses berakhir; hash refresh tidak memakai kunci, jadi cookie refresh tetap berlaku dan sesi warga tidak berakhir. Koreksi tinjauan akhir F2: lihat runbook §7) dan `ESTATE_FIELD_KEY` (butuh enkripsi ulang; belum didukung, jangan dirotasi sampai F3 menambah alatnya).
  - Dokumen bukti: tabel bukti F2 §12.3 → nama uji yang membuktikannya + hasil run terakhir (tanggal, jumlah lulus per suite).

Tabel bukti yang wajib terisi:

| Bukti §12.3 F2 | Uji |
|---|---|
| BAST → rumah tangga lewat `estate_scopes` | `test_live_bast_creates_household_and_owner_invite` |
| BAST lama lewat rekonsiliasi, tanpa undangan otomatis | `test_old_bast_via_reconcile_is_backfill_no_invite` |
| Batch undangan | `test_batch_flow_invites_owners`, `test_batch_resume_after_crash` |
| Hook BAST tanpa transaksi dan tanpa galat | `test_hook_exception_never_breaks_bast`, `test_hook_timeout_bounded`, `test_bast_issue_without_replica_set_succeeds_no_event` |
| Login OTP/kode staf hanya untuk identitas yang ada | `test_otp_request_uniform_for_unknown_phone`, `test_find_login_does_not_provision` |
| *Step-up* kode staf + notifikasi pemilik | `test_step_up_staff_code_notifies_all_owners` |
| Refresh berputar + deteksi pakai ulang | `test_refresh_rotates_and_reuse_revokes`, `test_parallel_refresh_one_wins` |
| Lintas tenant/BOLA semua rute | `test_cross_tenant_walker`, `test_every_authz_label_has_probe` |
| Pembatalan BAST → `suspended` | `test_cancel_suspends_and_revokes_non_owner` |
| Kriteria keluar: diundang, login, lihat rumah tangga dan anggota | `test_exit_criterion_invite_login_see_household` |

- [ ] **Step 1: Perbarui dokumen** sesuai daftar Files. `test_docs_present.py` mematok: runbook pilot F2 ada dan menyebut kedua env, ADR 0015 terdaftar, AGENTS.md menyebut `resident_auth_v1`.

- [ ] **Step 2: Jalankan seluruh verifikasi** (mongod RS di 27018 dan standalone di 27017 menyala; perintah AGENTS §4)

```bash
cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider
cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider
python3 -m pytest scripts/gates/tests -q
ruff check && scripts/gates/run.sh
python3 scripts/gates/g17_openapi_breaking.py --base origin/main
bash -n deploy/add_instance.sh
cd frontend && CI=true yarn test --watchAll=false && yarn lint:live && yarn build
```

Expected:
- semua suite lulus;
- `GERBANG LULUS`;
- G17 tanpa perubahan yang memutus;
- build frontend sukses.

Catat angka lulus per suite di dokumen bukti.

- [ ] **Step 3: Commit dan push ke cabang kerja**

```bash
git add AGENTS.md docs deploy/add_instance.sh deploy/compose.instance.yml deploy/docker-compose.yml backend/tests_estate_standalone/test_deploy_t0.py scripts/gates/tests/test_docs_present.py
git commit -m "docs(estate): F2 di AGENTS, panduan auth warga, runbook pilot, bukti F2"
git push -u origin claude/gifted-planck-e3eoi2
```

Expected: CI di cabang hijau di keenam job (`static`, `backend-tests`, `legacy-standalone`, `frontend`, `security`, `contract`). Merge ke `main` hanya dengan persetujuan pemilik.
