# 0019. Nomor yang lead-nya sudah dihapus mendapat lead baru saat mengirim lagi

## Status

Diterima — 2026-12-24. Butir "Layar Kontak WA" diganti oleh 0020.

## Konteks

- ADR 0018 membiarkan perilaku lama untuk lead yang sudah dihapus: kiriman baru dari nomornya lewat kanal yang sama dijawab
  `duplicate: true` dengan id lead yang tidak ada lagi, dan tidak tercatat di mana pun. Penyebabnya, menghapus lead tidak
  menghapus baris `lead_capture_events`.
- Diuji di database uji 2026-12-24 lewat `POST /api/webhooks/web` dan `DELETE /api/leads/{id}`.
- Pemilik repo memutuskan orang yang mengirim lagi harus menjadi lead baru.

## Keputusan

- ADR ini mengganti satu butir ADR 0018, yaitu "Lead yang sudah dihapus tidak dibuat ulang". Butir lain tetap berlaku.
- Bila nomor pengirim tidak punya lead lagi, `process_lead_capture` membuat lead baru seperti untuk nomor baru, dan menjawab
  `duplicate: false`. Lead lama tidak dipulihkan.
- Aturan retry ADR 0018 tetap berlaku sesudah lead dihapus: isi yang sama dari kanal yang sama dalam 7 hari diabaikan. Webhook
  yang dikirim ulang tidak menghidupkan lead yang baru saja dihapus.
- Baris `lead_capture_events` milik lead yang dihapus tetap disimpan. Hanya `dedup_key`-nya diganti menjadi
  `provider:phone:dihapus:<id>`, supaya kunci dasarnya bisa dipakai lead baru.

Alternatif yang ditolak:
- **Menghapus baris tangkapan saat lead dihapus.** Lead yang sudah telanjur dihapus tidak tertolong, dan penanda retry hilang.

## Akibat

- Lead baru diperlakukan penuh sebagai lead baru: dibagikan ke sales, mendapat tugas kontak pertama, dan menjalankan
  `lead.captured` (sapaan dan konversi iklan).
- Nomor spam yang sengaja dihapus muncul lagi bila mengirim isi yang berbeda, atau isi yang sama setelah 7 hari. Untuk nomor
  seperti itu, tandai lead sebagai `lost`, jangan dihapus.
- Layar Kontak WA (`backend/wa_contacts.py`) memakai fungsi yang sama. Menangkap ulang kontak dalam 7 hari sesudah lead-nya
  dihapus masih gagal dengan galat; dulu selalu gagal. Perbaikannya di luar ADR ini.
- Tidak ada indeks baru dan tidak ada migrasi. Lead yang sudah dihapus sebelum perubahan ini ikut tertangani.

## Gerbang

- `backend/tests_security/test_lead_recapture.py`, bagian "lead sudah dihapus": lead baru, hapus dua kali, retry sebelum dan
  sesudah 7 hari, retry dari kanal lain, dan kiriman bersamaan.
