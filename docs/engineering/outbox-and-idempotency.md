# Idempotensi dan outbox

ADR 0009. Kode: `backend/platform_data/idempotency.py`, `backend/platform_data/outbox.py`,
`backend/estate/jobs.py`. Gerbang: G9. Runbook: `runbooks/outbox-failure.md`.

## Idempotency-Key

Koleksi `pd_idempotency_keys`, unik `(org_id, actor_key, route, key)`, TTL 24 jam.

| Situasi | Hasil |
|---|---|
| Header tidak ada, atau tidak cocok `^[A-Za-z0-9_-]{8,128}$` | 428 `idempotency_key_required` |
| Kunci baru | Dijalankan. Catatan `in_progress` dengan lease 60 detik |
| Kunci sama, body sama, sudah selesai | Respons tersimpan diputar ulang |
| Kunci sama, body sama, lease masih aktif | 409 `request_in_progress` |
| Kunci sama, body sama, lease habis (crash) | Diambil alih; id catatan berputar sebagai token pagar |
| Kunci sama, body beda | 422 `idempotency_key_reused` |

- Hash body = sha256 JSON kanonik (kunci terurut). Body bukan JSON di-hash mentah.
- Penandaan selesai (`complete`) ditulis **di dalam** transaksi bisnis yang sama. Efek dan catatan
  `completed` jadi atomik.
- Bila fungsi gagal, `abandon` menghapus catatan `in_progress`. Klien boleh mencoba lagi dengan kunci sama.

Pola di rute (lihat `estate_enable` di `backend/estate/api/manager_v1.py`):

```python
_IDEM = Depends(require_idempotency("manager.v1.<nama-rute>"))

async def handler(user = Depends(require_org_owner), _g = _GATE, idem: IdemRequest = _IDEM):
    async def fn(session):
        ...                                  # semua tulis memakai `session`
        return 200, {"...": "..."}           # body harus dict
    status, body, replayed = await idempotency.execute(
        org_id=idem.org_id, actor_key=idem.actor_key, route=idem.route,
        key=idem.key, body_hash=idem.body_hash, fn=fn)
```

`require_idempotency` menandai dependensinya dengan `_pd_idempotency = True`. G9 membaca tanda itu.

## Outbox transaksional

Koleksi `pd_outbox_events` (unik `dedup_key`) dan `pd_event_consumptions` (unik per event dan handler).

Menerbitkan event, di dalam transaksi bisnis:

```python
await outbox.publish(session, org_id=org, topic="bill.issued",
                     aggregate={"type": "bill", "id": bill_id}, payload={...},
                     dedup_key=f"bill.issued:{bill_id}")
```

- `dedup_key` cukup unik di dalam org. Jangan menambahkan `org_id` sendiri.
- `publish` menyimpan kuncinya berawalan org: `f"{org_id}:{dedup_key}"` (`outbox.stored_dedup_key`).
  Contoh di atas tersimpan sebagai `org-a:bill.issued:b1`. Indeks `uq_outbox_dedup` unik global, jadi
  tanpa awalan ini kunci yang sama dari org lain akan tertelan diam-diam.
- Handler dan kueri langsung ke `pd_outbox_events` melihat kunci yang sudah berawalan.
- `publish` tanpa sesi bertransaksi → `TxRequired`. Mengembalikan `False` bila kunci yang sama sudah ada
  di org itu.
- Event ikut batal bila transaksi batal. Dispatcher dibangunkan hanya setelah commit.

Handler:

```python
@outbox.handler("bill.issued", "notify")
async def notify(event: dict, session) -> None:
    ...   # tulis di `session`; efek luar (WA) harus aman diulang
```

- Modul handler estate didaftarkan di `HANDLER_MODULES` (`backend/estate/handler_modules.py`, hanya
  literal). `estate.public_api` mengimpornya saat dimuat; modul yang gagal dimuat hanya dicatat di log.
- Konsumsi dicatat di `pd_event_consumptions` dalam transaksi handler. Event yang diproses dua kali
  menghasilkan efek sekali.
- Galat handler dicatat di `last_error` (maks 2000 karakter).

Dispatcher (`dispatch_once`):
- Klaim `find_one_and_update`: `status=pending`, `available_at ≤ now`, lease kosong atau habis.
  Lease 30 detik, `attempts + 1`.
- Hasil hanya ditulis bila lease klaim masih utuh (pagar).
- Gagal → *backoff* `5 detik × 2^(attempts−1)`, maksimal 1 jam.
- Setelah 10 kali gagal (`MAX_ATTEMPTS`) → `dead`.
- `retry_dead(org_id, event_id)`: kembalikan event `dead` ke `pending` dengan `attempts = 0`.
- `stats(org_id=None)`: `pending`, `dead`, `oldest_pending_age_seconds`.

## Job (R13)

| Job | Jadwal | Isi |
|---|---|---|
| `estate_outbox_dispatch` | tiap 2 detik, dibangunkan setelah `publish` | `dispatch_once` untuk org yang estate-nya menyala |
| `estate_outbox_alerts` | tiap 60 detik | Pemeriksa `PD-01` (event `dead` → temuan DQ) dan log peringatan bila lag > 60 detik |
| `estate_invariants_nightly` | cron 19:30 UTC | Semua pemeriksa invarian |
| `estate_handover_reconcile` | tiap 15 menit, dibangunkan setelah estate dinyalakan | BAST `issued` tanpa kepemilikan/tautan `open` dan BAST `cancelled` yang kepemilikannya masih `active`, di unit cakupan aktif → event `handover.*` (dedup sama dengan hook; maks 100 per transaksi) |
| `estate_member_validity_sweep` | tiap 15 menit | Undangan anggota lewat 72 jam dan anggota yang `valid_until`-nya lewat (zona kawasan) → `expired` |

Semua job hanya berjalan bila transaksi tersedia dan hanya untuk org dengan `estate.enabled`. Job menelan
galatnya sendiri.

## Peringatan tidak memblokir (DD-26)

- Lag outbox, event `dead`, dan temuan DQ terbuka hanya muncul di `warnings` `/api/estate/ready`.
- Semua itu tidak pernah membuat estate tidak siap dan tidak pernah memblokir rute.
- Diuji: `test_pd_readiness.py::test_warnings_do_not_block`, `test_pd_outbox.py::test_dead_event_does_not_block_routes`.

## Uji wajib handler

- Event diproses dua kali → efek sekali.
- Handler gagal → retry, lalu `dead`, tanpa memblokir rute.
- Dispatcher bersamaan → efek sekali (`test_pd_outbox.py::test_concurrent_dispatch_effect_once`).
