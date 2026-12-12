# Runbook pemilik: perbaikan keamanan P0

**Untuk:** pemilik server yang menjalankan Estora per instance (`deploy/instances/<nama>.env`).
**Dasar:** `docs/superpowers/specs/2026-12-12-keamanan-p0-design.md`, bagian "Tindakan pemilik".

Jalankan langkah 1–8 berurutan, dari `/opt/sipro` sebagai root. Tidak ada langkah yang mencetak sandi
atau rahasia. Semua nilai baru dibangkitkan acak di server.

Perintah CLI backend dijalankan di container instance, lewat fungsi `dc` dari `deploy/lib.sh`:

```bash
bash -c 'source deploy/lib.sh; dc <instance> exec -T backend python manage_security.py list'
```

Subperintah CLI `manage_security.py`:

| Subperintah | Fungsi |
|---|---|
| `set-password --email E` | Sandi baru dari stdin, minimal 12 karakter. Berlaku untuk akun mana pun. |
| `grant --email E` | Jadikan super admin. |
| `revoke --email E --role R` | Cabut super admin, ganti ke peran `R`. Ditolak bila tidak tersisa super admin aktif. |
| `list` | Daftar akun super admin. |
| `rekey-secrets` | Enkripsi ulang kredensial channel. `JWT_SECRET` lama dibaca dari stdin. |
| `report` | Laporan migrasi keamanan terakhir. |

Peran super admin hanya bisa diberikan atau dicabut lewat CLI ini, tidak lewat aplikasi. Setiap
perubahan tercatat di audit log dengan aktor `cli`. Untuk mengetik sandi tanpa tampil, jalankan
`dc <instance> exec backend ...` **tanpa** `-T`; CLI lalu meminta sandi secara tersembunyi.

## 1. Sebelum update: rapikan `.env` setiap instance

Cadangkan berkas env, lalu ganti nilai rahasia. Contoh untuk instance pelanggan `hl5`:

```bash
bash -c 'source deploy/lib.sh; inst=hl5; f="$(inst_env "$inst")"
  cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
  envset "$f" SUPERADMIN_PASSWORD "$(openssl rand -base64 24 | tr -d "/+=" | cut -c1-20)"
  envset "$f" PORTAL_OTP_PEPPER "$(openssl rand -hex 32)"
  envset "$f" WHATSAPP_VERIFY_TOKEN "$(openssl rand -hex 16)"
  envset "$f" PORTAL_MASTER_OTP ""
  envset "$f" DEMO_MODE false
  envset "$f" SEED_DEMO_USERS false
  chmod 600 "$f"'
```

- **`SUPERADMIN_PASSWORD`** baru minimal 12 karakter. Nilai acak ini hanya untuk lolos pemeriksaan
  startup dan untuk membuat super admin di database kosong. Sandi yang Anda pakai disetel di langkah 3.
- **`PORTAL_OTP_PEPPER`** dan **`WHATSAPP_VERIFY_TOKEN`** baru, acak.
- **`PORTAL_MASTER_OTP`** dikosongkan di instance pelanggan.
- **`SEED_DEMO_USERS=false`** dan **`DEMO_MODE=false`** untuk pelanggan.

Instance **demo** (mis. `demo`, `trial`) sengaja tetap memakai jalan pintas demo dengan nilai acak:

```bash
bash -c 'source deploy/lib.sh; inst=demo; f="$(inst_env "$inst")"
  cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
  envset "$f" SUPERADMIN_PASSWORD "$(openssl rand -base64 24 | tr -d "/+=" | cut -c1-20)"
  envset "$f" PORTAL_OTP_PEPPER "$(openssl rand -hex 32)"
  envset "$f" WHATSAPP_VERIFY_TOKEN "$(openssl rand -hex 16)"
  envset "$f" DEMO_MODE true
  envset "$f" SEED_DEMO_USERS true
  envset "$f" DEMO_USER_PASSWORD "$(openssl rand -base64 24 | tr -d "/+=" | cut -c1-20)"
  envset "$f" PORTAL_MASTER_OTP "$(shuf -i 100000-999999 -n 1)"
  chmod 600 "$f"'
```

Sandi demo lama masuk daftar blokir produksi. Instance dengan `DEMO_MODE=true` mencetak peringatan saat
start; itu disengaja.

**Bila `JWT_SECRET` ditolak preflight** (kosong, kurang dari 32 karakter, atau nilai contoh), ganti
sekarang dan simpan nilai lamanya di berkas root saja. Kredensial channel dienkripsi ulang setelah update:

```bash
bash -c 'source deploy/lib.sh; inst=hl5; f="$(inst_env "$inst")"
  install -m 600 /dev/null "/root/jwt-lama-$inst"; envget "$f" JWT_SECRET > "/root/jwt-lama-$inst"
  envset "$f" JWT_SECRET "$(openssl rand -hex 48)"'
# sesudah langkah 2:
bash -c 'source deploy/lib.sh; dc hl5 exec -T backend python manage_security.py rekey-secrets < /root/jwt-lama-hl5' \
  && shred -u /root/jwt-lama-hl5
```

## 2. Update

```bash
bash deploy/update.sh
```

Skrip membangun image baru lalu menjalankan **preflight** konfigurasi setiap instance dengan image itu.
Bila satu instance masih lemah, update berhenti **sebelum** ada container yang diganti. Pesannya hanya
menyebut nama env, misalnya `SUPERADMIN_PASSWORD kosong, kurang dari 12 karakter, ...`. Perbaiki `.env`
instance itu (langkah 1), lalu ulangi.

Startup pertama dengan kode baru menjalankan migrasi perbaikan data sekali. Isinya:
- Hapus OTP portal lama.
- Ubah email pelanggan, lead, dan akun portal menjadi huruf kecil.
- Samarkan OTP lama di log WA.
- Tulis laporan untuk langkah 6.

## 3. Setel sandi Super Admin

```bash
bash deploy/set_superadmin.sh            # semua instance; sandi diminta tanpa tampil, minimal 12 karakter
bash deploy/set_superadmin.sh hl5        # satu instance
```

Startup tidak lagi me-reset sandi akun yang sudah ada. Skrip ini:
1. Memeriksa sandi **sebelum** `.env` disentuh: aturan karakter yang sama dengan `add_instance.sh`
   (tanpa `$`, spasi, `#`, `\`, tanda kutip, karakter kontrol), lalu pemeriksaan startup yang
   sesungguhnya (`runtime_config.is_weak_secret`, daftar blokir) lewat container sekali jalan. Sandi
   dikirim lewat stdin, tidak pernah lewat argumen perintah.
2. Menyalin `.env` ke `<nama>.env.bak-<waktu>`, menyimpan sandi di `.env`, lalu me-restart backend.
   Bila backend gagal start atau tidak sehat, `.env` dipulihkan dari salinan itu.
3. Memanggil `manage_security.py set-password`. Bila email belum super admin, skrip memberi
   peringatan; jalankan `grant` hanya bila memang dimaksud.

## 4. Rotasi `JWT_SECRET`

```bash
bash deploy/rotate_jwt_secret.sh --all   # atau: bash deploy/rotate_jwt_secret.sh hl5
```

Per instance, skrip ini menjalankan langkah berikut:
1. Menyalin `.env` (berisi `JWT_SECRET` lama) ke `<nama>.env.bak-<waktu>` dan menyimpan `JWT_SECRET`
   baru ke `<nama>.env.jwt-baru-<waktu>`. Keduanya hanya bisa dibaca root (`chmod 600`), jadi tidak ada
   kunci yang bisa hilang.
2. Menulis `JWT_SECRET` baru ke `.env` dan me-restart backend. Bila backend tidak sehat, rahasia lama
   dipulihkan.
3. Mengenkripsi ulang kredensial WA/AI di `channel_accounts` (`manage_security.py rekey-secrets`,
   rahasia lama lewat stdin). Kuncinya diturunkan dari `JWT_SECRET`.
4. Menindaklanjuti kode keluar `rekey-secrets`:
   - **0**: selesai. Bila audit gagal ditulis, hanya muncul catatan di log; rotasi tetap berhasil.
   - **3**: rekey berhenti **sebelum ada yang ditulis** (rahasia lama tidak cocok atau ada field yang
     tidak bisa dibuka). Skrip memulihkan `JWT_SECRET` lama; kredensial tidak berubah.
   - **kode lain**: penulisan mungkin sudah dimulai. Skrip **mempertahankan** `JWT_SECRET` baru dan
     berhenti sebelum instance berikutnya. Jangan pulihkan rahasia lama. Ulangi rekey dengan rahasia
     lama dari salinan `.bak-<waktu>` (aman diulang; skrip mencetak perintah persisnya):

     ```bash
     bash -c 'source deploy/lib.sh; envget deploy/instances/hl5.env.bak-<waktu> JWT_SECRET \
       | dc hl5 exec -T backend python manage_security.py rekey-secrets'
     ```

**Semua sesi staf dan pembeli berakhir; pengguna masuk ulang.**

Setelah login staf, login portal, dan WhatsApp terverifikasi, **hapus salinan yang memuat kredensial**:
`deploy/instances/<nama>.env.bak-*` (dari langkah 1, 3, dan 4),
`deploy/instances/<nama>.env.jwt-baru-*`, dan `/root/jwt-lama-<nama>` bila masih ada dari langkah 1.
Hapus dengan `shred -u`, dan hanya setelah `rekey-secrets` keluar 0.

## 5. Token verifikasi webhook Meta

Token baru harus diisi ulang di Meta: Dashboard Meta → WhatsApp → Configuration → Webhook → *Verify
token* → *Verify and save*.

Token yang berlaku tampil di Pusat Konfigurasi → Integrasi WhatsApp (tombol mata). Token yang tersimpan
di panel itu **mengalahkan** `WHATSAPP_VERIFY_TOKEN` di `.env`. Bila panel menyimpan token lama, ganti
juga di panel. Token lama di `memory/.wa_verify_token` sudah dikeluarkan dari repo dan harus dianggap bocor.

## 6. Baca laporan migrasi dan bereskan akun

```bash
bash -c 'source deploy/lib.sh; for i in $(inst_list); do echo "== $i"; dc "$i" exec -T backend python manage_security.py report; done'
```

Laporan `keamanan_p0_2026_12` di `migration_runs` memuat:

| Kunci | Tindakan |
|---|---|
| `superadmins_to_review` | Akun super admin yang tidak dibuat lewat seed atau CLI. Bila tidak dikenal: `revoke --email E --role <peran>`. Bila sah: `grant --email E` untuk mencatatnya. |
| `superadmin_grants_in_audit` | Id audit log pemberian peran super admin lewat API lama, sebagai bahan penelusuran. |
| `demo_accounts_active` | Akun demo yang masih aktif di instance pelanggan. Nonaktifkan lewat menu Pengguna, atau ganti sandinya dengan `set-password`. |
| `email_collisions` | Email yang sama, beda huruf besar-kecil, dalam satu org. Tidak diubah otomatis. Pilih satu data yang memakai email itu, lalu ubah yang lain. |
| `portal_org_mismatch` | Akun portal yang org-nya beda dengan org pelanggannya. Periksa manual. |
| `docs_without_org_id` | Jumlah pelanggan, lead, dan akun portal tanpa `org_id`. Portal tidak bisa menemukannya lagi, jadi isi `org_id` bila datanya masih dipakai. |

Rotasi sandi akun demo yang masih ada di instance demo, memakai `DEMO_USER_PASSWORD` baru:

```bash
bash -c 'source deploy/lib.sh; inst=demo; pw="$(envget "$(inst_env "$inst")" DEMO_USER_PASSWORD)"
  for e in owner manager marketing sales sales2 finance pm site dmlead dm finlead; do
    printf "%s" "$pw" | dc "$inst" exec -T backend python manage_security.py set-password --email "$e@sipro.co.id" || true
  done
  printf "%s" "$pw" | dc "$inst" exec -T backend python manage_security.py set-password --email owner@nusaproperti.co.id || true'
```

## 7. OTP otomatis lewat WhatsApp

OTP portal terkirim otomatis hanya bila dua syarat terpenuhi:
- WA resmi berstatus **live**.
- Template `portal_otp` kategori **authentication** berstatus **approved**. Kode template bisa diganti
  lewat `PORTAL_OTP_TEMPLATE_CODE`.

Sebelum itu, staf yang berhak (`portal_access:create`; bawaan sales manager dan marketing admin, owner
selalu boleh) memakai tombol **"Kode masuk portal"** di halaman pelanggan. Kode 8 digit, berlaku 10
menit, sekali pakai. Staf mengirimnya lewat WA atau telepon, lalu pembeli memasukkannya di layar OTP.

## 8. Catatan operasional

- **Satu worker.** Pembatas laju OTP dan login disimpan di memori proses. Ini mengandaikan satu worker
  uvicorn per instance (`--workers 1` di `deploy/Dockerfile.backend`). Jangan menambah worker atau
  replika backend sebelum pembatas dipindah ke penyimpanan bersama.
- **IP klien dan proxy.** Batas OTP dan login dihitung per IP klien. Uvicorn berjalan dengan
  `--proxy-headers --forwarded-allow-ips "*"` (`deploy/Dockerfile.backend`), jadi ia memercayai semua
  pengirim dan memakai entri **paling kiri** `X-Forwarded-For` sebagai IP klien.
  - **Susunan bawaan aman.** Caddy bawaan **mengganti** `X-Forwarded-For` kiriman klien dengan IP
    koneksi yang sebenarnya, dan port backend hanya `expose`, tidak dipublikasikan ke luar.
  - **CDN atau proxy di depan Caddy.** Bila proxy itu **menambahkan** ke `X-Forwarded-For` (bukan
    mengganti), entri paling kiri adalah kiriman klien. Pilih salah satu:
    - batasi `--forwarded-allow-ips` ke alamat proxy itu, atau
    - atur CDN agar **menimpa** `X-Forwarded-For` dengan IP klien yang sebenarnya.

    Tanpa itu, klien bisa memalsukan IP-nya dan menghindari batas per IP.
  - **Caddy bawaan di belakang CDN.** Caddy mengganti header tadi dengan IP CDN, jadi semua klien
    tampak ber-IP sama. Akibatnya batas per IP terpicu bersama dan banyak pengguna terkena 429
    sekaligus. Atur *trusted proxies* Caddy ke rentang IP CDN sebelum memasang CDN.
- **Tanpa rahasia bawaan.** Compose dan skrip deploy tidak membawa sandi, OTP, atau token bawaan.
  `add_instance.sh` membangkitkannya acak dan tidak mencetaknya. Kredensial ada di `.env` instance
  (`chmod 600`).
- **Instance baru** memakai mode demo mati. Gunakan `--demo-users` hanya untuk instance demo.
