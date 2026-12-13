# Runbook pemilik: perbaikan keamanan P0

**Untuk:** pemilik server yang menjalankan Estora per instance (`deploy/instances/<nama>.env`), atau
stack lama satu domain (`deploy/.env`; lihat "Stack lama satu domain" di bawah).
**Dasar:** `docs/superpowers/specs/2026-12-12-keamanan-p0-design.md`, bagian "Tindakan pemilik".

Jalankan langkah 1–9 berurutan, dari `/opt/sipro` sebagai root. Tidak ada langkah yang mencetak sandi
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

### Stack lama satu domain (`deploy/.env`)

Server yang belum menjalankan `deploy/migrate_estora.sh` tidak punya `deploy/instances/`.
`deploy/update.sh` lalu memakai `deploy/.env` dan `deploy/docker-compose.yml`. Di runbook ini, setiap
penyebutan berkas env instance berlaku juga untuk `deploy/.env`:

| Multi-instance | Stack lama |
|---|---|
| `f="$(inst_env hl5)"` | `f=deploy/.env` |
| `deploy/instances/hl5.env.bak-*`, `.env.jwt-baru-*` | `deploy/.env.bak-*` |
| `dc hl5 exec -T backend python manage_security.py ...` | `(cd deploy && docker compose exec -T backend python manage_security.py ...)` |
| `dc hl5 up -d --no-build backend` | `(cd deploy && docker compose up -d --no-build backend)` |

`deploy/set_superadmin.sh` dan `deploy/rotate_jwt_secret.sh` hanya berjalan di multi-instance. Di stack
lama, pakai perintah manual di langkah 4 dan 5.

## 1. Sebelum update: rapikan `.env` setiap instance

Cadangkan berkas env, lalu ganti nilai rahasia. Contoh untuk instance pelanggan `hl5` (stack lama:
ganti `inst=hl5; f="$(inst_env "$inst")"` dengan `f=deploy/.env`):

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
  startup dan untuk membuat super admin di database kosong. Sandi yang Anda pakai disetel di langkah 4.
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
bash -c 'source deploy/lib.sh; dc hl5 exec -T backend python manage_security.py rekey-secrets < /root/jwt-lama-hl5'
```

Hapus `/root/jwt-lama-hl5` (`shred -u`) hanya bila rekey mencetak `OK:` tanpa baris `PERINGATAN` atau
`GAGAL`. Kode keluar 0 saja belum cukup; lihat "Kapan salinan rahasia boleh dihapus" di langkah 5.

## 2. Update

```bash
bash deploy/update.sh
```

Skrip membangun image baru lalu menjalankan **preflight** konfigurasi setiap instance dengan image itu.
Bila satu instance masih lemah, update berhenti **sebelum** ada container yang diganti. Pesannya hanya
menyebut nama env, misalnya `SUPERADMIN_PASSWORD kosong, kurang dari 12 karakter, ...`. Perbaiki `.env`
instance itu (langkah 1), lalu ulangi.

Stack lama satu domain memakai perintah yang sama; skrip mendeteksi `deploy/.env` sendiri.

Startup pertama dengan kode baru menjalankan migrasi perbaikan data sekali. Isinya:
- Hapus OTP portal lama.
- Ubah email pelanggan, lead, dan akun portal menjadi huruf kecil.
- Samarkan OTP lama di log WA.
- Tulis laporan untuk langkah 3 dan 7.

## 3. Segera setelah update: akun demo dan sandi bawaan

Kerjakan langkah ini **langsung** setelah update, sebelum langkah lain.

**Sandi bawaan ditolak.** Di instance pelanggan (produksi tanpa `DEMO_MODE`), login dengan sandi
bawaan lama yang publik (sandi demo lama dan nilai contoh di daftar blokir) kini ditolak dengan **403**,
walaupun sandinya benar:

> Sandi akun ini adalah sandi bawaan yang sudah tidak diizinkan. Minta Owner atau admin platform menggantinya.

- Percobaan ini tetap dihitung oleh pembatas login seperti login yang gagal (bawaan 10 percobaan per
  15 menit per IP dan email), jadi mengulanginya hanya berujung 429.
- Instance demo (`DEMO_MODE=true`) tidak terdampak.
- **Perbaikan:** setel sandi baru akun itu lewat CLI. Tanpa `-T`, sandi diminta tanpa tampil:

  ```bash
  bash -c 'source deploy/lib.sh; dc hl5 exec backend python manage_security.py set-password --email <email>'
  ```

  Owner juga bisa mengganti sandi akun non-platform lewat menu Pengguna. Sandi akun super admin hanya
  lewat CLI atau langkah 4.

Baca laporan migrasi setiap instance:

```bash
bash -c 'source deploy/lib.sh; for i in $(inst_list); do echo "== $i"; dc "$i" exec -T backend python manage_security.py report; done'
```

Lalu, untuk setiap instance **pelanggan**:
1. **Akun demo** (`demo_accounts_active`). Nonaktifkan akun demo yang tidak dipakai lewat menu
   Pengguna. Akun yang memang dipakai diberi sandi baru dengan `set-password`.
2. **Org demo `org-nusa`** (`"demo_org_present": true`). Catat saja di sini; org ini dinonaktifkan di
   **akhir langkah 4**, setelah sandi Super Admin disetel, karena butuh login super admin.

Rotasi sandi akun demo yang masih ada di instance **demo**, memakai `DEMO_USER_PASSWORD` baru:

```bash
bash -c 'source deploy/lib.sh; inst=demo; pw="$(envget "$(inst_env "$inst")" DEMO_USER_PASSWORD)"
  for e in owner manager marketing sales sales2 finance pm site dmlead dm finlead; do
    printf "%s" "$pw" | dc "$inst" exec -T backend python manage_security.py set-password --email "$e@sipro.co.id" || true
  done
  printf "%s" "$pw" | dc "$inst" exec -T backend python manage_security.py set-password --email owner@nusaproperti.co.id || true'
```

## 4. Setel sandi Super Admin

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

Akun super admin yang masih bersandi bawaan lama juga kena 403 di langkah 3; langkah ini memperbaikinya.

**Stack lama** (`deploy/.env`): skrip ini tidak berjalan. Setel sandinya langsung lewat CLI; email super
admin ada di `SUPERADMIN_EMAIL` pada `deploy/.env`:

```bash
(cd deploy && docker compose exec backend python manage_security.py set-password --email <email super admin>)
```

### Lalu: nonaktifkan org demo `org-nusa`

Kerjakan setelah sandi Super Admin di atas disetel, untuk setiap instance **pelanggan** yang laporannya
(langkah 3) berisi `"demo_org_present": true`. Org demo dari seed lama masih aktif dan menyisakan akun
owner demo. Selama ada dua org aktif, Owner pelanggan juga tidak bisa mengubah matriks izin, peran, dan
bagian RAB (D7).

- Masuk sebagai super admin dengan sandi baru, lalu buka **Super Admin › Organisasi**
  (`/admin/organizations`): tombol **Nonaktifkan** pada org `org-nusa` (PT Nusa Properti Sejahtera).
- Pengguna org yang dinonaktifkan tidak bisa masuk atau memperpanjang sesi, dan org itu tidak lagi
  dihitung untuk aturan D7.
- Laporan mencatat keadaan saat startup pertama. Setelah menonaktifkan, pastikan layar Organisasi
  hanya menampilkan org pelanggan sebagai **Aktif**.

## 5. Rotasi `JWT_SECRET`

```bash
bash deploy/rotate_jwt_secret.sh --all   # atau: bash deploy/rotate_jwt_secret.sh hl5
```

Per instance, skrip ini menjalankan langkah berikut:
1. Menyalin `.env` (berisi `JWT_SECRET` lama) ke `<nama>.env.bak-<waktu>` dan menyimpan `JWT_SECRET`
   baru ke `<nama>.env.jwt-baru-<waktu>`. Keduanya hanya bisa dibaca root (`chmod 600`), jadi tidak ada
   kunci yang bisa hilang.
2. Menulis `JWT_SECRET` baru ke `.env` dan me-restart backend. Bila `docker compose up` gagal atau
   backend tidak sehat, rahasia lama dipulihkan. Bila `up` sendiri yang gagal, cadangan rahasia baru
   (`.env.jwt-baru-<waktu>`) dibiarkan dan disebut di layar.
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

**Baca keluaran rekey, bukan hanya kode keluarnya:**
- **`PERINGATAN: N dokumen berubah selama rekey dan dilewati`** (`changed_meanwhile` > 0). Kode keluar
  tetap 0 dan skrip berkata selesai. Ada kredensial yang disimpan lewat aplikasi selama rekey berjalan,
  jadi dokumen itu dilewati dan sebagian kredensialnya mungkin masih berkunci lama. Jalankan ulang
  `rekey-secrets` dengan rahasia **lama** yang sama (perintah di atas) sampai tidak ada peringatan.
- **`GAGAL: N field tidak bisa didekripsi dengan kunci lama`** diikuti daftar `failed_fields` (kode
  keluar 3; tidak ada yang ditulis).
  - Setiap baris berbentuk `<id channel>:<field>`. Artinya kredensial di `channel_accounts` itu tidak
    bisa dibuka dengan rahasia lama yang diberikan **maupun** dengan `JWT_SECRET` sekarang.
  - Penyebab umum: field itu dienkripsi dengan `JWT_SECRET` yang lebih lama lagi (dari rotasi
    sebelumnya), atau nilainya rusak. Rekey tidak bisa memperbaikinya sendiri.
  - Perbaikan: isi ulang kredensial itu di Pusat Konfigurasi (Integrasi WhatsApp atau Estora AI), atau
    kosongkan. Lalu ulangi rekey dengan rahasia lama yang sama, atau jalankan ulang skrip rotasi.

**Kapan salinan rahasia boleh dihapus.** Salinan berikut memuat kredensial:
- `deploy/instances/<nama>.env.bak-*` (dari langkah 1, 4, dan 5);
- `deploy/instances/<nama>.env.jwt-baru-*`;
- `/root/jwt-lama-<nama>` bila masih ada dari langkah 1;
- di stack lama: `deploy/.env.bak-*`.

Hapus dengan `shred -u`, dan hanya bila semua syarat ini terpenuhi:
- rekey terakhir mencetak `OK:` **tanpa** baris `PERINGATAN` (`changed_meanwhile`) maupun `GAGAL`
  (`failed_fields`);
- login staf, login portal, dan WhatsApp terverifikasi.

Selama salah satu syarat belum terpenuhi, **jangan** hapus `.bak`: itulah satu-satunya salinan rahasia
lama untuk mengulang rekey.

**Stack lama** (`deploy/.env`): `rotate_jwt_secret.sh` tidak berjalan. Rotasi manual:

```bash
bash -c 'source deploy/lib.sh; f=deploy/.env; t=$(date +%Y%m%d%H%M%S)
  cp -p "$f" "$f.bak-$t"; chmod 600 "$f.bak-$t"; echo "salinan: $f.bak-$t"
  envset "$f" JWT_SECRET "$(openssl rand -hex 48)"'
(cd deploy && docker compose up -d --no-build backend && docker compose ps)   # tunggu backend "healthy"
bash -c 'source deploy/lib.sh; envget deploy/.env.bak-<waktu> JWT_SECRET \
  | (cd deploy && docker compose exec -T backend python manage_security.py rekey-secrets)'
```

- Kode keluar **3**: pulihkan `cp -p deploy/.env.bak-<waktu> deploy/.env`, lalu jalankan
  `up -d --no-build backend` lagi.
- Kode keluar lain selain 0: pertahankan `JWT_SECRET` baru dan ulangi perintah rekey.
- Aturan menghapus salinan sama seperti di atas.

## 6. Token verifikasi dan App Secret webhook Meta

Token baru harus diisi ulang di Meta: Dashboard Meta → WhatsApp → Configuration → Webhook → *Verify
token* → *Verify and save*.

Token yang berlaku tampil di Pusat Konfigurasi → Integrasi WhatsApp (tombol mata). Token yang tersimpan
di panel itu **mengalahkan** `WHATSAPP_VERIFY_TOKEN` di `.env`. Bila panel menyimpan token lama, ganti
juga di panel. Token lama di `memory/.wa_verify_token` sudah dikeluarkan dari repo dan harus dianggap bocor.

**Instance dengan WA resmi wajib punya `WHATSAPP_APP_SECRET`.** Tanpa App Secret, tanda tangan
`X-Hub-Signature-256` pada webhook **tidak diperiksa sama sekali** (gagal terbuka). Siapa pun yang tahu
URL webhook bisa menyuntik pesan atau lead palsu. Ambil nilainya di Meta: App Dashboard → Settings →
Basic → App Secret.

Isi lewat salah satu cara:
- Pusat Konfigurasi → Integrasi WhatsApp, kolom `WHATSAPP_APP_SECRET`. Nilai di panel mengalahkan
  `.env`.
- Berkas env, tanpa nilai tampil di layar atau di riwayat shell. Stack lama: `f=deploy/.env` dan
  restart dengan `(cd deploy && docker compose up -d --no-build backend)`.

  ```bash
  bash -c 'source deploy/lib.sh; inst=hl5; f="$(inst_env "$inst")"
    read -rs -p "App Secret: " v; echo; envset "$f" WHATSAPP_APP_SECRET "$v"; unset v
    dc "$inst" up -d --no-build backend'
  ```

Setelah itu, webhook yang tanda tangannya salah ditolak 403.

## 7. Tinjau sisa laporan migrasi

Pakai laporan dari langkah 3 (perintah `report` yang sama; stack lama:
`(cd deploy && docker compose exec -T backend python manage_security.py report)`).

Laporan `keamanan_p0_2026_12` di `migration_runs` memuat:

| Kunci | Tindakan |
|---|---|
| `superadmins_to_review` | Akun super admin yang tidak dibuat lewat seed atau CLI. Bila tidak dikenal: `revoke --email E --role <peran>`. Bila sah: `grant --email E` untuk mencatatnya. |
| `superadmin_grants_in_audit` | Id audit log pemberian peran super admin lewat API lama, sebagai bahan penelusuran. |
| `demo_accounts_active` | Akun demo yang masih aktif di instance pelanggan. Bereskan di langkah 3. |
| `orgs_total`, `orgs_active` | Jumlah org seluruhnya dan yang tidak dinonaktifkan (suspend) saat laporan dibuat. Instance pelanggan seharusnya `orgs_active` = 1. |
| `demo_org_present` | `true` bila org demo `org-nusa` masih aktif. Nonaktifkan lewat Super Admin › Organisasi (akhir langkah 4). |
| `email_collisions` | Email yang sama, beda huruf besar-kecil, dalam satu org. Tidak diubah otomatis. Pilih satu data yang memakai email itu, lalu ubah yang lain. |
| `portal_org_mismatch` | Akun portal yang org-nya beda dengan org pelanggannya. Periksa manual. |
| `docs_without_org_id` | Jumlah pelanggan, lead, dan akun portal tanpa `org_id`. Portal tidak bisa menemukannya lagi, jadi isi `org_id` bila datanya masih dipakai. |

## 8. OTP otomatis lewat WhatsApp

OTP portal terkirim otomatis hanya bila ketiga syarat ini terpenuhi (tiga syarat, per org):
- WA resmi berstatus **live**.
- Kanal WA resmi aktif: sakelar **Channel aktif** di panel Kredensial Meta WhatsApp Cloud API menyala.
- Template `portal_otp` kategori **authentication** berstatus **approved**. Kode template bisa diganti
  lewat `PORTAL_OTP_TEMPLATE_CODE`.

Sebelum ketiganya terpenuhi, staf yang berhak (`portal_access:create`; bawaan sales manager dan
marketing admin, owner selalu boleh) memakai tombol **"Kode masuk portal"** di halaman pelanggan. Kode
8 digit, berlaku 10 menit, sekali pakai. Staf mengirimnya lewat WA atau telepon, lalu pembeli memasukkannya di layar OTP.

Selama salah satu dari tiga syarat itu belum terpenuhi (dan `DEMO_MODE` mati), permintaan OTP tetap
dijawab dengan pesan umum yang sama, tetapi tidak ada kode yang dibuat atau dikirim. Jadi tidak ada kode
yang bisa ditebak diam-diam. Pembeli masuk dengan kode dari staf di atas.

## 9. Catatan operasional

- **Satu worker.** Pembatas laju OTP dan login disimpan di memori proses. Ini mengandaikan satu worker
  uvicorn per instance (`--workers 1` di `deploy/Dockerfile.backend`). Jangan menambah worker atau
  replika backend sebelum pembatas dipindah ke penyimpanan bersama.
- **IP klien dan proxy.** Batas OTP dan login dihitung per IP klien. Uvicorn berjalan dengan
  `--proxy-headers --forwarded-allow-ips "*"` (`deploy/Dockerfile.backend`), jadi ia memercayai semua
  pengirim dan memakai entri **paling kiri** `X-Forwarded-For` sebagai IP klien. Uvicorn 0.25 hanya
  menerima IP harfiah (bukan rentang) di `--forwarded-allow-ips`, dan IP container Caddy berubah
  setiap container dibuat ulang. Jadi opsi itu bukan pengaman yang bisa diandalkan di sini.
  Pengamannya dua hal berikut, dan keduanya harus tetap berlaku (multi-instance maupun stack lama):
  - **Caddy menimpa `X-Forwarded-For`.** Caddy bawaan mengganti header kiriman klien dengan IP koneksi
    yang sebenarnya, karena Caddyfile tidak memakai `trusted_proxies`. Jangan menambahkan
    `trusted_proxies` atau `header_up X-Forwarded-For` kecuali untuk CDN seperti di bawah.
  - **Port backend tidak dipublikasikan.** Port 8001 hanya `expose` di compose, tanpa `ports:` ke host.
    Jangan membukanya: bila terbuka, siapa pun bisa mengirim `X-Forwarded-For` palsu langsung ke
    uvicorn dan menghindari batas per IP.
  - **CDN di depan Caddy.** Caddy lalu mengganti header dengan IP CDN, sehingga semua klien tampak
    ber-IP sama. Batas per IP terpicu bersama dan banyak pengguna terkena 429 sekaligus. Sebelum
    memasang CDN, atur CDN agar **menimpa** (bukan menambah) `X-Forwarded-For` dengan IP klien yang
    sebenarnya. Baru setelah itu atur `trusted_proxies` Caddy ke rentang IP CDN. Bila CDN hanya
    menambahkan ke header, jangan atur `trusted_proxies`: klien bisa memalsukan IP-nya.
- **Tanpa rahasia bawaan.** Compose dan skrip deploy tidak membawa sandi, OTP, atau token bawaan.
  `add_instance.sh` membangkitkannya acak dan tidak mencetaknya. Kredensial ada di `.env` instance
  (`chmod 600`), atau di `deploy/.env` pada stack lama.
- **Instance baru** memakai mode demo mati. Gunakan `--demo-users` hanya untuk instance demo.
- **Rahasia lama di riwayat git (repo publik).** Berkas `memory/tmp/` ada di riwayat `main` sampai commit
  `ace4f77`, dan masih ada di cabang `claude/wizardly-heisenberg-7onk5l` dan `recovery/vps-2026-10-01`.
  Isinya JWT kedaluwarsa dan satu sandi demo lama.
  - Keputusan pemilik 13 Des 2026: riwayat **tidak** ditulis ulang. Yang dilakukan adalah rotasi.
  - Sandi demo lama itu sudah masuk daftar blokir produksi, jadi instance pelanggan menolaknya (langkah 3).
  - Instance demo (`DEMO_MODE=true`) **tidak** memakai daftar blokir. Di setiap instance demo, kerjakan
    langkah 1 (`DEMO_USER_PASSWORD` acak) dan rotasi sandi akun demo di langkah 3.
  - Semua instance: rotasi `JWT_SECRET` (langkah 5), supaya token lama tidak berlaku walau belum kedaluwarsa.
