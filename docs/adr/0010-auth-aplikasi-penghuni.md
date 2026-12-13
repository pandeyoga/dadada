# 0010. Auth aplikasi penghuni: token `resident_app`, perangkat, *step-up*, reuse P0

## Status

Diterima — 2026-12-12

## Konteks

- P0 sudah membangun OTP portal (`portal_otps`, ber-HMAC) dan kode sekali-pakai dari staf untuk login tanpa WA
  resmi (PK-06).
- Token portal lama berlaku 12 jam tanpa pencabutan (R5 §4.6). Itu terlalu lemah untuk aplikasi warga.
- Staf (satpam, pengelola) sudah punya login legacy dan RBAC.
- Kode staf adalah jalur pengambilalihan akun paling mudah (DD-31).
- Rahasia bawaan dan acak yang bisa ditebak adalah celah P0 yang sudah ditutup; kode baru tidak boleh
  mengulanginya.

## Keputusan

- Identitas login warga = `portal_users` legacy, satu per `(org_id, phone)` (DD-06). Tanpa pendaftaran mandiri:
  identitas lahir dari undangan atau pemberian akses staf (DD-29).
- OTP memakai modul P0, dengan parameter `purpose` (`login`/`step_up`) (DD-05).
- Token akses bertipe `resident_app`, 15 menit, ditandatangani kunci env `APP_TOKEN_SECRET` tanpa nilai bawaan.
  Refresh opak berputar per perangkat (`app_devices`), di cookie HttpOnly/Secure/SameSite=Strict. Refresh dipakai
  ulang → perangkat dicabut.
- Otorisasi warga dievaluasi dari DB setiap permintaan; token hanya membawa identitas (DD-07).
- *Step-up* dengan kode staf wajib alasan, entri audit, dan notifikasi ke semua pemilik. Ganti tujuan refund juga
  butuh persetujuan pengelola (penyetuju ≠ penerbit kode) dan masa tunggu 24 jam (DD-31).
- Satpam dan pengelola memakai login staf legacy + `estate_staff_assignments` (DD-08), lewat adapter
  `staff_auth`. Owner/admin org mengikuti R4.
- Tidak ada nilai bawaan untuk env rahasia (`*SECRET*`, `*KEY*`, `*PASSWORD*`, `*OTP*`, `*PEPPER*`, `*TOKEN*`).
  Kode, token, dan id tidak memakai modul `random` atau `Math.random`.

## Akibat

- F1 hanya membangun jalur staf: `estate/adapters/staff_auth.py` (`current_staff`, `has_org_role`, `ctx_of`,
  `audit`) dan dependensi `require_org_owner`. Rute warga, token `resident_app`, perangkat, dan *step-up* masuk F2.
- `x-authz` baru (warga, satpam, mitra) wajib membawa probe walker G10.
- Mode Pembeli tetap memakai token portal lama (12 jam) untuk `/api/portal/*`; keterbatasan ini diterima sampai P1.

## Gerbang

- G6 (`scripts/gates/g06_secret_defaults.py`): env rahasia tanpa nilai bawaan, di kode dan compose.
- G7 (`scripts/gates/g07_no_insecure_random.py`, eslint `no-restricted-properties` di klien live).
- G12 (`scripts/gates/g12_secret_scan.sh`): rahasia ter-commit.
- G10 (lintas tenant) dan G3/G19 (jalan ke `security`/`rbac` hanya lewat adapter).
