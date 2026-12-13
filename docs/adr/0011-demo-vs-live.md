# 0011. Demo vs live di prototipe

## Status

Diterima — 2026-12-12

## Konteks

- Prototipe aplikasi penghuni (`frontend/src/prototype/`) memutuskan kebenaran di klien: pembayaran, geofence
  gerbang, dan data dari store demo di localStorage.
- Beberapa fitur tetap demo di MVP dengan label yang terlihat (PK-04, DD-20).
- `DEMO_MODE` mati secara bawaan; prototipe tetap punya sakelar demo/live (PK-07).
- Tes yang ada mengunci perilaku demo (RC-5). Tanpa batas tegas, data demo bisa bocor ke jalur live.

## Keputusan

- Struktur layanan (spec §8.1): `services/demo/*` (kode sekarang, dipindah), `services/live/*` (klien API per
  konteks), `services/api/*` (fasad yang memilih menurut mode), `services/mode.js`.
- `demo_allowed = (DEMO_MODE = true) AND (host ∈ host prototipe)`. Bila `false`, hanya rute live yang dimuat.
  Perubahan legacy #7 ada di `PrototypeApp.js`.
- `services/live` tidak boleh mengimpor `services/demo`, store, atau fixture, dan tidak boleh memakai
  `Math.random`.
- Bacaan data `useProto(` diturunkan ke 0 lewat fasad. Jumlahnya dibekukan dan hanya boleh turun.
- Store demo (`rdg_proto_state`) tidak pernah dibaca di mode live. Data live tidak ditulis ke localStorage.
- Layar yang tetap demo memakai `DemoBanner` yang tidak bisa ditutup dan tidak memanggil server.
- Uang dan status diputuskan server di mode live.

## Akibat

- F1 hanya memasang karantina dan ratchet. `services/live/` belum ada; fasad dan mode masuk F2.
- Tes perilaku demo dipindah ke `__tests__/demo/` di F2; tes live menegaskan kebalikannya.
- Hook pre-commit `eslint-live` butuh `frontend/node_modules` (lihat `docs/engineering/testing.md`).

## Gerbang

- G15: `frontend/eslint.config.js` (`no-restricted-imports`), `scripts/gates/g15_prototype_quarantine.py`
  (impor live dan ratchet `useProto(` di `quality/ratchet-baseline.json`).
- G7: `no-restricted-properties` `Math.random` di `services/live`.
- Job CI `frontend` (`yarn lint:live`, jest, build) dan hook pre-commit `eslint-live`.
