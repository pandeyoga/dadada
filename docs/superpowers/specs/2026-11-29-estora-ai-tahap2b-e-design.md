# Estora AI Tahap 2b–2e — Briefing terjadwal, penjaga anggaran, cek berkas pra-KPR, progres dari foto

Tanggal: 29 Nov 2026 · Lanjutan tahap 1 (`2026-11-28-estora-ai-agent-cs-crm-design.md`) dan 2a (`2026-11-28-estora-ai-tahap2-portal-cs-design.md`).

## 1. Maksud
Menyelesaikan sisa daftar tahap 2 yang disetujui pemilik (urutan: briefing → anggaran → berkas KPR → foto progres). Pemilik
meminta "lanjutkan semua hingga selesai" tanpa putaran tanya-jawab lagi; semua keputusan di dokumen ini adalah **keputusan
builder** yang bisa dikoreksi pemilik. Voice note WA tetap ditunda (Claude tidak menerima audio).

## 2. Sasaran (empat fitur, semuanya default **mati** di Pengaturan AI, memakai anggaran AI bersama)
### 2b. Briefing pagi & laporan mingguan
- **Briefing pagi** setiap hari pukul 06.40 WIB untuk staf ber-peran `owner`, `sales_manager`, `finance_manager`,
  `project_manager` (daftar peran bisa diubah). Isi per penerima dihitung **dengan token penerima itu sendiri** lewat endpoint GET
  yang ada (RBAC tetap): lead & booking kemarin, tagihan jatuh tempo/terlambat, komplain & tiket chat mendekati/lewat tenggat,
  deviasi Kurva-S proyek, peringatan anggaran terbuka (2c). Angka dikumpulkan kode (deterministik); Claude hanya menulis narasi
  singkat dari angka itu (tanpa alat, effort `low`), dengan aturan "jangan menambah angka".
- Hasilnya disimpan sebagai **percakapan Copilot milik penerima** berjudul "Briefing pagi <tanggal>" (bisa dilanjutkan bertanya)
  + notifikasi di pusat notifikasi yang menautkan ke `/ai?c=<id>`. Tidak dikirim lewat WA/email.
- **Laporan mingguan** setiap Senin 07.10 WIB untuk `owner` + manajer: memakai `buat_laporan` (PDF + Excel + grafik) dari angka
  7 hari (penjualan, penagihan, komplain, progres, anggaran); ditautkan sama seperti briefing.
- Mode simulasi: isi angka tetap asli, narasi berlabel "Mode simulasi".

### 2c. Penjaga anggaran proyek
- Job harian 05.50 WIB per proyek, aturan **deterministik** (ambang di Pengaturan):
  (a) **lewat RAB**: realisasi item > RAB; (b) **hampir habis, fisik tertinggal**: realisasi ≥ 90% RAB sementara progres fisik
  terkait < 80%; (c) **lonjakan**: realisasi 7 hari terakhir > 3× rata-rata mingguan 8 minggu sebelumnya; (d) **kategori**:
  total kategori > 100% RAB kategori.
- Tiap pelanggaran → `ai_budget_alerts` {project_id, item_id|category, rule, severity (`tinggi` untuk a/d, `sedang` b/c),
  angka pendukung, penjelasan singkat + saran tindakan (Claude, effort `low`, hanya dari angka), status `open|ack|resolved`};
  dedup per (item/kategori, aturan) selama masih `open`; notifikasi ke PM proyek + `finance_manager`.
- Alat Copilot `peringatan_anggaran(project_id?)`; panel "Peringatan anggaran AI" di halaman anggaran proyek (tandai ditangani).
- Tidak pernah mengubah RAB/realisasi.

### 2d. Cek berkas pra-KPR dari foto
- **Staf**: tombol "Cek berkas KPR (AI)" di profil lead/pelanggan → unggah foto/PDF (≤ 10 berkas, ≤ 8 MB total) → Claude vision
  (Opus, effort `medium`, keluaran JSON terstruktur) mengenali jenis dokumen (KTP, KK, NPWP, slip gaji, rekening koran, SK kerja,
  surat nikah, SIUP/NIB, lainnya), keterbacaan, masa berlaku/periode, kecocokan nama antar-dokumen, masalah (buram, terpotong,
  kedaluwarsa, periode slip > 3 bulan). Dibandingkan dengan **daftar syarat** (karyawan vs wiraswasta; default di Pengaturan,
  atau syarat produk KPR bila tersedia) → status "Lengkap untuk diajukan" / "Kurang: …" dengan label tetap **"Pemeriksaan awal,
  bukan keputusan bank"**.
- **WhatsApp**: foto/dokumen dari kontak yang sudah **opt-in `documents`** (balas YA) diperiksa otomatis; hasil tampil di panel
  AI Inbox + draf balasan ke pembeli berisi daftar kekurangan (draf, tidak otomatis). Belum opt-in → draf meminta izin
  (`consent.ask_optin(kind="documents")`); berkas tidak diproses.
- Data: berkas asli disimpan sebagai berkas milik lead/pelanggan (`owner_type: "kpr_precheck"`); hasil di `ai_kpr_prechecks`;
  **NIK hanya 4 digit terakhir**, nomor rekening dimasker; tidak ada isi dokumen di log.

### 2e. Progres dari foto lapangan
- Saat foto lapangan diunggah (log konstruksi berfoto) **atau** atas permintaan ("Analisis AI" pada foto / alat Copilot
  `analisis_foto_progres`), Claude vision membandingkan foto dengan definisi fase/langkah jadwal unit: tahap yang terlihat,
  perkiraan rentang progres, item terlihat, temuan mutu/K3. Hasil di `ai_photo_insights`.
- Fase **manual**: bila perkiraan berbeda ≥ 15 poin dari progres tercatat → **kartu usulan** ubah progres (lewat endpoint
  `POST /construction/phases/{id}/progress`, disetujui PM/site engineer dengan izin `construction.update`). Fase **otomatis**
  (`work_category`) → hanya saran "verifikasi item jadwal unit" (tanpa aksi). Tidak pernah otomatis.
- Analisis otomatis dibatasi N foto per hari (default 30) demi biaya; sisanya bisa dianalisis manual.

## 3. Bukan sasaran
Pengiriman briefing via WA/email; mengubah RAB/realisasi; keputusan KPR/scoring bank; unggah berkas KPR dari portal pembeli;
pengukuran progres presisi (AI hanya perkiraan); voice note.

## 4. Anti-sasaran
- Briefing memuat data yang penerimanya tidak berhak lihat (wajib token penerima).
- AI mengarang angka di briefing/peringatan (angka hanya dari kode).
- Berkas pembeli diproses **tanpa** opt-in `documents` (WA) atau NIK lengkap tersimpan/terkirim ke log.
- Progres/anggaran berubah **tanpa** persetujuan manusia.
- Biaya lolos dari batas anggaran (semua job berhenti saat `stop`; peringatan 80% berlaku).

## 5. Batasan
Sama dengan tahap 1/2a: FastAPI/Motor, `.py` ≤ 800 / `.js` ≤ 500 baris, gate kepatuhan (4 pelanggaran lama), aturan Claude
(adaptive thinking, effort eksplisit, tanpa `tool_choice` paksa, `strict: true`, cek `stop_reason`, riwayat aman preserved
thinking, fallback refusal), simulasi jujur tanpa kunci, FakeClaude di tes. Job berkala mengikuti pola `scheduler_core` /
`scheduler_p*.py` (pembungkus menangkap galat; satu job gagal tidak mematikan scheduler), jam dalam WIB.

## 6. Pendekatan (keputusan builder)
| Pilihan | Dipilih | Alasan |
|---|---|---|
| Angka briefing/anggaran dihitung AI lewat alat vs dihitung kode | **Kode** | Deterministik, murah, tidak bisa mengarang; AI hanya menulis |
| Briefing dikirim via notifikasi + percakapan Copilot vs WA/email | **Notifikasi + Copilot** | Tanpa aturan WA 24 jam/template; bisa langsung ditanyai lanjut |
| Cek berkas via Copilot umum vs alur khusus | **Alur khusus** (tombol di profil + WA ber-opt-in) | Keluaran terstruktur, syarat KPR, label tetap, masking |
| Progres dari foto: otomatis ubah vs usulan | **Usulan** | Progres memengaruhi penagihan bertahap; wajib manusia |

## 7. Diserahkan ke builder
Nama berkas/komponen, bentuk API, desain panel, skema JSON keluaran vision, cara memetakan item anggaran ke progres fisik
(pakai relasi yang ada; bila tidak ada, aturan (b) memakai progres proyek), penempatan tombol di halaman yang ada.
