# Runbook: T0 (replica set) untuk instance yang ada

Spec §9.1. ADR 0002 dan 0013. Rulings R14 dan R15.

T0 bukan prasyarat rilis (DD-25). Tanpa replica set, legacy tetap jalan dan estate tetap mati. T0 wajib
per instance hanya sebelum estate dinyalakan di instance itu. Instance baru dari `deploy/add_instance.sh`
sudah memakai replica set (`MONGO_TOPOLOGY=replset`), jadi runbook ini hanya untuk instance lama.

## Cara kerja di kode

- T0 diaktifkan per instance oleh `MONGO_TOPOLOGY=replset` di `deploy/instances/<inst>.env`.
- Fungsi `dc` di `deploy/lib.sh` lalu menambah override `deploy/compose.instance.rs.yml`
  (`COMPOSE_RS_FILE`):
  - mongo: `--replSet rs0 --bind_ip_all --oplogSize 1024`;
  - log mongo ke `json-file` dengan rotasi (20 MB × 5), bukan `/dev/null`;
  - healthcheck menjalankan `rs.initiate` secara idempoten dan baru sehat bila node primary yang bisa ditulis;
  - backend: `MONGO_URL=mongodb://mongo:27017/?replicaSet=rs0`.
- `deploy/backup.sh` memakai `mongodump --oplog` (dump penuh) untuk instance replset.
- Deviasi dari spec §9.1 langkah 6: `deploy/compose.instance.yml` dan `deploy/docker-compose.yml` tidak
  diubah. URL replica set datang dari override.
- Stack lama satu domain (`deploy/docker-compose.yml`, tanpa `deploy/instances/`) tidak didukung runbook
  ini (R14). Berkas itu tidak diubah. Instance seperti itu harus pindah ke multi-instance dulu; caranya di
  luar cakupan runbook ini.

## Persiapan shell

Jalankan sebagai root dari akar repo di server. Buka subshell dulu, karena fungsi `die` di `lib.sh`
memanggil `exit`:

```bash
bash
source deploy/lib.sh        # memuat dc, envget, envset, wait_healthy, mongo_counts
```

Ganti `<inst>` dengan nama instance dan `<domain>` dengan domainnya (`envget deploy/instances/<inst>.env DOMAIN`).

## Langkah

### 1. Pra-cek

- Pastikan instance belum replset: `envget deploy/instances/<inst>.env MONGO_TOPOLOGY` kosong.
- Ukuran data (byte): `dc <inst> exec -T mongo mongosh --quiet --eval 'db.adminCommand({listDatabases: 1}).totalSize'`.
- Ruang disk: `df -h /var/lib/docker`. Wajib ≥ 2× ukuran data + 1 GB oplog.
- Versi mongo: `dc <inst> exec -T mongo mongod --version`. Harus 7.x (image `mongo:7`).
- Pilih jendela pemeliharaan instance ini dan umumkan (DD-34). Selama langkah 3–8, `/api/*` instance ini
  tidak melayani.

### 2. Backup wajib berhasil

```bash
bash deploy/backup.sh <inst>
```

- Instance standalone dibackup dengan `mongodump --db <DB_NAME>`. Arsipnya di
  `deploy/backups/<inst>/sipro-<inst>-<YYYY-MM-DD_HHMM>.archive.gz`.
- Gagal → runbook **berhenti**. Perilaku `deploy/update.sh` tidak diubah oleh T0.

### 3. Hentikan backend

```bash
dc <inst> stop backend
```

Mongo tetap jalan. Tidak ada tulis baru setelah ini.

### 4. Dump akhir dan uji restore

```bash
bash deploy/backup.sh <inst>                     # arsip akhir = arsip rollback
ARSIP=deploy/backups/<inst>/sipro-<inst>-<stamp>.archive.gz
DB="$(envget deploy/instances/<inst>.env DB_NAME)"
docker run -d --name t0-uji-<inst> mongo:7       # mongo terpisah, sementara
until docker exec t0-uji-<inst> mongosh --quiet --eval 'db.adminCommand("ping").ok' >/dev/null 2>&1; do sleep 2; done
docker exec -i t0-uji-<inst> mongorestore --archive --gzip < "$ARSIP"
mongo_counts "$(dc <inst> ps -q mongo)" "$DB" > /root/t0-<inst>-asli.txt
mongo_counts t0-uji-<inst> "$DB" > /root/t0-<inst>-uji.txt
diff /root/t0-<inst>-asli.txt /root/t0-<inst>-uji.txt && echo "jumlah dokumen sama"
docker rm -f t0-uji-<inst>
```

Jumlah dokumen per koleksi harus sama. Beda → berhenti, nyalakan lagi backend (`dc <inst> up -d backend`).

### 5. Ubah compose mongo

```bash
envset deploy/instances/<inst>.env MONGO_TOPOLOGY replset
dc <inst> config --no-interpolate | grep -n -e replSet -e replicaSet    # tanpa mencetak nilai rahasia
```

Keluaran harus memuat `--replSet` (mongo) dan `replicaSet=rs0` (backend). Jangan jalankan `dc <inst> config`
tanpa `--no-interpolate`: perintah itu mencetak nilai env rahasia.

### 6. Ubah koneksi backend

Tidak ada langkah manual. `MONGO_URL` replica set datang dari `deploy/compose.instance.rs.yml`.

### 7. Nyalakan mongo

```bash
dc <inst> up -d mongo
dc <inst> ps mongo                                                   # tunggu status (healthy)
dc <inst> exec -T mongo mongosh --quiet --eval 'rs.status().members[0].stateStr'   # PRIMARY
```

Container mongo dibuat ulang dengan perintah baru. Volume data tetap. Healthcheck menginisiasi `rs0`.

### 8. Nyalakan backend dan periksa

```bash
dc <inst> up -d backend
wait_healthy <inst> 8                                  # liveness legacy /api/health
dc <inst> exec backend python -m platform_data.t0_check
curl -fsS https://<domain>/api/estate/ready
```

- `t0_check` menjalankan transaksi uji (insert lalu abort di `pd_migration_runs`) dan mencatat hasilnya di
  `pd_migration_runs` (nama `t0_check`). Keluaran yang benar: `{"replica_set": true, "tx_probe": true}`,
  exit 0. Di luar TTY (skrip, `bash -c`), tambahkan `-T` setelah `exec`.
- Catatan `t0_check` (perilaku kode saat ini):
  - Bila Mongo tidak terjangkau, `python -m platform_data.t0_check` bisa memakan sekitar 60 detik sebelum gagal
    (dua kali *server selection timeout* 30 detik: deteksi replica set, lalu pencatatan ke `pd_migration_runs`).
    Jangan dianggap menggantung; tunggu sampai selesai.
  - Tanpa env `DB_NAME`, keluaran stderr penuh *traceback* `KeyError: 'DB_NAME'`, dan baris JSON tetap tercetak
    sebagai `{"replica_set": false, "tx_probe": false}` dengan exit 1. Itu tampak seperti T0 gagal padahal
    penyebabnya konfigurasi. Periksa `DB_NAME` (dan `MONGO_URL`) lebih dulu sebelum menyimpulkan replica set bermasalah.
- Deviasi dari spec §9.1 langkah 7: transaksi uji berjalan lewat backend, jadi dilakukan setelah backend
  menyala. Legacy aman di replica set, jadi urutan ini tidak berisiko.
- `/api/estate/ready` harus 200 dengan `"ready": true`. Kode masalah bila 503:

| `problems[].code` | Arti | Tindakan |
|---|---|---|
| `replica_set_required` | Backend tidak melihat primary replica set | Cek langkah 5 dan 7. `t0_check` harus `replica_set: true` |
| `validator_missing`, `index_missing` | Skema belum terpasang | `dc <inst> restart backend` (startup memasang skema). Masih merah → cari log `estate: pemasangan skema` |
| `validator_mismatch`, `index_mismatch` | Skema menyimpang dari spec | Jangan *drop* manual tanpa ulasan. Indeks dengan nama sama tapi opsi beda butuh perbaikan kode (R5) |
| `check_failed` | Pemeriksaan kesiapan galat | Lihat log backend `estate tidak siap` / `pemeriksaan kesiapan gagal` |

Rincian nama koleksi hanya ada di log backend (`dc <inst> logs --since 10m backend`), tidak di respons (R6).
`warnings` (`outbox_lag_seconds`, `outbox_dead`, `dq_open`) tidak membuat 503.

Catat hasil T0 (waktu, nama arsip rollback, keluaran `t0_check`) di tiket. Mulai saat ini backup instance
ini memakai `mongodump --oplog`; arsip lama sebelum T0 tidak bisa dipulihkan lewat `backup.sh` apa adanya
(lihat `restore.md`).

### 9. Nyalakan estate (terpisah, boleh hari lain)

Peran org `owner` menyalakan `estate.enabled` untuk org-nya (R3):

```bash
read -rs OWNER_TOKEN        # access_token owner dari POST /api/auth/login; tidak tampil di layar
curl -fsS -X POST https://<domain>/api/manager/v1/instance/estate-enable \
  -H "Authorization: Bearer $OWNER_TOKEN" -H "Idempotency-Key: t0-enable-<inst>-<yyyymmdd>"
```

- Wajib header `Idempotency-Key` (8–128 karakter `A-Z a-z 0-9 _ -`). Tanpa header → 428.
- Ditolak 503 (`replica_set_required` / `estate_not_ready`) bila `/api/estate/ready` merah.
- Bukan owner → 403. Berhasil → `{"estate_enabled": true, "enabled_at": ...}` dan entri `audit_logs`.
- Setelah *enable*, `estate_handover_reconcile` dibangunkan dan mengisi rumah tangga dari BAST lama (DD-28).
  Rahasia F2, setup kawasan, dan undangan warga: `estate-f2-pilot.md`.

### 10. Rollback

Legacy tetap berjalan di semua jalur rollback.

1. **Matikan estate.** Tidak butuh replica set, transaksi, atau `Idempotency-Key`. Isi `OWNER_TOKEN` seperti
   langkah 9:
   ```bash
   curl -fsS -X POST https://<domain>/api/manager/v1/instance/estate-disable \
     -H "Authorization: Bearer $OWNER_TOKEN"
   ```
   Jawaban: `{"estate_enabled": false}`.
2. **Kembali ke standalone (data tetap terbaca).** Hapus baris `MONGO_TOPOLOGY=replset` dari
   `deploy/instances/<inst>.env` (sunting manual), lalu:
   ```bash
   dc <inst> up -d
   wait_healthy <inst> 8
   ```
   `dc` tidak lagi memasang override. Mongo jalan tanpa `--replSet`, backend memakai URL tanpa `replicaSet`.
   Estate menjawab 503 dan `/api/estate/ready` merah. Itu perilaku yang diharapkan.
3. **Atau pulihkan arsip langkah 4.** Lakukan langkah 2 dulu, supaya `backup.sh` memakai mode standalone:
   ```bash
   bash deploy/backup.sh restore <inst> deploy/backups/<inst>/sipro-<inst>-<stamp>.archive.gz
   ```
   Data yang ditulis setelah langkah 4 hilang. Lihat `restore.md` sebelum menjalankannya.
