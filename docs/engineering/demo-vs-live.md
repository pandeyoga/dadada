# Demo vs live di prototipe

ADR 0011. Spec §8. Gerbang: G15, G7.

## Keadaan sekarang (F1)

- Prototipe aplikasi penghuni ada di `frontend/src/prototype/`. Semua datanya demo.
- Store demo ada di `services/store.js` (kunci localStorage `rdg_proto_state`) dan `services/useStore.js`.
  Fixture ada di `services/fixtures/`. Fasad per konteks ada di `services/api/`.
- Gerbang host ada di `PrototypeApp.js` (`isPrototypeHost` dari `lib/host.js`). Host lain dialihkan.
- Klien live (`services/live/`) **belum ada**. Ia dibangun di F2.
- Backend: `DEMO_MODE` mati secara bawaan (PK-07). Di compose instance nilainya `${DEMO_MODE:-false}`.
  OTP master dan akun demo hanya berlaku dengan `DEMO_MODE=true` (lihat `backend/runtime_config.py`).

## Aturan

1. Data demo tidak pernah masuk jalur live.
   - `services/live/**` tidak boleh mengimpor `services/demo/**`, `store`, `useStore`, atau `fixtures/**`.
   - Ditegakkan `no-restricted-imports` di `frontend/eslint.config.js` (G15) dan pemeriksa impor di
     `scripts/gates/g15_prototype_quarantine.py`.
2. `Math.random` dilarang di `services/live` (G7, `no-restricted-properties`).
3. Jumlah `useProto(` per berkas tidak boleh naik (ratchet G15 di `quality/ratchet-baseline.json`). Targetnya
   turun ke 0 untuk bacaan data, lewat fasad. `useProto` tetap boleh untuk state UI demo.
4. Kebenaran bisnis (uang, status, geofence gerbang) diputuskan server di mode live, tidak di klien.
5. Store demo tidak pernah dibaca dalam mode live. Data live tidak pernah ditulis ke localStorage.
6. Fitur yang tetap demo (PK-04, DD-20) diberi label "demo" yang terlihat dan tidak memanggil server.

## Rencana F2 (spec §8, ringkas)

| Path | Isi |
|---|---|
| `services/demo/*` | Kode `services/api/*` sekarang, dipindah apa adanya. Fungsi yang memutuskan kebenaran di klien diberi nama `demo*` |
| `services/live/*` | Klien `appApi` per konteks |
| `services/api/*` | Fasad dengan nama fungsi sama; memilih demo atau live menurut mode |
| `services/mode.js` | Mode aktif dari `GET /api/resident/v1/app-config` |

- `demo_allowed = (DEMO_MODE = true) AND (host ∈ host prototipe)`. Bila `false`, hanya rute live.
- Galat `problem+json` dipetakan ke pesan Indonesia per `code`. Contoh: `replica_set_required`,
  `estate_not_ready`, `estate_disabled` → "Layanan sedang pemeliharaan".
- `Idempotency-Key` dibuat per aksi pengguna dan dipakai ulang sampai respons final.
- Tes perilaku demo (`__tests__/payments.test.js`, `__tests__/security.test.js`) dipindah ke
  `__tests__/demo/`. Tes live menegaskan kebalikannya.

## Saat menyentuh prototipe

- Kode baru untuk mode live masuk `services/live/`, bukan `services/api/` atau komponen.
- Jalankan `cd frontend && yarn lint:live` dan jest (`CI=true yarn test --watchAll=false`).
- Hook pre-commit `eslint-live` butuh `frontend/node_modules`. Lihat `testing.md`.
