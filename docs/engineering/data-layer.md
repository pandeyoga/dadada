# Lapisan data (`backend/platform_data`)

Kontrak primitif spec §5.3 seperti yang dibangun di F1, dengan pengerasan F2. Bila kode dan dokumen ini
berbeda, kode yang berlaku. ADR terkait: 0001, 0002, 0006, 0007, 0009.

## Batas impor (G2)

- `platform_data` hanya mengimpor stdlib, `pydantic`/`pydantic_core`, `pymongo`/`bson`/`motor`,
  `fastapi`/`starlette`, `apscheduler`, `cryptography` (dipakai `crypto.py`), dan `platform_data.*`. Tidak
  pernah `estate` atau legacy. Dependensi `cryptography` dipatok di `backend/requirements.txt`; daftar izin
  gerbangnya `THIRD_PARTY_PLATFORM` di `scripts/gates/common.py`.
- `db` hanya diimpor di `platform_data/collections.py`, dan secara malas di dalam fungsi. Registry dan
  gerbang jadi bisa diimpor tanpa env Mongo.
- `estate` di luar `adapters/` hanya mengimpor stdlib, `fastapi`/`starlette`/`pydantic`/`pydantic_core`/
  `apscheduler`, `platform_data.*`, dan `estate.*`.
- `estate/**/*models.py` hanya mengimpor stdlib (`typing`, `datetime`), `pydantic`, dan
  `platform_data.schema`/`platform_data.money`. Pengecualian: `identity/household_models.py` mengimpor tipe
  `Permission` dari modul murni `estate.identity.roles`. Aturan ini konvensi; G2 hanya memeriksa batas di atas.

## Pintu Mongo: `collections.py`

| Fungsi | Isi |
|---|---|
| `client()` | Klien Motor milik legacy (`db.client`) |
| `database()` | DB aplikasi dengan codec UTC (`tz_aware=True`). Date yang dibaca selalu aware UTC |
| `raw(spec)` | Koleksi mentah milik `spec`. Hanya untuk modul pemilik di `platform_data` |

`database()[...]`, `db[...]`, dan `raw("<literal>")` di luar `collections.py` ditolak G5.

## Skema dan registry: `schema.py`, `registry.py`, `specs.py`

`CollectionSpec` (dataclass) berisi:
- `name`, `model` (pydantic, wajib `ConfigDict(extra="forbid", strict=True)`), `owner` (modul penulis),
  `indexes`, `design_card` (path kartu).
- `status_field` dan `transitions` (`{dari: frozenset(ke)}`), `patchable` (field yang boleh di-`patch`).
- `initial_states`: status yang boleh dipakai saat `insert`. Wajib tidak kosong bila ada `status_field`, dan
  harus subset nilai `Literal`-nya. `repo.insert` menolak status lain, jadi transisi tidak bisa dilompati
  saat dokumen dibuat.
- `estate_scoped` (repo menambah `estate_id`), `base_fields` (repo mengisi field dasar), `money`,
  `retention`, `legacy_refs` (`{kind: field}`, kind ∈ `unit`/`customer`/`project`/`handover`; R11).

`register(spec)` menolak spec yang tidak sah:
- nama tidak cocok `^[a-z][a-z0-9_]{2,62}$` atau sudah terdaftar;
- model tidak ketat;
- tidak ada indeks `unique=True, business_key=True`;
- indeks tidak diawali `("org_id", 1)`, kecuali TTL satu field atau `global_scope=True`;
- `global_scope=True` pada indeks di luar daftar izin `schema.GLOBAL_SCOPE_INDEXES` (`uq_outbox_dedup`,
  `ix_outbox_claim`, `uq_devices_refresh`);
- `initial_states` kosong untuk spec berstatus, atau memuat nilai di luar `Literal` status;
- `status_field` bukan `Literal` string, atau transisi di luar nilainya;
- `patchable` memuat field asing atau `status_field`;
- `legacy_refs` dengan kind asing atau field asing;
- model mendefinisikan field dasar milik repo.

Validator `$jsonSchema` diturunkan dari model (`additionalProperties: false`, `validationLevel: strict`,
`validationAction: error`). `schema.snapshot()` adalah isi G16 (`quality/schema-snapshot.json`).

Registry (R10):
- Modul spec platform: `SPEC_MODULES` di `platform_data/registry.py` (hanya `platform_data.*`).
- Modul spec estate: `SPEC_MODULES` di `backend/estate/spec_modules.py` (hanya literal). Dimuat oleh
  `estate.public_api` saat diimpor.
- `registry.load_all()` mengembalikan semua spec yang terdaftar.
- Gerbang membaca spec lewat satu seam: `scripts/gates/common.load_specs(root)`.

## Pemasangan dan kesiapan: `indexes.py`, `readiness.py`

- `indexes.install_all()` dipanggil `public_api.startup()` apa pun topologinya. Ia membuat koleksi atau
  menjalankan `collMod`, lalu membuat indeks. Galat dicatat, tidak pernah dilempar (R5).
- `indexes.verify()` membandingkan validator dan indeks nyata dengan spec. Kode masalah:
  `validator_missing`, `validator_mismatch`, `index_missing`, `index_mismatch`.
- Mengubah opsi indeks wajib memakai nama indeks baru. Benturan nama menjadi masalah kesiapan
  (`index_mismatch`), bukan *drop* otomatis.
- `readiness.check()` (cache 5 detik) menghasilkan `ready`, `tx_available`, `problems`, `warnings`.
  Tambahan kode masalah: `replica_set_required`, `check_failed`.
- Peringatan (tidak memblokir): `outbox_lag_seconds` (> 60 detik), `outbox_dead`, `dq_open`, dan
  `config_missing` (jumlah dari {`APP_TOKEN_SECRET` < 32 karakter, `ESTATE_FIELD_KEY` tidak sah}, hanya bila
  > 0; R4).
- `write_gate(org_id, require_enabled=True)`: `replica_set_required` → `estate_not_ready` →
  `estate_disabled` (R7). `read_gate(org_id)`: hanya `estate_disabled`.

## Transaksi: `tx.py`

- `detect()`: True bila `hello` punya `setName` dan `isWritablePrimary`. Tidak pernah melempar.
- `run_in_transaction(fn)`: `with_transaction` (coba ulang otomatis untuk galat transien),
  `readConcern: snapshot`, `writeConcern: majority`, primary. Tanpa replica set → `ReplicaSetRequired`
  (503). Tidak ada jalur cadangan tanpa transaksi.
- `on_commit(session, fn)`: jalankan `fn` hanya setelah commit sukses.

## Repo tenant: `repo.py`

```python
ctx = repo.Ctx(org_id=..., actor=ActorRef(type="staff", id=...), estate_id=None)
r = repo.scoped(ESTATES, ctx)          # ScopeError: lihat daftar di bawah
await r.get(id)                        # None bila bukan milik scope → router menjawab 404
await r.find(filter, sort=..., limit=100)   # limit 1..100
await r.count(filter)
await r.insert(model, session=s)       # wajib sesi bertransaksi; model harus tipe spec.model
await r.patch(id, fields, expected_version=v, session=s)   # hanya `patchable`; CAS menurut versi
```

- `scoped()` menolak (`ScopeError`): `org_id` kosong atau bukan string, `actor` bukan `ActorRef`, `estate_id`
  bukan string tidak kosong, spec tanpa field dasar (`base_fields=False`), dan `estate_id` hilang untuk spec
  `estate_scoped`.
- Filter pemanggil yang memuat `$where`, `$function`, atau `$accumulator` ditolak.
- `insert` mengisi `id` (uuid4), `org_id`, `version=1`, `created_at`, `updated_at`, `created_by`, `estate_id`
  (bila berscope kawasan), dan `history=[]` (bila ada status). Duplikat kunci → `Duplicate` (409).
- `patch` gagal → baca ulang: tidak ada → `NotFound` (404), ada → `StateConflict` (409).
- Hasil baca tidak pernah memuat `_id`.
- Semua tulis wajib di dalam transaksi (R2). Ini lebih ketat dari spec §5.3 ("money tanpa session").

## Status: `transitions.py`

Lihat ADR 0006. `transition(repo, id, *, field, from_states, to_state, expected_version, reason=None,
set_fields=None, session)`. Aktor diambil dari `repo.ctx` (R21).

## Modul lain

| Modul | Fungsi utama | Catatan |
|---|---|---|
| `flags.py` | `get`, `is_enabled`, `enabled_orgs`, `enable(org_id, actor, *, session)`, `disable(org_id, actor)` | `pd_instance_flags.id = org_id` (R3). `enable` dalam transaksi; `disable` tanpa transaksi |
| `idempotency.py`, `outbox.py` | Lihat `outbox-and-idempotency.md` | `outbox.publish_standalone(...)`: seperti `publish`, tanpa transaksi (satu upsert atomik per `dedup_key`). Hanya untuk pemanggil legacy, yaitu hook BAST (`public_api.record_handover_event`) |
| `numbering.py` | `next_number(session, *, org_id, scope, doc_type, business_date)` | `pd_doc_counters`, di dalam transaksi. Format `TGH-IPL/{scope}/{YYYY}/{000001}`; awalan lain `KWT-IPL`, `NK-IPL`, `KAS`, `RF` |
| `money.py`, `bizdate.py` | Lihat `money.md`, `time.md` | |
| `invariants.py` | `@register_check(code)`, `run(org_id, codes=None)` | Temuan ke `pd_dq_findings`. F1 punya `PD-01` (event outbox `dead`) |
| `migrations.py` | `record_run(org_id, name, outcome, detail=None)`, `tx_probe()` | Dipakai `t0_check` |
| `t0_check.py` | `cd backend && python -m platform_data.t0_check` | Satu baris JSON `{"replica_set": .., "tx_probe": ..}`; exit 0 bila keduanya benar |
| `rate.py` | `hit(org_id, bucket, *, limit, window_seconds)` | Jendela tetap di `pd_rate_counters`; lewat batas → 429 `rate_limited` |
| `failpoints.py` | `hit(name)` | Aktif hanya bila env `PD_TEST_FAILPOINTS=1` |
| `crypto.py` | `encrypt`, `decrypt`, `key_configured`, `mask_tail`, `mask_phone` | Fernet dari env `ESTATE_FIELD_KEY`, dibaca tiap panggilan (tanpa nilai bawaan, tanpa cache). Kunci tidak sah atau token tidak bisa didekripsi → `ConfigMissing` (503). Field terenkripsi bernama `*_enc` dan tidak pernah keluar di DTO. Rotasi kunci belum didukung (lihat `runbooks/estate-f2-pilot.md`) |
| `errors.py` | `PDError` dan turunannya | Lihat tabel di bawah |

## Kode galat (`errors.py`)

| Kelas | Status | `code` |
|---|---|---|
| `NotFound` | 404 | `not_found` |
| `Forbidden` | 403 | `forbidden` |
| `StateConflict` | 409 | `state_conflict` |
| `IllegalTransition` | 409 | `illegal_transition` |
| `Duplicate` | 409 | `duplicate` |
| `IdempotencyKeyRequired` | 428 | `idempotency_key_required` |
| `RequestInProgress` | 409 | `request_in_progress` |
| `IdempotencyKeyReused` | 422 | `idempotency_key_reused` |
| `ReplicaSetRequired` | 503 | `replica_set_required` |
| `EstateNotReady` | 503 | `estate_not_ready` |
| `EstateDisabled` | 503 | `estate_disabled` |
| `RateLimited` | 429 | `rate_limited` |
| `CrossOriginRejected` | 403 | `cross_origin_rejected` |
| `Unauthenticated` | 401 | `unauthenticated` (dengan `WWW-Authenticate: Bearer`) |
| `InvalidCode` | 400 | `invalid_code` |
| `StepUpRequired` | 403 | `step_up_required` |
| `InvalidRequest` | 422 | `invalid_request` |
| `ScopeConflict` | 422 | `scope_conflict` (turunan `InvalidRequest`) |
| `LimitReached` | 409 | `limit_reached` |
| `ConfigMissing` | 503 | `config_missing` |
| `ScopeError`, `TxRequired`, `UnknownCollection`, `FailpointError` | 500 | kode internal |

`estate/api/errors.py` mengubah `PDError` menjadi `application/problem+json`:
`{"type": "urn:estora:problem:<code>", "title", "status", "code", "detail"}`. Untuk 5xx, `detail` diganti
pesan bawaan supaya teks pengembang tidak bocor.

## Koleksi platform

`pd_idempotency_keys`, `pd_outbox_events`, `pd_event_consumptions`, `pd_state_transitions`,
`pd_doc_counters`, `pd_dq_findings`, `pd_migration_runs`, `pd_rate_counters`, `pd_instance_flags`.
Kartu desainnya: `backend/platform_data/design_card.md`.

Koleksi estate F2 (daftar lengkap di `AGENTS.md` bagian 1) didaftarkan lewat `backend/estate/spec_modules.py`.
Kartu desainnya ada di `design_card.md` tiap paket (`estate/identity/`, `estate/communication/`,
`estate/compliance/`).
