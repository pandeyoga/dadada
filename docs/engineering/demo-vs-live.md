# Demo vs live di prototipe

ADR 0011. Spec §8. Gerbang: G15, G7.

## Keadaan sekarang (F2)

- Prototipe aplikasi penghuni ada di `frontend/src/prototype/`. Mode demo dan live hidup berdampingan.
- Store demo ada di `services/store.js` (kunci localStorage `rdg_proto_state`) dan `services/useStore.js`.
  Fixture ada di `services/fixtures/`. Fasad per konteks ada di `services/api/`.
- Klien live ada di `services/live/` (`http`, `auth`, `household`, `manager`, `errors`). Layar live warga di
  `surfaces/live/`, layar live pengelola di `surfaces/live/manager/`.
- Backend: `DEMO_MODE` mati secara bawaan (PK-07). Di compose instance nilainya `${DEMO_MODE:-false}`.
  OTP master dan akun demo hanya berlaku dengan `DEMO_MODE=true` (lihat `backend/runtime_config.py`).

## Mode: `app-config` (spec §8.2, perubahan legacy #7)

- `services/mode.js` memuat `GET /api/resident/v1/app-config` sekali per pemuatan halaman. Konfigurasinya
  hanya di memori. Pilihan mode per tab disimpan di sessionStorage `rdg_mode`.
- Server: `demo_allowed = (DEMO_MODE = true) AND (host ∈ {localhost, 127.0.0.1} atau host berawalan demo./trial.)`
  (`backend/estate/api/resident_auth_v1.py`). Klien juga mensyaratkan host prototipe (`lib/host.js`).
- `demo_allowed = false` → hanya rute live. `demo_allowed = true` → pemilih mode (`surfaces/ModeChooser.js`)
  dan pita mode (`components/ModeRibbon.js`).
- `app-config` gagal dimuat → layar galat dengan tombol "Coba lagi"; prototipe tidak menebak mode.
- `estate_enabled = false` → semua rute warga live berhenti di `LiveUnavailable` tanpa memanggil server.
  Layar pengelola tidak memakai gerbang ini; server menjawab `estate_disabled` dengan pesannya sendiri.
- `app-config.estate` hanya diisi bila org instance punya tepat satu kawasan `active` (R19): nama dan nomor
  darurat dari kontak `estate_emergency`. `mode.js` selalu menambah 112 di depan.
- Host demo dan trial kini butuh backend yang menjawab `app-config` **dan** `DEMO_MODE=true` agar mode demo
  tersedia. Tanpa backend, prototipe berhenti di layar "Coba lagi". Dengan backend tetapi `DEMO_MODE`
  mati, host itu hanya mendapat rute live.

## Rute live

| Path | Layar | Sesi |
|---|---|---|
| `/app/masuk` | `U2` (Masuk), lewat fasad `services/api/session.js` | Belum masuk |
| `/app/warga` | `LiveHome`: rumah tangga dan peran (`GET /me`), undangan terbuka | Warga |
| `/app/warga/anggota` | `LiveMembers`: daftar anggota, undang dan cabut anggota (*step-up*) | Warga |
| `/app/undangan` | `LiveInvitations`: terima undangan (hanya `unit_code` sebelum diterima, N-24) | Warga |
| `/app/pengelola/setup` | `EstateSetup`: kawasan, cakupan, operator dan rekening, buku, ketentuan, periode go-live, kontak eskalasi, aktivasi. Penugasan staf belum punya layar (pakai `PUT /estates/{eid}/staff`) | Staf (`apiClient`) |
| `/app/pengelola/rumah-tangga` | `HouseholdsAdmin`: rumah tangga, tautan tertunda, batch undangan, kode masuk | Staf (`apiClient`) |

Rute lain dalam mode live (termasuk rute demo) dialihkan ke `/app/warga`; belum masuk → `/app/masuk`.
Label demo di layar §7.7 menyusul di F6.

## Klien live (R15, spec §8.3)

- Hanya `services/api/session.js` yang dipindah: kodenya ke `services/demo/session.js`, dan
  `services/api/session.js` menjadi fasad yang memilih `live/auth` atau demo menurut `getMode()`. Fasad
  `services/api/*` lain masih demo.
- Anggota, undangan, *step-up*, setup, dan rumah tangga pengelola memakai layar live baru. Model demo
  (keluarga/penyewa/ART tanpa masa berlaku dan izin) tidak cocok dengan peran R5.
- Token akses hanya di memori. Refresh lewat cookie `rdg_refresh` (HttpOnly), *single-flight*: satu refresh
  bersamaan, lalu permintaan diulang sekali. Refresh ditolak → sesi berakhir sekali. Antartab, refresh
  memegang kunci Web Locks `rdg-refresh` (bila peramban mendukung), jadi tab kedua mengirim refresh-nya
  sesudah cookie hasil putaran tab pertama tersimpan, bukan cookie lama yang dianggap pakai ulang (R9).
- `rdg_device_id` (uuid perangkat) disimpan di localStorage. Itu pengenal perangkat, bukan data live (§8.2).
- `Idempotency-Key` dibuat per aksi pengguna dan dipakai ulang sampai respons final, termasuk saat
  "Coba lagi" dengan badan yang sama.
- Galat `problem+json` dipetakan ke pesan Indonesia per `code` (`services/live/errors.js`, `messageFor`).
  Contoh: `replica_set_required`, `estate_not_ready`, `estate_disabled` → "Layanan sedang pemeliharaan".
- Admin kawasan yang bukan owner org tidak bisa membaca daftar kawasan. Layar rumah tangga memakai
  `?kawasan=<eid>` dari tautan owner org (lihat `f2-follow-ups.md`).
- Tes live ada di `frontend/src/prototype/__tests__/live/`. Tes perilaku demo tetap di `__tests__/`.

## Tindak lanjut yang diketahui

- `frontend/scripts/prototype-screens.js` belum punya *stub* `app-config`. Dengan build sekarang, skrip
  berhenti di layar "Coba lagi" dan tidak sampai ke `/app/demo`. Perlu *stub* `GET
  /api/resident/v1/app-config` (`demo_allowed: true`) di server statis skrip. Dicatat di `f2-follow-ups.md`.

## Aturan

1. Data demo tidak pernah masuk jalur live.
   - `services/live/**` tidak boleh mengimpor `services/demo/**`, `store`, `useStore`, atau `fixtures/**`.
   - Ditegakkan `no-restricted-imports` di `frontend/eslint.config.js` (G15) dan pemeriksa impor di
     `scripts/gates/g15_prototype_quarantine.py`. ESLint (`yarn lint:live`, hook `eslint-live`) juga
     memeriksa layar live `surfaces/live/**` dan `lib/useLive.js`; pemeriksa G15 Python masih hanya
     `services/live`.
2. `Math.random` dilarang di kode live (`services/live`, `surfaces/live`, `lib/useLive.js`; G7,
   `no-restricted-properties`).
3. Jumlah `useProto(` per berkas tidak boleh naik (ratchet G15 di `quality/ratchet-baseline.json`). Targetnya
   turun ke 0 untuk bacaan data, lewat fasad. `useProto` tetap boleh untuk state UI demo.
4. Kebenaran bisnis (uang, status, geofence gerbang) diputuskan server di mode live, tidak di klien.
5. Store demo tidak pernah dibaca dalam mode live. Data live tidak pernah ditulis ke localStorage.
6. Fitur yang tetap demo (PK-04, DD-20) diberi label "demo" yang terlihat dan tidak memanggil server.

## Saat menyentuh prototipe

- Kode baru untuk mode live masuk `services/live/`, bukan `services/api/` atau komponen.
- Jalankan `cd frontend && yarn lint:live` dan jest (`CI=true yarn test --watchAll=false`).
- Hook pre-commit `eslint-live` butuh `frontend/node_modules`. Lihat `testing.md`.
