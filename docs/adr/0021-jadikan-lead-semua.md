# 0021. "Jadikan lead semua" hanya menangkap kontak berstatus Menunggu

## Status

Diterima — 2026-12-24

## Konteks

- Di layar Kontak WA, tombol "Jadikan lead semua (N)" dan dialognya menyebut "Semua N kontak berstatus Menunggu".
- `wa_contacts.capture(all_new=True)` ternyata juga mengambil kontak berstatus `skipped`. Kontak yang sengaja dilewati staf
  ikut menjadi lead, dibagikan ke sales, dan menjalankan `lead.captured` (diuji 2026-12-24 di database uji).

## Keputusan

- `all_new` hanya mengambil kontak berstatus `new`.
- Kontak `skipped` tetap bisa dijadikan lead bila dipilih langsung (`ids` atau `phones`, termasuk tombol di Inbox), atau setelah
  dikembalikan ke antrean.

## Akibat

- Kontak yang dilewati otomatis karena "Duplikat lead" atau "Sudah customer" juga tidak diperiksa ulang oleh tombol ini. Untuk
  memeriksanya lagi, kembalikan dulu ke antrean.
- Lead yang sudah telanjur dibuat dari kontak yang dilewati tidak diubah.

## Gerbang

- `backend/tests_security/test_wa_contact_recapture.py::test_capture_all_leaves_skipped_contacts_alone`.
