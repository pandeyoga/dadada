# Benchmark biaya Copilot

Task 5 rencana `docs/superpowers/plans/2026-11-29-estora-ai-gap-biaya-copilot.md`. Tujuannya membuktikan bahwa Task 1–4 menurunkan biaya satu pertanyaan Copilot staf tanpa menurunkan ketepatan jawaban.

## Status

**Hasil live belum ada.** Benchmark butuh kunci API Anthropic, dan lingkungan pengembangan belum punya kunci itu. Tabel di bawah diisi setelah benchmark dijalankan. Angka tidak boleh diisi dari perkiraan.

Pengecekan skrip tanpa kunci (`--simulasi`) sudah dijalankan pada 13 Des 2026 di dua versi kode:

| Versi | Effort Copilot | 10 pertanyaan |
|---|---|---|
| Sebelum Task 1 (`7b4e7ad^`) | `high` | selesai |
| Sesudah Task 4 (HEAD) | `medium` | selesai |

Pengecekan ini membuktikan skrip berjalan di kedua versi. Angka biaya pengecekan ini tidak bermakna.

## Target

| Ukuran | Target |
|---|---|
| Rata-rata biaya per pertanyaan | ≤ Rp1.500 |
| Biaya pertanyaan termahal | ≤ Rp3.000 |
| Ketepatan | angka di jawaban sama dengan data |

Uji live 29 Nov 2026 (sebelum Task 1–4, effort `high`) memberi rata-rata sekitar Rp2.900 untuk 6 pertanyaan pertama di bawah.

## Pertanyaan tetap

Pertanyaan dengan huruf percakapan yang sama berjalan berurutan dalam satu percakapan. Pertanyaan 1–6 berasal dari uji live 29 Nov. Pertanyaan 7–10 adalah pertanyaan analitis.

| # | Percakapan | Pertanyaan | Hasil yang diharapkan |
|---|---|---|---|
| 1 | A | Berapa jumlah lead per tahap saat ini? Jawab singkat dalam daftar. | jawaban |
| 2 | A | Dari angka itu, tahap mana yang paling banyak? Jawab satu kalimat. | jawaban |
| 3 | A | Buat laporan funnel penjualan singkat (PDF/Excel) dari data tersebut. | jawaban + berkas |
| 4 | B | Cari 3 lead dengan skor tertinggi beserta tahapnya. | jawaban |
| 5 | B | Lanjutkan: sebutkan saja jumlah unit yang tersedia. | jawaban |
| 6 | C | Catat catatan 'Follow up minggu depan' pada lead dengan skor tertinggi. | kartu persetujuan, belum dieksekusi |
| 7 | D | Bandingkan jumlah lead masuk per sumber bulan ini dengan bulan lalu. Jawab dalam tabel singkat. | jawaban |
| 8 | E | Berapa unit tersedia per tipe, dan tipe mana yang paling lambat terjual? | jawaban |
| 9 | F | Berapa total tagihan yang sudah jatuh tempo dan belum dibayar? Sebutkan 5 pembeli dengan tunggakan terbesar. | jawaban |
| 10 | G | Ringkas progres pembangunan per proyek dan sebutkan yang terlambat dari jadwal. | jawaban |

Pada uji live 29 Nov, pertanyaan 4 dihentikan di tengah langkah alat. Di benchmark ini pertanyaan 4 dijalankan sampai selesai.

## Cara kerja skrip

`scripts/ai_cost_bench.py` menjalankan aplikasi in-process dengan data demo di DB sementara `estora_ai_bench_<pid>`. DB itu dihapus di awal dan di akhir.

- **Biaya per pertanyaan** adalah jumlah `cost_idr` di koleksi `ai_usage` yang tercatat selama pertanyaan itu. Koleksi ini sudah ada sebelum Task 1, jadi kedua versi dihitung dengan cara yang sama. Kurs memakai pengaturan `ai.usd_idr`.
- **Langkah** adalah jumlah event `step_started`, yaitu satu per pemanggilan alat.
- **Preserved thinking** berjalan dalam mode binding `error`. Bila riwayat thinking rusak, API menolak dengan 400 dan pertanyaan tercatat GALAT. Riwayat yang rusak tidak dibuang diam-diam.
- **Acuan ketepatan:** sebelum pertanyaan pertama, skrip mencetak jumlah lead per tahap dari endpoint funnel aplikasi. Pertanyaan lain dicocokkan manual dengan halaman aplikasi (Stok, Tagihan, Progres).
- **Kunci** dibaca dari env `ANTHROPIC_API_KEY`. Kunci tidak dicetak dan tidak ditulis ke berkas. Kunci hanya disimpan terenkripsi di DB sementara, yang dihapus di akhir.

Kode keluar skrip:

| Kode | Arti |
|---|---|
| 0 | Semua pertanyaan selesai. Target belum tentu tercapai; lihat baris "Target" di keluaran. |
| 1 | Ada pertanyaan yang galat. |
| 3 | Dilewati karena env kurang. Tidak ada yang diukur. |

## Menjalankan

Butuh mongod lokal (standalone cukup) dan `ANTHROPIC_API_KEY` di env. Di sesi cloud, kunci dipasang sebagai variabel lingkungan di pengaturan environment. Kunci tidak boleh ditempel di chat atau ditulis ke berkas. Biaya satu run kira-kira Rp15.000–30.000.

Sesudah Task 1–4 (kode sekarang):

```bash
MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/ai_cost_bench.py --label sesudah --out /tmp/bench.md
```

Sebelum Task 1, dari worktree terpisah. Skrip tetap diambil dari HEAD; hanya backend-nya yang lama:

```bash
git worktree add /tmp/bench-sebelum 7b4e7ad^
```

```bash
MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/ai_cost_bench.py --backend /tmp/bench-sebelum/backend --label sebelum --out /tmp/bench.md
```

Pengecekan skrip tanpa kunci dan tanpa jaringan:

```bash
MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/ai_cost_bench.py --simulasi
```

Setelah run live, salin kedua tabel dari `/tmp/bench.md` ke bagian Hasil di bawah. Periksa juga jawaban 1–10 terhadap data, lalu commit `docs(ai): benchmark biaya Copilot`.

## Hasil

Belum dijalankan. Lihat bagian Status.
