# Log perubahan OpenAPI estate yang memutus kompatibilitas

Ditulis oleh `backend/tests_estate/test_g17_openapi_snapshot.py` saat `UPDATE_SNAPSHOTS=1` dan
`OPENAPI_ALLOW_BREAKING=<alasan>`, atau oleh `scripts/gates/g17_openapi_breaking.py --write-log <alasan>`.
Job CI `contract` (skrip yang sama) menolak perubahan yang memutus bila barisnya tidak ditambahkan di
perubahan yang sama, dan menolak bila entri lama diubah atau dihapus. Penjaga data menyetujui lewat
CODEOWNERS (`/quality/`).

Format: `- <tanggal UTC> · <alasan> · <perubahan>`.

