# 0016. CSRF legacy: rute tulis menolak Origin asing lewat middleware

## Status

Diusulkan — 2026-12-23. Menunggu persetujuan pemilik. Belum ada kode.

## Konteks

- ADR 0014 melindungi rute estate. Rute legacy belum, dan ADR itu menyebut perubahannya butuh ADR terpisah karena di luar
  daftar tertutup spec §5.4.
- Di deploy HTTPS cookie sesi staf bersifat `SameSite=None`, jadi peramban ikut mengirimnya ke permintaan dari situs lain.
  CORS hanya menahan permintaan yang butuh preflight. Rute tulis tanpa body, dengan formulir, atau dengan unggahan tidak
  butuh preflight. Diuji di database uji 2026-12-23: permintaan seperti itu dari Origin asing diterima dan mengubah data.
- Frontend dan API satu domain di produksi, dan `CORS_ORIGINS=https://${DOMAIN}` sudah disetel di compose.

## Keputusan

- **Middleware ASGI kecil** di modul baru `backend/csrf_guard.py`, dipasang di `server.py` di dalam CORS. Tidak
  menyangga respons, jadi streaming Copilot tidak berubah.
- **Aturannya sama dengan ADR 0014:** semua metode selain `GET`, `HEAD`, `OPTIONS`; asal dari `Origin`, lalu `Referer`, lalu
  `Sec-Fetch-Site`; lolos bila sama dengan `https://<Host>`, terdaftar di `CORS_ORIGINS`, atau bukan dari peramban. `*` dan
  `null` tidak pernah dipercaya. Bearer tidak dikecualikan.
- **Tambahan untuk dev:** bila `COOKIE_SECURE` mati, `http://localhost:<port>` dan `http://127.0.0.1:<port>` lolos, supaya
  frontend di port lain tetap jalan tanpa setelan baru.
- **Dikecualikan:**
  - `/api/webhooks/*`: dipanggil Meta, Google, TikTok, mitra, dan formulir website developer. Tidak memakai cookie sesi.
  - Rute estate: sudah punya penjaga sendiri dengan format galat sendiri.
- **Penolakan:** `403` dengan `{"detail": "..."}` berbahasa Indonesia, sebelum auth dan sebelum tulis apa pun. Origin dan path
  dicatat di log, tanpa cookie atau token.
- **Kode tidak dibagi dengan estate.** Legacy tidak boleh mengimpor isi estate (G3), dan estate yang gagal dimuat tidak boleh
  mematikan perlindungan legacy (ADR 0013). Satu tabel uji dijalankan ke kedua penjaga supaya aturannya tidak berbeda.

Alternatif yang ditolak:
- **Hanya mengganti cookie ke `SameSite=Lax`.** Instance lain di subdomain yang sama tetap dianggap satu situs, jadi
  `demo.<domain>` masih bisa menyerang `hl5.<domain>`.
- **Token CSRF per formulir.** Mengubah ratusan pemanggilan di frontend, dan mudah terlewat di rute baru.
- **Dependensi per router.** Sekitar 100 router; router baru mudah lupa.

## Akibat

- Produksi tidak butuh setelan baru. Halaman di domain lain yang memanggil API selain webhook harus didaftarkan di
  `CORS_ORIGINS`.
- `curl`, skrip, dan panggilan antarserver tanpa `Origin` tetap jalan.
- `GET` tidak diperiksa. `GET` yang mengubah data tetap menjadi celah dan harus diperbaiki di rutenya.

## Gerbang

- `backend/tests_security/test_csrf_legacy.py`: menelusuri semua rute tulis di aplikasi, jadi rute baru otomatis ikut diuji.
  Daftar pengecualian dipatok di uji.
- Uji alur login, unggah, dan streaming dengan Origin sendiri.
