# 0018. Kiriman ulang dari nomor yang sudah punya lead dicatat, bukan dibuang

## Status

Diterima — 2026-12-24. Butir "Lead yang sudah dihapus" diganti oleh 0019.

## Konteks

- `engine.process_lead_capture` langsung menjawab duplikat bila `provider:phone` sudah ada di `lead_capture_events`. Kiriman
  berikutnya dari nomor itu tidak meninggalkan pesan, catatan, notifikasi, atau perubahan `last_touch`, tanpa batas waktu.
- Bila lead berasal dari kanal lain, kunci itu belum ada. Lead kedua lalu ditolak indeks unik `uq_leads_phone`, masuk antrean
  gagal sebagai gangguan sementara, dan tetap gagal setelah tiga kali dicoba ulang (audit A1-08, E-14, R4-12).
- Diuji di database uji 2026-12-24: keduanya terjadi lewat `POST /api/webhooks/web`.
- `backend/engine.py` di luar daftar tertutup spec §5.4, jadi perubahannya butuh ADR (ADR 0008).

## Keputusan

- **Satu nomor tetap satu lead.** `process_lead_capture` mencari lead dari nomornya dulu, dari kanal mana pun. Bila ada, kiriman
  dicatat pada lead itu oleh modul baru `backend/lead_recapture.py`, dan jawabannya tetap `duplicate: true`.
- **Retry dibedakan dari kiriman baru lewat isinya.** Isi = `message` dan `interest`. Isi yang sama dari kanal yang sama dalam 7
  hari dianggap retry dan tidak menulis apa pun. Setelah 7 hari dianggap kiriman baru, karena formulir sering berisi teks bawaan.
- **Kiriman bersamaan** ditahan indeks unik `(org_id, dedup_key)` yang sudah ada, dengan kunci
  `provider:phone:<sidik isi>:<tanggal UTC>`. Tidak ada indeks baru dan tidak ada migrasi.
- **Yang dicatat:** pesan di percakapan lead, `last_touch`, riwayat lead, dan satu baris `lead_capture_events`.
- **Notifikasi** lewat event baru `lead.recaptured` di event bus legacy, ke pemilik lead. Bila pemilik kosong atau nonaktif, ke
  manajer sales. Satu kiriman menghasilkan satu notifikasi walaupun event diproses dua kali.
- **Tidak berubah:** tahap lead (yang `lost` tetap `lost`), pemilik, `first_touch`, dan jendela 24 jam WhatsApp, karena formulir
  bukan pesan WhatsApp.
- **Gagal di tengah:** semua catatan kiriman itu dibatalkan, lalu galat diteruskan ke antrean gagal supaya percobaan ulang
  mencatatnya dari awal.

Alternatif yang ditolak:
- **Hanya memberi umur pada kunci dedup.** Sesudah umurnya lewat, lead baru tetap ditolak indeks unik nomor.
- **Mengirim ulang `lead.captured`.** Event itu mengirim template sapaan dan melaporkan konversi `Lead` kedua ke platform iklan.
- **Cukup `message.received`.** Event itu hanya menjalankan aturan kata kunci, jadi pemilik belum tentu diberi tahu.

## Akibat

- `message.received` tetap terbit untuk pesan baru, sama seperti pesan masuk lain. Aturan kata kunci yang aktif bisa membalas
  dengan template WhatsApp.
- Webhook ini tanpa auth. Siapa pun yang tahu nomor sebuah lead bisa menambah pesan dan notifikasi pada lead itu.
- Kiriman tanpa `message` dan `interest` dari kanal yang sudah pernah tercatat tetap diabaikan. Kiriman pertama dari kanal lain
  selalu dicatat.
- Kolom yang tidak dikenal `WebhookLead` dibuang sebelum sampai ke sini. Data seperti jumlah unit harus ada di `message`.
- Lead yang sudah dihapus tidak dibuat ulang, sama seperti sebelumnya.
- Jalur mitra dan showroom publik memeriksa nomor sendiri sebelum `process_lead_capture`, jadi tidak berubah.

## Gerbang

- `backend/tests_security/test_lead_recapture.py`: pesan berbeda, retry berurutan dan bersamaan, batas 7 hari, lintas kanal,
  pemilik nonaktif, gagal di tengah, dan lead org lain.
- Ratchet legacy (`quality/ratchet-baseline.json`) tidak naik.
