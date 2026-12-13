# Log perubahan OpenAPI estate yang memutus kompatibilitas

Ditulis oleh `backend/tests_estate/test_g17_openapi_snapshot.py` saat `UPDATE_SNAPSHOTS=1` dan
`OPENAPI_ALLOW_BREAKING=<alasan>`. Job CI `contract` (`scripts/gates/g17_openapi_breaking.py`) menolak
perubahan yang memutus bila barisnya tidak ditambahkan di perubahan yang sama. Penjaga data menyetujui
lewat CODEOWNERS (`/quality/`). Jangan mengedit atau menghapus baris lama.

Format: `- <tanggal UTC> · <alasan> · <perubahan>`.

