# Runbook: restore

Spec §9.4. ADR 0002 dan 0012. Ada dua jenis restore. Keduanya berbeda cakupan.

| Jenis | Alat | Cakupan |
|---|---|---|
| A. Restore server | `bash deploy/backup.sh restore <inst> <arsip.gz>` (mongorestore) | Seluruh DB, termasuk koleksi estate di instance replset |
| B. Restore di dalam aplikasi (legacy, P0 D8) | UI Data / `POST /api/data-mgmt/restore`, `POST /api/data-mgmt/snapshots/{sid}/restore`, `POST /api/data-mgmt/full/sessions/{sid}/commit` | Koleksi legacy saja. Koleksi estate tidak pernah disentuh (DD-27) |

Data estate **hanya** dibackup dan dipulihkan lewat jenis A. Instance yang belum T0 tidak punya data estate.

Jalankan perintah sebagai root dari akar repo di server, di subshell yang sudah `source deploy/lib.sh`
(lihat `t0-replica-set.md`, "Persiapan shell").

## A. Restore server (`deploy/backup.sh`)

### Cara kerja di kode

- Backup: `bash deploy/backup.sh` (semua instance) atau `bash deploy/backup.sh <inst>`. Arsip di
  `deploy/backups/<inst>/sipro-<inst>-<YYYY-MM-DD_HHMM>.archive.gz`, disimpan 14 hari.
  - Instance standalone: `mongodump --db <DB_NAME> --archive --gzip`. Tanpa oplog.
  - Instance replset: `mongodump --oplog --archive --gzip`. Dump penuh semua DB, *point-in-time*.
  - Satu instance gagal tidak menghentikan instance lain. Arsip yang gagal atau rusak dihapus, arsip lama instance itu
    tidak ikut dibersihkan, dan skrip berakhir dengan `GAGAL: backup gagal: <inst>` (exit 1).
  - Backup semua instance melewati instance yang mongo-nya mati (peringatan, bukan gagal). Backup yang menyebut nama
    instance itu gagal. Bila tidak ada satu pun yang ter-backup, skrip gagal.
- Restore: `bash deploy/backup.sh restore <inst> <arsip.gz>`, lalu skrip menjalankan `dc <inst> restart backend`.
  - Instance replset: `mongorestore --archive --gzip --drop --oplogReplay`.
  - Instance standalone: `mongorestore --archive --gzip --drop --nsInclude="<DB_NAME>.*"`.
  - Arsip yang rusak ditolak (`gzip -t`) sebelum ada data yang di-drop.
- `MONGO_TOPOLOGY` hanya boleh `replset`, `standalone`, atau kosong. Kutip, spasi tepi, dan akhiran CRLF diabaikan. Nilai
  lain ditolak, karena salah tebak berarti backup dan restore memakai mode yang salah.

### Jebakan yang wajib dipahami

1. **Mode restore mengikuti `MONGO_TOPOLOGY` instance saat ini, bukan isi arsip.** Skrip tidak membaca
   jenis arsip.
2. **Cabang replset memulihkan SEMUA DB di arsip**, bukan hanya `<DB_NAME>`. Layar menyebutnya "SEMUA database di
   arsip".
3. **`--drop` hanya membuang koleksi yang ada di arsip.** Koleksi yang dibuat setelah backup (misalnya
   koleksi baru dari rilis berikutnya) tetap ada, lengkap dengan data setelah backup. Hasilnya campuran
   data lama dan baru. Periksa sebelum restore (langkah 4 di "Restore produksi").
4. Akibat jebakan 1 (terverifikasi lewat gladi 2026-12-13, lihat "Hasil gladi terakhir"):

| Arsip \ Instance sekarang | Standalone | Replset |
|---|---|---|
| Arsip standalone (sebelum T0, tanpa oplog) | Jalan: `<DB_NAME>.*` dipulihkan | **Tidak bisa lewat `backup.sh` apa adanya.** `--oplogReplay` pada arsip tanpa oplog. mongorestore berhenti dengan exit 1 (`Failed: no oplog file to replay`) sebelum men-drop apa pun. Data tidak berubah |
| Arsip replset (setelah T0, ada oplog) | Hanya `<DB_NAME>.*` yang dipulihkan, tanpa oplog. Hasilnya **bukan** *point-in-time*; DB lain di arsip diabaikan | Jalan: semua DB, *point-in-time*. Dari `admin`, arsip hanya memuat `admin.system.version`; `config` tidak ada di arsip. Tidak ada galat dan node tetap `PRIMARY` |

Arsip standalone untuk instance replset: kembalikan dulu instance ke standalone (`t0-replica-set.md`
langkah 10.2), lalu restore. Jangan menjalankan `mongorestore` manual di produksi tanpa gladi.

### Gladi restore replset (WAJIB sebelum restore produksi)

Lakukan di mongo sementara, tidak pernah di instance produksi. Ulangi setiap kali versi image mongo berubah.
Catat hasilnya di tiket.

```bash
ARSIP=deploy/backups/<inst>/sipro-<inst>-<stamp>.archive.gz      # arsip yang akan dipakai
docker run -d --name restore-gladi mongo:7 --replSet rs0 --bind_ip_all
until docker exec restore-gladi mongosh --quiet --eval 'db.adminCommand("ping").ok' >/dev/null 2>&1; do sleep 2; done
docker exec restore-gladi mongosh --quiet --eval "rs.initiate({_id: 'rs0', members: [{_id: 0, host: 'localhost:27017'}]})"
docker exec restore-gladi mongosh --quiet --eval 'rs.status().members[0].stateStr'   # ulangi sampai PRIMARY
```

Periksa tiga hal:

- **(a) Arsip tanpa oplog dengan `--oplogReplay`.** Isi dulu gladi dengan arsip replset mana pun, lalu catat
  `mongo_counts restore-gladi <DB_NAME>`. Jalankan perintah cabang replset dengan arsip **standalone**:
  ```bash
  docker exec -i restore-gladi mongorestore --archive --gzip --drop --oplogReplay < <arsip-standalone>
  ```
  Harapan: perintah gagal **dan** jumlah dokumen tidak berubah. Bila ada yang ter-drop, jangan pernah
  menjalankan kombinasi ini di produksi.
- **(b) Restore penuh dengan `--drop` di mongo:7.** Jalankan perintah cabang replset dengan arsip replset:
  ```bash
  docker exec -i restore-gladi mongorestore --archive --gzip --drop --oplogReplay < "$ARSIP"
  ```
  Harapan: selesai tanpa galat pada `admin`/`config`, node tetap `PRIMARY`, dan `mongo_counts` sama dengan
  instance sumber saat backup. Catat setiap peringatan tentang `admin`/`config`.
- **(c) Arsip replset di standalone.** Di mongo standalone sementara (`docker run -d --name restore-gladi-sa
  mongo:7`), jalankan cabang standalone dan pastikan hanya `<DB_NAME>.*` yang muncul:
  ```bash
  docker exec -i restore-gladi-sa mongorestore --archive --gzip --drop --nsInclude="<DB_NAME>.*" < "$ARSIP"
  ```

Bersihkan: `docker rm -f restore-gladi restore-gladi-sa`. Hasil gladi yang menyimpang → hentikan, jangan
restore produksi lewat `backup.sh`, eskalasi ke penjaga data.

### Hasil gladi terakhir

Tanggal 2026-12-13. Image `mongo:7` = server 7.0.50, mongodump/mongorestore 100.20.1. Data uji: DB
`sipro` berisi koleksi legacy (`units`, `customers`, `projects`, `unit_handovers`) dan 11 koleksi
`pd_*` dengan validator dan indeks dari `indexes.install_all`. Saat backup, ada penulis aktif yang
menyisipkan `activity_log` bernomor urut. Perintah persis sama dengan `deploy/backup.sh`.

| Kasus | Hasil |
|---|---|
| (a) Arsip standalone + `--drop --oplogReplay` ke replset berisi data | Exit 1, `Failed: no oplog file to replay`. Tidak ada yang ter-drop; jumlah dokumen sama persis |
| (b) Arsip replset + `--drop --oplogReplay` ke replset yang datanya sudah diubah | Exit 0, 67 entri oplog diterapkan. Dokumen yang dihapus setelah backup kembali, dokumen yang ditambah hilang. `activity_log` berurutan tanpa celah (*point-in-time*). Node tetap `PRIMARY`. `indexes.verify()` tanpa masalah. `t0_check` exit 0. Tidak ada galat `admin`/`config`. **Koleksi yang dibuat setelah backup tetap ada** (jebakan 3) |
| (c) Arsip replset + `--nsInclude="<DB_NAME>.*"` ke standalone | Exit 0, hanya `<DB_NAME>.*` yang dipulihkan. Oplog tidak diterapkan, jadi `activity_log` lebih sedikit dari (b): salinan per koleksi, bukan *point-in-time* |

Baris `don't know what to do with subdirectory ..., skipping...` di awal log mongorestore normal untuk
mode arsip. Bukan galat.

### Restore produksi

1. Gladi untuk kombinasi arsip dan topologi ini sudah lulus.
2. Periksa arsip: `gzip -t <arsip.gz>`. Periksa topologi: `envget deploy/instances/<inst>.env MONGO_TOPOLOGY`.
   Cocokkan dengan tabel di atas.
3. Bila estate menyala, matikan dulu (`POST /api/manager/v1/instance/estate-disable`, lihat
   `t0-replica-set.md` langkah 10.1). Restore replset menimpa data estate, termasuk ledger nanti.
4. Cari koleksi yang ada di instance tetapi tidak ada di arsip (jebakan 3). Perintah `--dryRun` tidak
   mengubah data:
   ```bash
   CID="$(dc <inst> ps -q mongo)"
   docker exec -i "$CID" mongorestore --archive --gzip --dryRun -v < <arsip.gz> 2>&1 \
     | grep -oE 'found collection `[^`]+` bson' | cut -d'`' -f2 | sort -u > /tmp/ns-arsip.txt
   docker exec "$CID" mongosh --quiet <DB_NAME> \
     --eval 'db.getCollectionNames().forEach(c => print(db.getName() + "." + c))' | sort > /tmp/ns-live.txt
   comm -13 /tmp/ns-arsip.txt /tmp/ns-live.txt   # koleksi yang TIDAK akan disentuh restore
   ```
   Daftar kosong: lanjut. Ada isinya: catat di tiket. Koleksi itu tetap berisi data setelah backup.
   Putuskan bersama penjaga data apakah dibiarkan atau dikosongkan setelah restore. Jangan men-drop
   koleksi estate tanpa persetujuan itu.
5. Backup keadaan sekarang, supaya restore bisa dibatalkan: `bash deploy/backup.sh <inst>`.
6. Disarankan: `dc <inst> stop backend`, supaya tidak ada tulis selama restore.
7. Restore: `bash deploy/backup.sh restore <inst> <arsip.gz>`.
8. Pastikan backend jalan dan sehat: `dc <inst> up -d backend`, lalu `wait_healthy <inst> 8`.
9. Verifikasi:
   - `mongo_counts "$(dc <inst> ps -q mongo)" <DB_NAME>` sesuai harapan;
   - instance replset: `dc <inst> exec -T backend python -m platform_data.t0_check` → exit 0;
   - `curl -fsS https://<domain>/api/estate/ready`.
10. Nyalakan estate lagi bila perlu (`t0-replica-set.md` langkah 9).

Setelah restore *point-in-time*, event outbox yang `pending` di arsip akan dikirim ulang. Handler wajib
idempoten (ADR 0009). Catat di tiket bila ada efek luar (WA) yang mungkin terkirim dua kali.

## B. Restore di dalam aplikasi (legacy)

- Restore, snapshot, impor/ekspor "Semua Data", dan purge legacy mengecualikan koleksi berawalan
  `estate_`/`pd_` dan semua koleksi di `estate.public_api.owned_collections()`, ditambah cadangan statis
  `_ESTATE_FALLBACK` di `backend/tenant_data.py` (R12).
- Restore atau impor penuh mode `replace` ditolak **409** bila akan membuang baris `units`, `customers`,
  `projects`, atau `unit_handovers` yang dirujuk estate. Pesannya dari `backend/estate_refs.py`
  ("Ditolak: data ini masih dipakai modul kawasan (estate) — ...").
- Bila daftar rujukan tidak bisa dibaca, penghapusan juga ditolak (gagal-tertutup, `(pemeriksaan rujukan
  gagal)`).
- Mode `replace` utuh atau batal (ADR 0017, `backend/data_mgmt_swap.py`):
  - Arsip yang ditolak database: **400** "... Data tidak berubah." Perbaiki arsipnya, lalu ulangi.
  - Gagal saat mengisi: **500** "... Semua data lama sudah dikembalikan." Cari penyebabnya di log `sipro.data_mgmt.swap`.
  - "... belum bisa dikembalikan otomatis" atau server mati di tengah: jangan ulangi restore. Ikuti "Mengembalikan salinan
    lama" di bawah.
- Tindakan saat 409: lepaskan rujukannya di modul kawasan dulu, atau pakai mode yang tidak menghapus
  (restore `merge`, impor penuh `update`). Jangan menghapus data estate lewat Mongo langsung.
- Pengecualian: purge oleh aktor `system:start_empty` (START_EMPTY saat seed) melewati cek rujukan (R11).
- Diuji di `backend/tests_estate/test_g20_legacy_tools.py` (G20).

### Mengembalikan salinan lama

Hanya bila ada koleksi `_restore_<id>_old_<koleksi>` yang tertinggal. Backup dulu (`bash deploy/backup.sh <inst>`), hentikan
backend instance itu, lalu di `mongosh <DB_NAME>` di container mongo:

```js
db.getCollectionNames().filter(n => n.startsWith('_restore_'))     // satu salinan per koleksi
const id = '<id>', koleksi = '<koleksi>', org = '<org_id>'
const lama = db.getCollection(`_restore_${id}_old_${koleksi}`)
lama.countDocuments({})                                            // cocokkan dengan perkiraan sebelum lanjut
db.getCollection(koleksi).deleteMany({org_id: org})                // file_blobs: {path: {$regex: `/${org}/`}}
lama.aggregate([{$merge: {into: koleksi, on: '_id', whenMatched: 'replace'}}], {bypassDocumentValidation: true})
db.getCollection(koleksi).countDocuments({org_id: org})            // harus sama dengan jumlah di salinan
lama.drop()                                                        // hanya setelah jumlahnya sama
```

Ulangi untuk setiap salinan dengan `<id>` yang sama, lalu jalankan backend lagi. Koleksi `_restore_<id>_new_*` boleh langsung
dibuang. Salinan lama memuat rahasia kanal dalam bentuk terenkripsi, jadi jangan dibiarkan tertinggal.
