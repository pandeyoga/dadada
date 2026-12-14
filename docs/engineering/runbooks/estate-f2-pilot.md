# Runbook: pilot estate F2 (identitas dan rumah tangga)

Spec §13 (baris F2), §12.3, §14. ADR 0010, 0013, 0015. Rencana F2
(`docs/superpowers/plans/2026-12-13-penghuni-f2-identitas.md`): R4, R10, R12, R16, R20.

Tujuan pilot: warga diundang ke rumah tangga, masuk dengan nomor HP, lalu melihat rumah tangga dan
anggotanya. Pengelola menyiapkan kawasan dan mengirim undangan. Legacy, termasuk BAST, tetap jalan apa pun
keadaan estate.

**Rahasia.** Runbook ini hanya menyebut nama env. Nilainya tidak pernah ditulis ke repo, tiket, chat, atau log,
dan tidak dicetak ke layar. Nilai hanya ada di `deploy/instances/<inst>.env` (`chmod 600`).

## Prasyarat

- Instance sudah T0 (replica set), lihat `t0-replica-set.md`. `/api/estate/ready` menjawab 200.
- Backend instance sudah versi F2 (`bash deploy/update.sh`).
- Ada akun owner org dan akun staf yang akan menjadi pengelola kawasan.
- Jalankan sebagai root dari akar repo di server, di subshell (fungsi `die` di `lib.sh` memanggil `exit`):

```bash
bash
source deploy/lib.sh        # memuat dc, envget, envset, wait_healthy
```

Ganti `<inst>` dengan nama instance dan `<domain>` dengan domainnya.

## 1. Setel dua rahasia

| Env | Isi | Bila kosong atau tidak sah |
|---|---|---|
| `APP_TOKEN_SECRET` | Kunci HS256 token akses warga, minimal 32 karakter | Rute login dan sesi warga menjawab 503 `config_missing` |
| `ESTATE_FIELD_KEY` | Kunci Fernet enkripsi field (`platform_data.crypto`): nomor rekening dan NPWP operator | Rute yang mengenkripsi (operator dengan NPWP, rekening operator) menjawab 503 `config_missing` |

Keduanya tanpa nilai bawaan (R4, aturan #8). Legacy tetap jalan tanpa keduanya, dan `/api/estate/ready`
hanya memberi peringatan `config_missing` (angka), bukan masalah yang memblokir.

**Instance baru** dari `deploy/add_instance.sh` sudah mendapat keduanya (dibangkitkan `openssl rand`, tidak
dicetak). Cek panjangnya saja:

```bash
f="$(inst_env <inst>)"
for k in APP_TOKEN_SECRET ESTATE_FIELD_KEY; do
  printf '%s: %s karakter\n' "$k" "$(envget "$f" "$k" | tr -d '\r\n' | wc -c)"
done
```

`APP_TOKEN_SECRET` harus ≥ 32 karakter. `ESTATE_FIELD_KEY` harus 44 karakter.

**Instance lama** (env belum ada). Cara membangkitkan nilainya:

- `APP_TOKEN_SECRET`: `python -c "import secrets;print(secrets.token_urlsafe(48))"`
- `ESTATE_FIELD_KEY`: `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`

Jalankan keduanya di container backend (punya Python dan `cryptography`) dan tulis hasilnya langsung ke
berkas env, tanpa tampil di layar. Nilai yang sudah ada tidak ditimpa. Bila `dc exec` gagal atau hasilnya
kosong atau terlalu pendek, berkas env **tidak ditulis** dan backend tidak di-restart:

```bash
inst=<inst>; f="$(inst_env "$inst")"
cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
if [ -z "$(envget "$f" APP_TOKEN_SECRET)" ]; then
  if v="$(dc "$inst" exec -T backend python -c "import secrets;print(secrets.token_urlsafe(48))")" \
     && [ "${#v}" -ge 32 ]; then
    envset "$f" APP_TOKEN_SECRET "$v"
  else
    echo "APP_TOKEN_SECRET tidak ditulis: pembangkitan gagal atau hasilnya kosong" >&2
  fi
fi
if [ -z "$(envget "$f" ESTATE_FIELD_KEY)" ]; then
  if v="$(dc "$inst" exec -T backend python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())")" \
     && [ "${#v}" -eq 44 ]; then
    envset "$f" ESTATE_FIELD_KEY "$v"
  else
    echo "ESTATE_FIELD_KEY tidak ditulis: pembangkitan gagal atau hasilnya kosong" >&2
  fi
fi
unset v
chmod 600 "$f"
if [ -n "$(envget "$f" APP_TOKEN_SECRET)" ] && [ -n "$(envget "$f" ESTATE_FIELD_KEY)" ]; then
  dc "$inst" up -d --no-build backend
  wait_healthy "$inst" 8
else
  echo "Rahasia belum lengkap: backend tidak di-restart. Periksa container backend lalu ulangi." >&2
fi
```

- `deploy/compose.instance.yml` meneruskan keduanya ke backend (`${APP_TOKEN_SECRET:-}`,
  `${ESTATE_FIELD_KEY:-}`). Checkout yang belum diperbarui tidak meneruskannya; jalankan `deploy/update.sh`
  lebih dulu.
- Periksa: `curl -sS https://<domain>/api/estate/ready`. `warnings` tidak boleh memuat `config_missing`.
- Cadangan `.bak-*` memuat rahasia lain instance. Simpan dengan `chmod 600`, hapus dengan `shred -u` setelah
  verifikasi.

## 2. Nyalakan estate

Owner org memanggil rute *enable* (R3). Langkah ini sama dengan `t0-replica-set.md` langkah 9. Periksa dulu
apakah estate sudah menyala (`app-config` publik, tanpa token); *enable* hanya dipanggil bila belum:

```bash
cfg="$(curl -fsS https://<domain>/api/resident/v1/app-config)" || cfg=""
case "$cfg" in
  *'"estate_enabled":true'*) echo "Estate sudah menyala: jangan panggil enable lagi." ;;
  *'"estate_enabled":false'*)
    read -rs OWNER_TOKEN    # access_token owner dari POST /api/auth/login; tidak tampil di layar
    curl -fsS -X POST https://<domain>/api/manager/v1/instance/estate-enable \
      -H "Authorization: Bearer $OWNER_TOKEN" -H "Idempotency-Key: f2-enable-<inst>-<yyyymmdd>"
    unset OWNER_TOKEN ;;
  *) echo "app-config tidak terbaca: periksa backend dulu, enable tidak dipanggil." >&2 ;;
esac
```

- Jawaban: `{"estate_enabled": true, "enabled_at": ...}`. Rekonsiliasi BAST (`estate_handover_reconcile`)
  dibangunkan segera, lalu berjalan tiap 15 menit.
- Sejak saat ini hook BAST legacy mencatat event `handover.*`. BAST di proyek yang belum punya kawasan atau
  cakupan menjadi tautan tertunda `no_scope` (langkah 4).
- Rute setup di langkah 3 adalah rute tulis, jadi butuh estate menyala lebih dulu (`estate_disabled` bila
  belum).
- *Enable* ulang saat estate sudah menyala tidak mengubah apa pun (`enabled_at` pertama tetap), tetapi tetap
  periksa dulu seperti di atas. Jangan *disable* lalu *enable* tanpa alasan: *enable* sesudah *disable*
  mencatat `enabled_at` baru, jadi BAST yang belum diproses dan terbit sebelum waktu itu (termasuk selama
  estate mati) menjadi `bast_backfill` (tanpa undangan otomatis, R12). Undang pemiliknya lewat batch
  (langkah 5).

## 3. Setup kawasan

Owner org, lewat layar `https://<domain>/app/pengelola/setup` (sesi staf aplikasi utama) atau API
`/api/manager/v1`. Setiap tulis wajib `Idempotency-Key`. Urutan yang dianjurkan:

1. **Kawasan.** `POST /estates`: `project_id` proyek legacy (diketik, lihat `f2-follow-ups.md`), `code`,
   `name`, `kind`, `timezone` (bawaan `Asia/Jakarta`). Status `setup`.
2. **Operator.** `POST /operators` (badan pengelola atau paguyuban, profil pajak), lalu rekening
   `POST /operators/{oid}/bank-accounts`. Nomor rekening dan NPWP disimpan terenkripsi (`ESTATE_FIELD_KEY`);
   respons hanya menampilkan `•••• 1234`.
3. **Buku.** `POST /estates/{eid}/books`.
4. **Ketentuan operator.** `POST /estates/{eid}/terms` (operator, buku, `valid_from`, dasar dokumen).
5. **Periode go-live dan kontak eskalasi.** `PATCH /estates/{eid}`: `go_live_period` (`YYYY-MM`) dan
   `escalation_contacts` (minimal satu). Kontak berjenis `estate_emergency` tampil sebagai nomor darurat di
   `app-config` (selain 112), bila org hanya punya satu kawasan `active` (R19).
6. **Staf.** `PUT /estates/{eid}/staff`: beri peran `pengelola_admin` ke staf pengelola. Hanya owner org
   (R10); layar setup belum punya langkah ini, pakai API.
7. **Cakupan.** `POST /estates/{eid}/scopes` (`cluster_id: null` = seluruh proyek). Buat cakupan saat
   kawasan siap menerima warga:
   - BAST yang terbit **sesudah** cakupan dibuat (dan sesudah estate menyala) menjadi `bast_live`: pemilik
     langsung diundang (in-app; WA menyusul di F5).
   - BAST yang lebih lama menjadi `bast_backfill`: rumah tangga `pending_activation` tanpa undangan otomatis
     (DD-28). Rekonsiliasi mengambilnya dalam ≤ 15 menit.
   - Tautan tertunda `open` di proyek itu diproses ulang otomatis (`scope.created`, R20).
8. **Aktivasi.** `GET /estates/{eid}/setup-status` harus `can_activate: true` (`missing` kosong), lalu
   `POST /estates/{eid}/activate` (`setup → active`).

## 4. Periksa tautan tertunda

`GET /api/manager/v1/estates/{eid}/pending-links` (owner org atau `pengelola_admin`; juga di layar
`/app/pengelola/rumah-tangga`). Satu tautan per BAST yang belum menjadi rumah tangga:

| `reason` | Arti | Tindakan |
|---|---|---|
| `no_scope` | Proyek unit belum punya kawasan, atau cluster unit belum tercakup | Buat kawasan atau cakupan (langkah 3). Tautan diproses ulang otomatis |
| `no_party_phone` | Pembeli BAST (pelanggan atau lead dari deal) tanpa nomor HP sah | Lengkapi nomor di data pelanggan legacy |
| `conflict` | `detail` menjelaskan: unit masih punya kepemilikan atau rumah tangga terbuka lain, nomor HP milik pelanggan lain atau anak, atau pelanggan sudah terhubung ke nomor lain | Telusuri data legacy. Pembatalan BAST lama di unit yang sama memproses ulang tautan `conflict` unit itu |

- Tautan `no_party_phone` dan `conflict` hanya diproses ulang saat cakupan baru dibuat untuk proyeknya atau
  saat BAST di unit yang sama dibatalkan. F2 belum punya rute "coba lagi" untuk satu tautan
  (`f2-follow-ups.md`). Catat tautan yang tersisa di tiket pilot.
- Rekonsiliasi tidak menerbitkan ulang BAST yang sudah punya tautan `open`.

## 5. Batch undangan (rumah tangga *backfill* dan undangan kedaluwarsa)

Pengelola (`pengelola_admin`) atau owner org, lewat layar rumah tangga atau API:

1. `GET /estates/{eid}/households?status=pending_activation`: pilih rumah tangga dengan
   `owner_invite_open: false`, yaitu *backfill* yang pemiliknya belum diundang, atau rumah tangga yang
   undangan pemiliknya sudah kedaluwarsa. Layar hanya menampilkan kotak centang untuk rumah tangga ini.
2. `POST /estates/{eid}/invite-batches` dengan `household_ids` (1–500). Id yang tidak memenuhi syarat
   ditolak 422 dengan `invalid_ids`. Batch berstatus `draft`.
3. `POST /estates/{eid}/invite-batches/{batch_id}/send`. Setiap pemilik mendapat undangan (72 jam), login
   portal (R6), dan notifikasi in-app. Bila terputus di tengah jalan, panggil ulang `send` untuk batch yang
   sama; rumah tangga yang sudah diundang dilewati.

- **Undangan kedaluwarsa: masukkan rumah tangga ke batch baru.** Berlaku untuk rumah tangga `bast_live`
  (undangan otomatis) dan *backfill* (batch lama). Penyapu (`estate_member_validity_sweep`, tiap 15 menit)
  lebih dulu mengubah undangan yang lewat 72 jam menjadi `expired`; sebelum itu `owner_invite_open` masih
  `true` dan batch menolaknya.
- **Tangguhkan** (`POST /households/{hid}/suspend`) hanya untuk rumah tangga `active`. Rumah tangga yang
  menunggu aktivasi menjawab 409 `illegal_transition`: rumah tangga itu tidak bisa dihidupkan lagi tanpa
  pemilik `active`.

Admin kawasan yang bukan owner org membuka layar rumah tangga lewat tautan `?kawasan=<eid>` dari owner org.

## 6. Kode masuk saat WA belum resmi (M-08)

Selama WA resmi belum aktif, OTP mungkin tidak terkirim. Warga masuk dengan kode dari pengelola:

1. Pengelola memastikan identitas warga secara langsung (tatap muka atau panggilan ke nomor terdaftar).
2. Di layar rumah tangga, buka anggota, pilih "Kode masuk anggota", tujuan `login`. API:
   `POST /api/manager/v1/households/{hid}/members/{mid}/login-code` dengan `{"purpose": "login"}`.
3. Kode 8 digit tampil **sekali** dan berlaku 10 menit (R16). Putar ulang dengan kunci idempotensi yang sama
   menjawab `replayed: true` tanpa kode; buat permintaan baru untuk kode baru. Setiap penerbitan tercatat
   di `access_audit_logs`.
4. Warga membuka `https://<domain>/app/masuk`, mengisi nomor HP undangan, memilih "Pakai kode dari
   pengelola", lalu memasukkan kode. Setelah masuk, warga menerima undangan di `/app/undangan`.

*Step-up* (undang, ubah, atau cabut anggota) dengan kode staf: tujuan `step_up` dan alasan wajib minimal 10
karakter. Semua pemilik rumah tangga warga itu mendapat notifikasi in-app (DD-31). Jangan menerbitkan kode
`step_up` tanpa permintaan warga yang terverifikasi.

Kode staf tidak boleh dikirim lewat kanal yang tercatat (chat grup, tiket, email).

## 7. Rotasi rahasia

### `APP_TOKEN_SECRET`

Rotasi bila kunci bocor atau diduga bocor. Akibat menurut kode sekarang:

- Semua token akses warga (900 detik) langsung ditolak 401, termasuk token palsu yang ditandatangani kunci
  lama.
- Cookie refresh `rdg_refresh` **tetap berlaku**: token refresh opak dan disimpan sebagai sha256 di
  `app_devices`, tidak bergantung pada kunci ini. Klien yang masih punya cookie mendapat token akses baru
  lewat refresh. Jadi rotasi tidak mengakhiri sesi warga.
- Untuk mengakhiri sesi, perangkat harus dicabut. Di F2 hanya warga sendiri yang bisa (`DELETE
  /me/devices/{did}`, keluar); pencabutan oleh pengelola ditunda ke F6 (rencana F2 R1, N-19) dan pencabutan
  massal belum ada (`f2-follow-ups.md`).
- Untuk memutus akses satu anggota ke rumah tangga sekarang: pemilik mencabut anggota itu
  (`DELETE /resident/v1/households/{hid}/members/{mid}`, dengan *step-up*). Otorisasi dibaca dari DB setiap
  permintaan, jadi akses ke rumah tangga itu langsung hilang walau sesinya masih hidup.

Nilai baru hanya ditulis bila `dc exec` berhasil dan hasilnya ≥ 32 karakter; selain itu berkas env dan
backend tidak diubah:

```bash
inst=<inst>; f="$(inst_env "$inst")"
cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
if v="$(dc "$inst" exec -T backend python -c "import secrets;print(secrets.token_urlsafe(48))")" \
   && [ "${#v}" -ge 32 ]; then
  envset "$f" APP_TOKEN_SECRET "$v"
  chmod 600 "$f"
  dc "$inst" up -d --no-build backend
  wait_healthy "$inst" 8
else
  echo "Rotasi dibatalkan: pembangkitan gagal atau hasilnya kosong; APP_TOKEN_SECRET tidak diubah." >&2
fi
unset v
```

### `ESTATE_FIELD_KEY`

**Jangan dirotasi sampai F3 menambah alat enkripsi ulang.** Kode sekarang memakai satu kunci. Mengganti kunci
membuat semua field `*_enc` lama (nomor rekening dan NPWP operator) tidak bisa didekripsi. F2 belum
mendekripsi apa pun, jadi kerusakannya baru terlihat saat F3 membaca field itu (503 `config_missing`). Tidak
ada jalan pulih selain kunci lama.

- Simpan salinan kunci di brankas rahasia operasional, di luar repo dan di luar server.
- Bila kunci bocor sebelum alat itu ada: catat insiden (`personal-data-incident.md`), jangan ganti kuncinya,
  dan eskalasi ke penjaga data.

## 8. Rollback

Legacy tetap berjalan di semua jalur rollback.

- **Matikan estate:** `POST /api/manager/v1/instance/estate-disable` (owner org, tanpa `Idempotency-Key`).
  Rute estate bergerbang menjawab 503 `estate_disabled` (`/api/estate/ready` dan `app-config` tetap
  menjawab); layar warga live menampilkan "belum aktif". Hook BAST
  berhenti mencatat event; rekonsiliasi menangkap BAST yang terlewat setelah estate menyala lagi (ingat
  catatan `enabled_at` di langkah 2).
- **Kosongkan rahasia** tidak diperlukan untuk rollback. `ESTATE_FIELD_KEY` jangan pernah dihapus dari
  berkas env selama ada data terenkripsi.
