# 0014. CSRF estate: rute tulis menolak Origin asing, dipasang terpusat

## Status

Diterima — 2026-12-13

## Konteks

- Sesi staf legacy memakai cookie `access_token`. Bila `COOKIE_SECURE=true`, cookie itu `SameSite=None`
  (`backend/db.py`). Peramban melampirkannya ke POST lintas situs.
- Tinjauan akhir F1 membuktikan serangan: form POST dari situs lain ke
  `POST /api/manager/v1/instance/estate-disable` dengan cookie owner dijawab 200 dan flag berubah.
- CORS tidak cukup. Form biasa tidak memicu preflight. Bawaan `CORS_ORIGINS` di dev adalah `*`, dan
  Starlette memantulkan Origin apa pun saat ada cookie.
- Legacy juga tanpa pertahanan CSRF. Mengubah legacy di luar daftar tertutup spec §5.4 butuh ADR terpisah,
  jadi ADR ini hanya untuk estate. Rute uang F2 tidak boleh terbuka seperti ini.

## Keputusan

- **Cek Origin di server, bukan token CSRF.** `estate.api.deps.require_same_origin` berlaku untuk semua
  metode kecuali `GET`, `HEAD`, `OPTIONS`.
  - Asal permintaan diambil dari `Origin`. Bila tidak ada, dari skema+host `Referer`. `Referer` yang bukan URL
    dianggap `null`.
  - Lolos bila tidak ada `Origin` maupun `Referer`. Itu bukan peramban (curl, skrip runbook), jadi tidak bisa
    menunggangi cookie korban. Pengecualian: bila `Sec-Fetch-Site` ada dan bukan `same-origin`/`none`,
    permintaan berasal dari peramban di situs lain dan ditolak.
  - Lolos bila Origin sama dengan `https://<Host>` (frontend dan API satu domain lewat Caddy). `http://<Host>`
    hanya lolos bila `COOKIE_SECURE` mati (dev). Di deploy HTTPS, penyerang di jaringan yang sama bisa
    menyajikan halaman `http://<domain>` palsu; cookie `Secure` tetap ikut ke POST `https://`, jadi
    origin `http://` tidak boleh dipercaya.
  - Lolos bila Origin terdaftar di `CORS_ORIGINS` atau `ESTATE_TRUSTED_ORIGINS` (dipisah koma; huruf besar
    dan `/` di akhir diabaikan). `*` dan `null` tidak pernah dipercaya.
  - Selain itu `403 cross_origin_rejected` (problem+json), sebelum auth dan sebelum tulis apa pun.
- **Dipasang terpusat.** `estate.public_api.register` memasang dependensi itu di setiap router dalam
  `estate.api.ROUTERS`. Router baru otomatis terlindungi; penulis rute tidak bisa lupa.
- **Bearer tidak dikecualikan.** Klien peramban di domain lain yang memakai header `Authorization` tetap harus
  didaftarkan. Satu aturan lebih mudah diaudit.

## Akibat

- Produksi tidak perlu konfigurasi baru: `CORS_ORIGINS=https://${DOMAIN}` sudah ada di compose.
- Dev dengan frontend di port lain (mis. `http://localhost:3000` ke backend `:8001`) wajib menyetel
  `CORS_ORIGINS` atau `ESTATE_TRUSTED_ORIGINS` ke origin frontend. Tanpa itu, tulis estate dari peramban
  ditolak 403.
- Runbook yang memakai `curl` tanpa `Origin` tetap jalan.
- Body permintaan diurai FastAPI sebelum dependensi berjalan. Permintaan asing dengan body tidak valid
  mendapat 400, bukan 403, tanpa efek samping. Rute unggah (multipart) di F2 wajib memeriksa Origin
  sebelum menyimpan berkas.
- Rute legacy tetap tanpa pertahanan CSRF (`docs/engineering/f1-follow-ups.md`).

## Gerbang

- `backend/tests_estate/test_estate_csrf.py`. Uji pertama menelusuri semua rute estate bermetode tidak aman di
  aplikasi, jadi rute baru otomatis ikut diuji.
