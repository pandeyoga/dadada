# Runbook: temuan kualitas data (DQ)

Kode: `backend/platform_data/invariants.py`, `backend/estate/jobs.py`. Koleksi: `pd_dq_findings`.

## Cara kerja

- Pemeriksa invarian didaftar dengan `@invariants.register_check("<kode>")`. Setiap pemeriksa mengembalikan
  daftar `Finding(check, severity, entity_type, entity_id, detail)`.
- `invariants.run(org_id, codes=None)` menjalankan pemeriksa dan meng-*upsert* temuan per
  `(org_id, check, entity_key)`. `entity_key` = `<entity_type>:<entity_id>`.
- Temuan yang tidak muncul lagi menjadi `resolved` otomatis. Temuan yang muncul lagi dibuka ulang (`open`).
- Pemeriksa yang galat menghasilkan temuan `warning` dengan `entity_type = check` dan detail
  "pemeriksa gagal: ...". Temuan lamanya tidak di-*resolve*.
- `severity`: `critical` atau `warning`.

Jadwal (hanya org dengan `estate.enabled`, hanya bila transaksi tersedia):

| Job | Jadwal | Pemeriksa |
|---|---|---|
| `estate_outbox_alerts` | tiap 60 detik | `PD-01` |
| `estate_invariants_nightly` | cron 19:30 UTC (02:30 WIB) | semua |

Pemeriksa di F1: hanya `PD-01` (event outbox `dead`, `warning`). Invarian bisnis I-01..I-24 menyusul
bersama fiturnya. Temuan kritis uang (I-07, I-09, I-10) akan mengirim peringatan ke pengelola keuangan (F3).

## Gejala

- `/api/estate/ready` memuat `{"code": "dq_open", "value": N}` di `warnings`. N = jumlah temuan terbuka di
  semua org. Ini tidak memblokir apa pun.
- Log `pemeriksa <kode> gagal` di backend.

## Langkah

Jalankan di subshell yang sudah `source deploy/lib.sh` (lihat `t0-replica-set.md`).

**1. Lihat temuan terbuka.**

```bash
dc <inst> exec -T backend python -c "
import asyncio
from platform_data import collections, specs
async def main():
    f = {'_id': 0, 'org_id': 1, 'check': 1, 'severity': 1, 'entity_type': 1, 'entity_id': 1,
         'detail': 1, 'first_seen_at': 1, 'last_seen_at': 1}
    async for d in collections.raw(specs.DQ_FINDINGS).find({'status': 'open'}, f).limit(100):
        print(d)
asyncio.run(main())"
```

Langkah berikutnya:

2. **Prioritaskan.** `critical` dulu. Temuan dengan `entity_type = check` berarti pemeriksanya sendiri rusak:
   perbaiki kodenya, jangan datanya.
3. **Cari runbook per kode.**

   | Kode | Arti | Runbook |
   |---|---|---|
   | `PD-01` | Event outbox `dead` | `outbox-failure.md` |
   | I-xx | Invarian bisnis (spec §6.3) | Ditambahkan bersama pemeriksanya |

4. **Perbaiki lewat penulisnya.** Data estate hanya diubah lewat `service.py` pemilik koleksi dan
   `transitions` (ADR 0006), supaya riwayat, versi, dan outbox tetap benar. Koreksi uang lewat pembalikan atau
   nota kredit (ADR 0003), tidak pernah dengan mengedit nominal.
5. **Jalankan ulang pemeriksa** untuk org itu dan pastikan temuan menjadi `resolved`:
   ```bash
   dc <inst> exec -T backend python -c "import asyncio; from platform_data import invariants; print(asyncio.run(invariants.run('<org_id>', ['PD-01'])))"
   ```
   Keluaran: `{'checked': [...], 'open': N, 'new': N, 'resolved': N}`.
6. **Catat di tiket**: kode, entitas, sebab, perbaikan, dan siapa yang menyetujui.

## Yang tidak boleh

- Jangan menyetel `status: resolved` secara manual di Mongo. Status hanya ditulis `invariants.run`.
- Jangan menghapus temuan. Temuan adalah jejak audit.
- Jangan menulis koleksi estate langsung lewat mongosh untuk "membereskan" temuan.
- Jangan menyalin `detail` yang memuat data pribadi ke kanal publik.
