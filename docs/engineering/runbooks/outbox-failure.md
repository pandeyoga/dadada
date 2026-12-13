# Runbook: outbox gagal atau tertinggal

ADR 0009. Panduan: `docs/engineering/outbox-and-idempotency.md`. Spec M-06, DD-26.

**Prinsip:** outbox yang gagal tidak pernah memblokir rute dan tidak membuat estate tidak siap.
`/api/estate/ready` tetap 200. Jangan mematikan estate hanya karena outbox.

## Gejala

- `curl -fsS https://<domain>/api/estate/ready` memuat `warnings`:
  - `{"code": "outbox_lag_seconds", "value": N}`: event `pending` tertua lebih tua dari 60 detik;
  - `{"code": "outbox_dead", "value": N}`: ada event `dead` (10 kali gagal).
- Log backend: `estate: outbox lag N detik (org ...)`, `handler outbox <topik>/<handler> gagal: ...`,
  `estate: dispatch outbox gagal`.
- Temuan DQ `PD-01` (event outbox mati) terbuka di `pd_dq_findings`. Lihat `dq-findings.md`.

Angka di `warnings` mencakup semua org di instance. Rinciannya per org lewat perintah di bawah.

## Perintah

Jalankan di subshell yang sudah `source deploy/lib.sh` (lihat `t0-replica-set.md`). Perintah Python berjalan di
container backend dan memakai env instance itu.

Ringkasan (semua org; ganti `stats()` dengan `stats("<org_id>")` untuk satu org):

```bash
dc <inst> exec -T backend python -c "import asyncio; from platform_data import outbox; print(asyncio.run(outbox.stats()))"
```

Daftar event `dead` (tanpa `payload`, yang bisa memuat data pribadi):

```bash
dc <inst> exec -T backend python -c "
import asyncio
from platform_data import collections, specs
async def main():
    q = {'status': 'dead'}
    f = {'_id': 0, 'id': 1, 'org_id': 1, 'topic': 1, 'attempts': 1, 'last_error': 1, 'updated_at': 1}
    async for e in collections.raw(specs.OUTBOX_EVENTS).find(q, f).limit(50):
        print(e)
asyncio.run(main())"
```

Org yang estate-nya menyala (dispatcher hanya melayani org ini):

```bash
dc <inst> exec -T backend python -c "import asyncio; from platform_data import flags; print(asyncio.run(flags.enabled_orgs()))"
```

Log: `dc <inst> logs --since 1h backend | grep -e 'estate:' -e 'outbox'`.

## Diagnosis

| Keadaan | Kemungkinan sebab | Tindakan |
|---|---|---|
| Lag naik, tidak ada `dead`, log diam | Dispatcher tidak jalan untuk org itu: `estate.enabled` mati, atau transaksi tidak tersedia | Periksa `/api/estate/ready` (`replica_set_required`?) dan flag org. Event menunggu sampai estate menyala; itu benar |
| Lag naik, log `handler ... gagal` berulang | Handler gagal dan sedang *backoff* (5, 10, 20, … detik, maks 1 jam) | Perbaiki sebab di handler atau kanal luar. Event dicoba lagi otomatis |
| `dead` bertambah | Handler gagal 10 kali | Perbaiki sebabnya dulu, lalu coba ulang (di bawah) |
| `last_error` berisi `E11000 duplicate key` | Handler menulis kunci yang sudah ada | Itu kegagalan handler, bukan sukses. Perbaiki kode handler |

## Mencoba ulang event `dead`

Hanya setelah sebab kegagalan diperbaiki. Aman diulang, karena konsumsi tercatat per handler di
`pd_event_consumptions` (efek sekali).

```bash
dc <inst> exec -T backend python -c "import asyncio; from platform_data import outbox; print(asyncio.run(outbox.retry_dead('<org_id>', '<event_id>')))"
```

- `True`: event kembali `pending`, `attempts = 0`, dispatcher dibangunkan.
- `False`: event tidak ada, bukan milik org itu, atau sudah tidak `dead`.
- Pantau lagi `stats`. Temuan `PD-01` menjadi `resolved` pada putaran `estate_outbox_alerts` berikutnya
  (tiap 60 detik) bila event tidak lagi `dead`.

## Yang tidak boleh

- Jangan menghapus atau menyunting dokumen `pd_outbox_events` atau `pd_event_consumptions` secara manual.
- Jangan mengubah `status` event lewat Mongo. Pakai `retry_dead`.
- Jangan menaikkan `MAX_ATTEMPTS` atau mematikan job untuk "menenangkan" peringatan.

## Catatan F1

- F1 belum punya handler produksi, topik bisnis, kanal WA, maupun layar atau tugas pengelola untuk event
  `dead`. Penghitung dasbor dan tugas pengelola (spec §5.3) menyusul di fase berikutnya.
- SOS tidak bergantung pada outbox untuk status di aplikasi warga (spec §5.6). Itu berlaku saat SOS dibangun.
