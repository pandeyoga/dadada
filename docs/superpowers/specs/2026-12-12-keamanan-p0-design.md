# Perbaikan keamanan P0: desain singkat

**Tanggal:** 2026-12-12

**Dasar:** audit [`docs/audit/2026-12-12-audit-skema-lanjutan.md`](../../audit/2026-12-12-audit-skema-lanjutan.md)
- §5: temuan S-01..S-08.
- §8.2: langkah P0-A..P0-E.
- Rincian di [`R3-keamanan-data.md`](../../audit/skema-2026-12/round2/R3-keamanan-data.md).

**Status:** disetujui pemilik ("oke", 12 Des 2026). Keputusan pemilik dicatat di bawah.

## Tujuan

Menutup celah keamanan yang terbukti bisa dieksploitasi:
- tanpa akses khusus: portal pembeli (S-01);
- dengan akses owner tenant: S-02..S-05;
- dengan akses staf biasa: S-06, S-08.

Perbaikan harus tetap menjaga alur demo yang dinyalakan secara sengaja, serta tes dan gerbang yang ada.

## Bukan tujuan

Langkah-langkah berikut masuk P1/P2 dan tidak dikerjakan di sini:
- matriks RBAC per org;
- otorisasi berkas, MIME, dan CSP;
- `token_version` atau pencabutan sesi;
- enkripsi field;
- audit log *append-only*;
- isolasi multi-org penuh lewat repository.

## Keputusan pemilik

1. **Mode demo mati secara bawaan.** Hanya instance yang menyetel `DEMO_MODE=true` yang mendapat jalan pintas demo: OTP master, `dev_code` di respons, dan akun demo. Instance yang sudah ada tidak berubah perilakunya selain jalan pintasnya hilang. Startup dengan `DEMO_MODE=true` mencetak peringatan yang jelas.
2. **Login tanpa WhatsApp resmi memakai kode sekali-pakai dari staf.**
   - Staf yang berhak membuat kode login dari halaman pelanggan.
   - Kode berlaku 10 menit, sekali pakai, dan disimpan dalam bentuk hash. Pembuatnya dicatat di audit log.
   - Staf mengirim kode lewat WA atau telepon sendiri. Pembeli memasukkannya di layar OTP yang sama.
   - Jalur yang sama nanti dipakai aplikasi penghuni.
   - Bila WA resmi dan template OTP aktif, OTP otomatis tetap berjalan.

## Keputusan desain (ruling, bisa dikoreksi pemilik)

| # | Keputusan | Alasan |
|---|---|---|
| D1 | OTP master hanya berlaku bila `PORTAL_MASTER_OTP` disetel eksplisit (≥ 6 digit) **dan** (`ENV` ≠ production **atau** `DEMO_MODE=true`). Tidak ada nilai bawaan di kode. `dev_code` hanya dikirim dengan syarat yang sama. | Menutup S-01 tanpa mematikan tes dan gerbang yang menyetel env eksplisit |
| D2 | OTP dibuat dengan `secrets`, disimpan sebagai HMAC (kunci `PORTAL_OTP_PEPPER`, atau turunan `JWT_SECRET`), kedaluwarsa 5 menit, sekali pakai. Maksimal 5 percobaan per kode; hitungan atomik, dan saat habis kode dikunci hingga kedaluwarsa. Pengiriman per kontak memakai jeda 60 detik dan batas per jam. Ada pembatas laju per IP. Semua batas bisa diatur lewat env. | ASVS V2.7/V2.8, OWASP API4 |
| D3 | Kontak yang tidak terdaftar mendapat respons yang sama dengan kontak terdaftar saat minta OTP. Verifikasi untuk kontak tak dikenal mendapat 400 generik. | Mencegah enumerasi nomor (API2/ASVS V2.2) |
| D4 | Lookup portal (`portal_users`, `customers`, `leads`, `deals`) selalu memakai `org_id` instance (`DEFAULT_ORG_ID`). Email dicocokkan tanpa membedakan huruf besar-kecil dengan regex yang di-escape. Resolusi multi-org (subdomain/kode org) ditunda. | S-01, E-13. Produksi berjalan satu org per instance. |
| D5 | Peran `super_admin` (dan peran platform lain) tidak bisa diberikan, dicabut, atau diubah lewat API tenant. Satu-satunya jalan adalah CLI di server (`set_superadmin.sh` memanggil CLI backend baru). Owner tidak melihat akun `super_admin` di daftar user. | S-02 |
| D6 | `create_user`, `update_user`, reset sandi, dan semua handler deal yang mencari by-id memfilter `org_id` pengguna. Id milik org lain mendapat 404. | S-02, S-05 (API1 BOLA) |
| D7 | Penahan sementara S-03: matriks izin dan peran kustom hanya bisa diubah owner bila database berisi **tepat satu** org (instance satu-org, seperti produksi). Bila ada lebih dari satu org, perubahan hanya oleh peran platform. Matriks per org menyusul di P1-F. | Menutup eskalasi lintas tenant tanpa mencabut fitur yang dipakai pelanggan satu-org |
| D8 | Backup, restore, dan impor "Semua Data" hanya menyentuh koleksi tenant. Yang dikecualikan: `users`, `orgs`, `app_flags`, `audit_logs`, `journal_entries`, `accounting_periods`, `counters`/`sequences`, `permission_settings`/`roles`, sesi, dan OTP. Field `password_hash` dan rahasia lain dibuang dari ekspor. Restore menolak dokumen yang `org_id`-nya bukan org pemanggil. | S-04, dan keterkaitannya dengan R1-05 (jurnal tidak boleh ditimpa) |
| D9 | Snapshot backup di dalam aplikasi disimpan 30 hari (bisa diatur), lalu dihapus otomatis. | S-04: backup tanpa batas waktu |
| D10 | Badan pesan OTP di log WA (`messages`) disamarkan sebelum disimpan. `/wa/messages` dan `/wa/stats` butuh izin `inbox:view_all`. OTP lama di `messages` disamarkan lewat migrasi. | S-06 |
| D11 | Tidak ada nilai rahasia bawaan di kode atau compose. `SEED_DEMO_USERS` bawaannya `false` (di kode, compose, dan `add_instance.sh`; opsi `--demo-users` untuk menyalakan). Sandi akun yang sudah ada tidak di-reset saat startup. Dengan `ENV=production`, aplikasi menolak start bila `JWT_SECRET`/`SUPERADMIN_PASSWORD` kosong, terlalu pendek, atau masih bernilai contoh. | S-08, ASVS V2.4/V14 |
| D12 | User hasil impor Excel tidak mendapat sandi bersama. Akunnya dibuat nonaktif dengan sandi acak, lalu admin mengaktifkannya lewat reset sandi. | S-08 (`DEFAULT_IMPORT_PASSWORD`) |
| D13 | `memory/.wa_verify_token` dikeluarkan dari repo, dan token webhook dibaca dari env. Pemilik merotasi token di Meta. | Rahasia ter-commit |

## Perbaikan data (migrasi idempoten, berjalan sekali)

- Hapus semua `portal_otps` lama, karena isinya polos dan memang berumur pendek.
- Lowercase `email` di `customers`, `leads`, dan `portal_users`. Bentrokan per org dilaporkan dulu, tidak ditimpa.
- Laporkan `portal_users` yang `org_id`-nya tidak cocok dengan org `customer_id`-nya.
- Samarkan OTP lama di `messages`.
- Laporkan user `super_admin` yang tidak dibuat lewat CLI atau seed, untuk ditinjau pemilik.

## Tes

- Probe R3 untuk S-01..S-06 dan S-08 (T01, T02, T05–T10, T12–T15, T23–T28) dijadikan pytest dengan ekspektasi terbalik.
- Tes dan gerbang lama yang bergantung pada nilai OTP master bawaan diubah supaya membaca env eksplisit.
- `verify_session_resilience` dibalik: OTP master ditolak di produksi.

## Tindakan pemilik di server (setelah deploy)

1. Rotasi `JWT_SECRET`, `SUPERADMIN_PASSWORD`, token verifikasi webhook WA, dan sandi akun demo bila akun itu masih ada.
2. Hapus `PORTAL_MASTER_OTP` dari `.env` instance pelanggan, atau pastikan `DEMO_MODE` tidak menyala di sana.
3. Untuk OTP otomatis: aktifkan WA resmi dan template OTP kategori *authentication*. Sebelum itu, gunakan kode sekali-pakai dari staf.
