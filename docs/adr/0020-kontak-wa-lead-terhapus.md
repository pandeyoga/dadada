# 0020. Staf yang menangkap kontak WA mendapat lead baru bila lead lamanya sudah dihapus

## Status

Diusulkan — 2026-12-24. Menunggu persetujuan pemilik. Belum ada kode.

## Konteks

- `wa_contacts.capture()` memakai `engine.process_lead_capture`, jadi terkena aturan retry ADR 0018 dan 0019: isi yang sama dari
  kanal yang sama dalam 7 hari diabaikan. Isi kontak selalu `first_message` yang sama, sehingga tindakan staf selalu tampak
  seperti retry.
- Bila lead-nya sudah dihapus, jawabannya id lead yang tidak ada lagi. `_create_lead()` tidak memeriksanya: `capture()` mencatat
  `'NoneType' object is not subscriptable` di `errors`, tidak ada lead, dan satu baris riwayat tertulis pada lead yang sudah
  dihapus.
- Diuji di database uji 2026-12-24. Galat yang sama muncul untuk staf dan untuk tangkap otomatis (`actor="webhook"`).
- Kontak yang sudah ditangkap tetap berstatus `captured` setelah lead-nya dihapus, dan `capture()` hanya memproses `new` dan
  `skipped`. Tombol "Jadikan lead" di Inbox untuk nomor itu menjawab 0 lead tanpa penjelasan.
- `backend/engine.py`, `backend/lead_recapture.py`, dan `backend/wa_contacts.py` di luar daftar tertutup spec §5.4 (ADR 0008).

## Keputusan

- **A1. Tindakan staf bukan retry.** `process_lead_capture` dan `capture_existing` mendapat parameter `by_staff` (bawaan
  `False`). Bila `True` dan nomor itu tidak punya lead lagi, pemeriksaan retry dilewati dan lead baru dibuat seperti di ADR 0019.
- **A2. Pembedanya `actor`.** `_create_lead()` mengirim `by_staff=True`, kecuali `actor="webhook"` dari `wa_inbound`.
- **A3. Tangkap otomatis tetap tunduk pada aturan retry.** Bila yang dikembalikan lead yang sudah dihapus, kontak dihitung
  `skipped` dengan alasan `lead_deleted`. Status kontak tidak diubah, tidak ada galat, dan tidak ada riwayat yang tertulis.
- **B (opsional, menunggu pilihan pemilik). Kontak `captured` atau `linked` yang lead-nya sudah tidak ada** ikut diproses bila staf
  memilihnya langsung (`ids` atau `phones`). "Jadikan lead semua" dan tangkap otomatis tidak ikut.
  Ini menjangkau tombol di Inbox. Layar Kontak WA tetap hanya menampilkan tombolnya untuk kontak `new`.
- Aturan 0018 dan 0019 untuk webhook, formulir, dan antrean gagal tidak berubah.

Alternatif yang ditolak:
- **Membuat lead baru juga untuk `actor="webhook"`.** Lead yang baru dihapus bisa hidup lagi tanpa keputusan siapa pun (ADR 0019).
- **Mengganti `dedup_key` dari `wa_contacts`.** Aturan kunci tangkapan jadi ditulis di dua modul.
- **Kanal terpisah untuk staf, misalnya `whatsapp_manual`.** Sumber lead dan `first_touch` berubah, dan retry webhook tidak
  mengenali lead yang dibuat staf.

## Akibat

- Lead baru diperlakukan penuh sebagai lead baru: `lead.captured` berjalan lagi (sapaan dan konversi iklan), sama seperti ADR 0019.
- "Jadikan lead semua" juga tindakan staf. Kontak `new` yang lead-nya pernah dihapus ikut mendapat lead baru.
- Klik ganda tetap menghasilkan satu lead, karena ditahan indeks unik `uq_leads_phone`.
- Tidak ada indeks baru, migrasi, atau perubahan API dan layar.
- Di luar ADR ini: bila tangkap otomatis menyala dan lead-nya dihapus, pesan WhatsApp berikutnya dari nomor itu belum membuat lead
  dan kontaknya tidak kembali ke antrean.

## Gerbang

- `backend/tests_security/test_wa_capture_deleted.py` (baru): staf mendapat tepat satu lead baru tanpa galat, klik bersamaan,
  tangkap otomatis tidak menghidupkan lead, dan retry webhook sesudah lead baru dibuat tidak menulis apa pun.
- `test_retry_does_not_bring_a_deleted_lead_back` di `backend/tests_security/test_lead_recapture.py` tetap lulus tanpa diubah.
- Ratchet legacy (`quality/ratchet-baseline.json`) tidak naik.
