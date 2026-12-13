# Runbook: insiden data pribadi (UU PDP)

Dasar: UU 27/2022 tentang Pelindungan Data Pribadi, Pasal 46 (spec §2.1). Bila terjadi kegagalan pelindungan
data pribadi, pengendali data wajib memberi pemberitahuan tertulis **paling lambat 3×24 jam** kepada subjek data
pribadi dan lembaga. Jam mulai berjalan sejak insiden **diketahui**, bukan sejak selesai diselidiki.

Runbook ini prosedur internal, bukan nasihat hukum. Tafsir, penerima, dan isi akhir pemberitahuan
dikonfirmasi ke penasihat hukum. Bila ragu apakah wajib memberi tahu, anggap wajib dan siapkan pemberitahuan.

## Peran

| Peran | Tugas | Diisi oleh |
|---|---|---|
| Komandan insiden | Memegang keputusan, jam 3×24 jam, dan catatan | Pemilik instance atau penjaga data |
| Teknis | Membatasi, mengamankan bukti, menilai cakupan, memulihkan | Engineer yang bertugas |
| Hukum/kepatuhan | Menilai kewajiban, menyusun dan mengirim pemberitahuan | Penasihat hukum / DPO |
| Komunikasi | Menghubungi operator kawasan, developer, dan subjek data | Ditunjuk komandan |
| Pencatat | Mengisi templat di bawah dengan jam yang tepat | Ditunjuk komandan |

Satu orang boleh memegang lebih dari satu peran. Komandan dan pencatat wajib ditunjuk di menit pertama.

## Langkah

### 1. Catat waktu diketahui (J+0)

Tulis tanggal dan jam (WIB) saat insiden pertama diketahui. Hitung batas: J+0 ditambah 72 jam. Tulis batas
itu di bagian atas catatan.

### 2. Batasi (secepatnya)

- Cabut akses yang bocor: nonaktifkan akun lewat aplikasi, ganti sandi lewat
  `manage_security.py set-password` (lihat `docs/RUNBOOK_KEAMANAN_P0.md`).
- Rahasia server bocor, atau semua sesi staf harus dicabut → rotasi: `bash deploy/rotate_jwt_secret.sh <inst>`.
  Token lama tidak berlaku lagi.
  Rahasia lain diganti nilainya di `deploy/instances/<inst>.env` dengan nilai acak baru.
- Data estate terdampak → matikan estate: `POST /api/manager/v1/instance/estate-disable`
  (`t0-replica-set.md` langkah 10.1). Legacy tetap jalan.
- Jangan menghapus data, log, atau akun yang menjadi bukti.

### 3. Amankan bukti

Jalankan di subshell yang sudah `source deploy/lib.sh`:

```bash
bash deploy/backup.sh <inst>                                     # salinan DB saat ini
dc <inst> logs --since 72h --timestamps backend > /root/insiden-<inst>-backend.log
dc_edge exec -T caddy cat /data/access-<inst>.log > /root/insiden-<inst>-akses.log
chmod 600 /root/insiden-<inst>-*.log
```

- Simpan juga entri `audit_logs` legacy yang relevan (aksi staf, ekspor, unduhan).
- Log berisi data pribadi. Simpan hanya di server atau penyimpanan terbatas, jangan di chat atau tiket publik.

### 4. Nilai cakupan

- Data apa yang terungkap? Gunakan subjudul `### PII` di kartu desain (`backend/**/design_card.md`) untuk
  koleksi estate, dan skema legacy untuk koleksi lain.
- Berapa subjek data? Ada data anak, data keuangan (rekening, tagihan), nomor HP, atau dokumen identitas?
- Bagaimana dan kapan terjadi? Masih berlangsung?
- Instance dan org mana saja?

### 5. Putuskan dan kirim pemberitahuan (paling lambat J+72 jam)

Hukum/kepatuhan memutuskan bersama komandan. Pemberitahuan tertulis kepada subjek data dan lembaga memuat
minimal:
- data pribadi yang terungkap;
- kapan dan bagaimana data terungkap;
- upaya penanganan dan pemulihan.

Bila insiden mengganggu pelayanan publik atau berdampak serius pada kepentingan masyarakat, pertimbangkan juga
pemberitahuan kepada masyarakat. Catat jam kirim setiap pemberitahuan.

### 6. Pulihkan dan perbaiki

- Tutup celahnya dengan perubahan kode lewat PR biasa, lengkap dengan uji dan gerbang.
- Bila perlu restore, ikuti `restore.md`.
- Bila estate dimatikan, nyalakan lagi hanya setelah perbaikan terverifikasi.

### 7. Tutup

- Tinjauan pasca-insiden dalam 5 hari kerja: sebab, garis waktu, apa yang berhasil, apa yang diubah.
- Keputusan arsitektur baru dicatat sebagai ADR di `docs/adr/`.
- Simpan catatan lengkap di tempat terbatas.

## Catatan F1

`access_audit_logs` dan `data_subject_requests` (spec §5.2, `estate/compliance`) belum dibangun. Sampai itu
ada, jejak akses diambil dari `audit_logs` legacy, log backend, dan log akses Caddy.

## Templat catatan insiden

Jangan menulis nilai rahasia, sandi, atau isi data pribadi di catatan. Sebut jenis data dan jumlahnya saja.

```markdown
# Insiden data pribadi <YYYY-MM-DD>-<nomor>

- Diketahui: <YYYY-MM-DD HH:MM WIB>, oleh <nama/peran>, lewat <sumber>
- Batas pemberitahuan (diketahui + 3×24 jam): <YYYY-MM-DD HH:MM WIB>
- Komandan: <nama>   Teknis: <nama>   Hukum: <nama>   Komunikasi: <nama>   Pencatat: <nama>
- Instance/org: <inst>/<org_id>

## Ringkasan
<apa yang terjadi, dua sampai tiga kalimat>

## Data terdampak
- Jenis data: <nama, nomor HP, rekening, ...>
- Jumlah subjek (perkiraan): <angka>
- Ada data anak / keuangan / identitas: <ya/tidak, rincian>

## Garis waktu (WIB)
| Waktu | Kejadian / tindakan | Oleh |
|---|---|---|
| <HH:MM> | <...> | <...> |

## Pembatasan
- <akses dicabut, rahasia dirotasi, estate dimatikan, ...>

## Bukti yang diamankan
- <nama berkas arsip/log, lokasi terbatas>

## Pemberitahuan
| Penerima | Dikirim (WIB) | Saluran | Oleh |
|---|---|---|---|
| Subjek data | <...> | <...> | <...> |
| Lembaga | <...> | <...> | <...> |

## Sebab dan perbaikan
- Sebab: <...>
- Perbaikan: <PR/commit>, diverifikasi <tanggal>

## Tinjauan pasca-insiden
- Tanggal: <...>   Tindak lanjut: <...>   ADR: <nomor, bila ada>
```
