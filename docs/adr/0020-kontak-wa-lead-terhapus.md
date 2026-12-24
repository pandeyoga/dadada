# 0020. Kontak WA yang lead-nya dihapus bisa dijadikan lead lagi

## Status

Diterima — 2026-12-24

## Konteks

- Menghapus lead tidak mengubah kontaknya di `wa_contacts`. Kontak itu tetap berstatus `captured` atau `linked` dan menunjuk
  lead yang sudah tidak ada.
- Akibatnya di layar Kontak WA dan Inbox (diuji 2026-12-24 di database uji):
  - `wa_contacts.capture` hanya mengambil status `new` dan `skipped`. Tombol "Jadikan lead" di Inbox menjawab "0 lead baru"
    tanpa penjelasan, dan tabel Kontak WA tidak menampilkan tombolnya.
  - Orang yang menulis lagi lewat WhatsApp tidak kembali ke antrean, juga saat `wa.auto_capture_lead` menyala.
  - Kontak yang dikembalikan ke antrean atau diimpor ulang gagal dengan galat `NoneType`, karena aturan retry ADR 0018 dan 0019
    mengembalikan id lead yang sudah dihapus.
- ADR 0019 hanya mencatat gejala terakhir. Butir itu diganti ADR ini.

## Keputusan

- Kontak yang dipilih langsung (`ids` atau `phones`) dan lead-nya sudah dihapus menjadi lead baru. Bila lead-nya masih ada,
  kontak itu tetap dilewati.
- "Jadikan lead semua" (`all_new`) tidak mengikutkan kontak yang lead-nya sudah dihapus.
- Pesan WhatsApp baru dari kontak seperti itu mengembalikannya ke antrean sebagai `new`, dengan pesan baru itu sebagai pesan
  pertama. Bila `wa.auto_capture_lead` menyala, lead baru langsung dibuat.
- `process_lead_capture` dan `lead_recapture.capture_existing` mendapat parameter `allow_recreate` (bawaan `False`), yang
  mematikan aturan retry untuk lead terhapus. Hanya `wa_contacts` yang memakainya: pesan masuk sudah disaring per id pesan di
  `wa_inbound`, dan penangkapan lainnya adalah tindakan staf.
- `GET /api/wa/contacts` menambah `lead_gone`, dan tidak lagi mengirim `lead_id` atau data duplikat dari lead yang sudah
  dihapus. Tabel Kontak WA menampilkan status "Lead dihapus" dan tombol "Jadikan lead" untuk kontak itu.

Alternatif yang ditolak:
- **Mengubah kontak saat lead dihapus** (`master_delete.py`). Kontak dari lead yang sudah telanjur dihapus tidak tertolong.

## Akibat

- Nomor spam yang lead-nya dihapus muncul lagi di antrean bila menulis lagi, sama seperti ADR 0019 untuk formulir.
- Tidak ada indeks baru dan tidak ada migrasi. Status "Lead dihapus" dihitung saat dibaca, tidak disimpan.
- Kontak tetap ikut hitungan "Jadi lead baru" atau "Ditautkan ke lead lama" di layar sampai dijadikan lead lagi.

## Gerbang

- `backend/tests_security/test_wa_contact_recapture.py`.
- `frontend/src/components/wa/__tests__/WaContactsTable.test.js`.
