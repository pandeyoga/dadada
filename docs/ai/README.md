# Estora AI Tahap 1 — Panduan Admin

Untuk owner dan super admin. Estora AI memakai Claude (Anthropic). Dua fitur utama:
**Copilot** untuk staf (menu "Estora AI", `/ai`) dan **Agen Penjualan WhatsApp** (draf atau balasan otomatis di Inbox).
Semua pengaturan ada di **Estora AI → Pengaturan AI** (`/ai/settings`). Halaman ini hanya bisa dibuka peran dengan izin
`ai_settings.manage` (owner dan super admin).

## 1. Kunci API Anthropic

1. Buka akun Anthropic Console, buat kunci API, salin.
2. Di Estora: **Pengaturan AI → Kunci API**, tempel kunci, simpan.
3. Kunci disimpan terenkripsi di server dan tidak pernah ditampilkan utuh. Layar hanya menunjukkan 4 karakter terakhir.
4. Klik **Tes koneksi**. Di mode simulasi tes akan jujur menjawab bahwa ini simulasi; di mode live tes memanggil Claude
   dengan permintaan kecil.
5. Mengganti kunci: isi kunci baru dan simpan. Kunci lama tertimpa. Jangan menaruh kunci di chat, tiket, atau berkas repo.

## 2. Mode: simulasi vs live

| Mode | Perilaku |
|---|---|
| Mati | Semua fitur AI berhenti. |
| Simulasi | Tanpa kunci. Jawaban berskrip, bertanda "Data contoh" / "mode simulasi". Alat dan kartu persetujuan tetap berjalan sehingga alur bisa dicoba. Di WhatsApp, pemilah memakai kata kunci sederhana (bukan AI) dan draf diawali "[Draf simulasi, bukan AI sungguhan]"; semua tetap berupa draf, tidak ada balasan otomatis. Tidak ada biaya. |
| Live | Memanggil Claude sungguhan. Perlu kunci API valid. |

Tanpa kunci, mode efektif tetap simulasi walau dipilih live. Mulai dari simulasi untuk melatih tim, pindah ke live setelah
kunci dites dan batas biaya diisi.

## 3. Biaya dan batas anggaran

- Atur **Batas biaya bulanan (Rp)** di kartu Biaya. Pemakaian bulan berjalan (per model) terlihat di kartu yang sama.
- Estimasi biaya dihitung dari token yang dipakai dikali harga model, dikonversi ke Rupiah dengan **kurs USD-IDR** yang
  bisa Anda ubah di pengaturan. Angka ini estimasi; tagihan resmi tetap dari Anthropic.
- 80% terpakai: admin (owner/super admin) mendapat satu notifikasi per bulan.
- 100% terpakai: balasan otomatis dan draf WhatsApp **berhenti**. Copilot tetap bisa dipakai owner dan super admin; staf lain
  melihat pesan bahwa anggaran habis. Naikkan batas atau tunggu bulan berikutnya untuk membuka kembali.
- Model dan effort (kedalaman berpikir) punya nilai bawaan yang masuk akal; ubah hanya bila perlu, karena memengaruhi biaya.

### Effort dan batas langkah Copilot

- Effort Copilot (`ai.effort_copilot`) kini bawaan **`medium`** untuk menekan biaya per pertanyaan. Nilai yang sudah Anda simpan tidak berubah.
- Naikkan ke **`high`** bila jawaban terasa dangkal, misalnya analisis lintas modul atau laporan panjang. Atur di **Estora AI → Pengaturan AI → Copilot → Effort Copilot** (`/ai/settings`; pilihan: low | medium | high | xhigh | max). Makin tinggi, makin mahal per jawaban.
- Batas langkah alat Copilot (`ai.copilot_max_tool_rounds`, bawaan 6, rentang 2-12; di kartu Copilot yang sama) membatasi jumlah putaran alat per pertanyaan; setelah batas itu AI menjawab dengan data yang sudah ada.
- Admin melihat **≈ Rp** di setiap jawaban Copilot, dan jawaban termahal per periode lewat `GET /api/ai/usage?detail=turns`.
- Benchmark biaya 10 pertanyaan tetap (butuh kunci live): `scripts/ai_cost_bench.py`. Cara menjalankan dan hasilnya ada di `docs/ai/benchmark-biaya.md`.

## 4. Copilot (staf)

Menu **Estora AI**. Chat bergaya Claude untuk sales, CS, manajer, owner.

Bisa:
- Menjawab pertanyaan dari data Estora: lead, unit/stok, harga, simulasi KPR, tagihan, progres, komplain, funnel.
- Membuat laporan (tabel, grafik) dengan pratinjau di panel kanan, unduh PDF dan Excel.
- Riset web, hanya bila saklar **Riset web** menyala di Pengaturan dan di komposer. Data pribadi (NIK, nomor HP) diblokir
  dari kueri web.
- Menerima lampiran gambar/PDF (maks 8 MB) untuk dibaca AI.
- Mengusulkan aksi: ubah tahap lead, jadwalkan survei, catat catatan lead, kirim pesan WhatsApp, buat komplain/balasan.

Tidak bisa:
- Menulis langsung ke database atau melewati aturan sistem (jurnal, gerbang bukti lead, pelepasan unit).
- Menghapus data mentah. Pembatalan hanya lewat aksi resmi sistem.
- Melihat data di luar izin pengguna yang memakainya (alat memakai hak akses pengguna itu).
- Mengarang angka. Bila alat tidak memberi data, AI harus menjawab tidak tahu.

**Kartu persetujuan.** Setiap aksi tulis muncul sebagai kartu berisi daftar perubahan dan status bukti (mis. gerbang tahap
lead). Tidak terjadi apa-apa sebelum seseorang menekan **Setujui**. Bisa juga **Ubah** (hanya bidang yang aman diubah,
mis. isi pesan, catatan, waktu survei, alasan) atau **Tolak** (dengan alasan).
Aksi dijalankan dengan hak akses **penyetuju**, dan tercatat di **Audit** (pelaku AI, atas nama siapa, disetujui siapa).
Usulan dari agen WhatsApp (mis. jadwal survei) tampil di Inbox pada percakapan kontak itu ("Usulan agen WhatsApp").
Usulan kirim WhatsApp dijalankan lewat nomor **resmi**: teks bebas hanya di dalam sesi 24 jam, di luar itu wajib template;
kontak pertama lead hanya tercatat bila pesan benar-benar terkirim.
Peran yang bisa memakai Copilot diatur di Pengaturan Peran (`ai_copilot`, `ai_inbox`).

## 5. Agen Penjualan WhatsApp: kategori dan kemandirian

Tiap pesan masuk dipilah ke kategori, lalu AI menyiapkan balasan dari data Estora. Di tabel **Kemandirian** tiap kategori
punya mode:

| Mode | Arti |
|---|---|
| Draf | AI menyiapkan balasan di Inbox; sales memeriksa lalu Kirim, Edit, atau Tulis ulang. Bawaan semua kategori. |
| Otomatis | AI langsung membalas. Hanya di mode **live**, lewat kanal resmi, di dalam jendela 24 jam WhatsApp. Penolakan model, jawaban terpotong, atau galat layanan selalu diserahkan ke sales. |
| Mati | AI tidak berbuat apa-apa untuk kategori itu. |

Kategori: stok dan harga, simulasi KPR, lokasi dan fasilitas, jadwal survei, berkas KPR, tagihan dan pembayaran, progres dan
serah terima, komplain, sapaan umum. **Terkunci ke sales** (selalu diserahkan ke manusia, tidak bisa diubah): diskon dan
nego, janji dan komitmen, pembatalan dan refund, serta pesan yang AI tidak yakin.

**Syarat memilih Otomatis** (pilihan lain dinonaktifkan dengan alasannya):
- akurasi 30 hari terakhir minimal **95%** (ambang bisa diubah), dan
- minimal **50 sampel** (draf yang sudah ditinjau/dikirim).

Cara akurasi dihitung: draf terkirim tanpa ubah = benar; diedit ringan (90% atau lebih sama) = benar; ditulis ulang atau
dibuang = salah.

**Setelah Otomatis menyala:** 10% balasan otomatis diambil sebagai sampel untuk ditinjau di Inbox ("Tinjau sampel AI":
benar/salah). Kategori **turun otomatis ke Draf** dengan notifikasi bila akurasi sampel di bawah ambang, atau ada sinyal
negatif (kontak minta manusia, atau komplain soal jawaban AI). Setiap perubahan mode tercatat di riwayat pengaturan.

AI hanya melayani urusan Estora (properti, KPR, tagihan, progres). Bukan asisten umum, sesuai kebijakan Meta untuk bot WhatsApp.

## 6. Kanal WhatsApp

Tahap 1 mendukung **1 nomor resmi** (Cloud API atau Coexistence, satu mode aktif) dan **opsional 1 nomor gateway tidak resmi**.
Pilih di kartu **Kanal**. Setiap pesan ditandai kanalnya di Inbox.

**Cloud API (resmi).** Kredensial sudah ada di pengaturan WhatsApp Estora. Dipakai untuk balasan otomatis, broadcast,
playbook, dan pengingat.

**Coexistence (resmi).** Nomor yang sama dipakai di aplikasi WhatsApp Business di HP dan lewat API.
1. Onboarding dilakukan **di luar Estora**, di Meta Business atau lewat BSP Anda.
2. Isi kredensial (token, phone ID, WABA ID) di formulir WhatsApp Estora, lalu pilih mode Coexistence di kartu Kanal.
3. Pesan yang dikirim sales dari HP ikut tercatat di Inbox (label "Coexistence"), sehingga riwayat utuh.
4. Onboarding otomatis (Embedded Signup) belum ada di Tahap 1.

**Gateway tidak resmi (berisiko).** Untuk follow-up sales berbiaya rendah lewat layanan pihak ketiga. Ini **melanggar
ketentuan WhatsApp**: nomor bisa diblokir dan risiko ditanggung pemilik. Pengaman yang berlaku dan tidak bisa dimatikan:
- **tanpa balasan otomatis AI**; hanya pesan yang ditulis dan dikirim manusia (dari Inbox atau kartu persetujuan);
- tanpa broadcast, playbook, atau pengingat otomatis;
- batas kirim **20 pesan per jam** (bawaan, bisa diturunkan atau dinaikkan; pesan di atas batas ditolak dan dicatat);
- hanya ke kontak yang sudah **opt-in** (balas YA, lihat bagian 7). Minta izinnya dari Inbox: tombol
  **Minta izin kanal kedua** mengirim pertanyaan lewat nomor resmi (saat sesi 24 jam aktif); balasan YA mencatat opt-in;
- tombol **Matikan** menghentikan semua pengiriman seketika;
- setiap pengiriman dicatat dengan penanda kanal tidak resmi.

Pengaturan teknis gateway (URL dasar, token, format payload, rahasia webhook) disimpan terenkripsi dan tidak pernah
ditampilkan ulang. Gateway menerima pesan masuk di alamat webhook bertanda rahasia yang tampil di kartu Kanal.

## 7. Persetujuan dan privasi

- Kontak yang menghubungi lebih dulu dianggap setuju pesannya diproses.
- **Balasan AI pertama** ke tiap kontak memuat pemberitahuan singkat (teks bisa diubah di kartu Privasi) dan cara berhenti:
  balas **STOP** untuk berhenti, atau **manusia** untuk dialihkan ke sales. Opt-out yang sudah ada tetap dihormati.
- Persetujuan **eksplisit (balas YA)** wajib untuk: (a) dihubungi lewat nomor gateway tidak resmi, dan (b) pemrosesan
  berkas/dokumen. Persetujuan tersimpan per kontak dan per jenis.
- Data pribadi (NIK, nomor rekening) dimasking di hasil alat bila tidak diperlukan. Data pribadi tidak dikirim ke pencarian web.
- Isi pesan WhatsApp, catatan, dan hasil web diperlakukan sebagai data tak tepercaya, bukan perintah, untuk menahan
  prompt injection. Aksi tulis tetap butuh persetujuan manusia.
- Riwayat percakapan Copilot hanya terlihat oleh pemiliknya.

**Pesan suara (voice note).** Claude tidak bisa mendengar audio, dan Estora tidak memakai penyedia transkripsi. Saat
pelanggan mengirim pesan suara, agen tidak memanggil Claude: percakapan diberi label "Butuh sales · pesan suara" dan
dibuat satu **draf** (tidak pernah terkirim otomatis) yang meminta pelanggan menuliskan pertanyaannya. Beberapa pesan suara
berturut-turut dalam 30 menit hanya menghasilkan satu draf. Kontak yang STOP tidak diproses; bila anggaran `stop`, hanya
label yang dipasang. Transkripsi suara butuh penyedia terpisah dan keputusan pemilik.

## 8. Verifikasi identitas pembeli di WhatsApp

Data pribadi pembeli (virtual account, tagihan, status KPR, progres unit) hanya dijawab bila pembeli terverifikasi:
1. nomor pengirim sama dengan nomor yang terdaftar di sistem, **dan**
2. pembeli menyebut **4 digit terakhir NIK** yang cocok dengan data.

OTP lewat WhatsApp ke nomor yang sama tidak menambah keamanan di dalam chat WhatsApp, jadi tidak dipakai. **3 kali salah**
mengunci verifikasi 24 jam dan CS diberi tahu. Verifikasi berlaku **30 hari** (bisa diatur). Sebelum lolos, AI menawarkan
verifikasi atau tautan portal pembeli. Setelah lolos, AI hanya bisa membaca data kontak itu sendiri, tidak pernah data orang lain.
Agen WhatsApp memakai peran layanan terbatas (`ai_agent`, tanpa login manusia, hanya izin baca yang perlu, tanpa hapus).

## 9. Kelayakan KPR

AI memakai rasio cicilan maksimum **35% dari penghasilan** (pengaturan `ai.kpr_max_installment_ratio`, bisa diubah) dan
selalu menyebut hasilnya **perkiraan**, bukan keputusan bank. Angka cicilan berasal dari simulasi KPR sistem.

## 10. UU PDP dan DPIA

Dokumen ini bukan nasihat hukum dan **tidak menyatakan Estora patuh UU PDP**. Yang disediakan adalah fitur pendukung:
pemberitahuan, opt-in/opt-out, masking, pembatasan akses, dan jejak audit. Rekomendasi:
- **Konsultasikan dengan penasihat hukum** sebelum live, terutama soal dasar pemrosesan, transfer data ke penyedia AI di luar
  negeri, masa simpan, dan hak subjek data (akses, koreksi, hapus).
- Susun dan simpan **DPIA** (penilaian dampak pelindungan data pribadi) untuk pemrosesan percakapan pembeli, NIK, dan berkas
  KPR oleh AI. Catat tujuan, data yang diproses, penyedia (Anthropic, operator WhatsApp), risiko, dan mitigasi.
- Perbarui kebijakan privasi perusahaan dan teks pemberitahuan di kartu Privasi agar sesuai hasil tinjauan hukum.
- Tinjau Audit berkala untuk aksi AI dan kirim tanpa persetujuan (kanal tidak resmi).

## 11. Ringkasan pengaturan penting

| Kunci | Fungsi |
|---|---|
| `ai.mode` | mati / simulasi / live |
| `ai.budget_idr_month`, `ai.usd_idr` | batas bulanan dan kurs estimasi |
| `ai.accuracy_threshold`, `ai.accuracy_min_samples`, `ai.accuracy_window_days` | syarat Otomatis (95%, 50, 30 hari) |
| `ai.auto_sample_rate` | porsi balasan otomatis yang disampel (10%) |
| `ai.verification_ttl_days` | masa berlaku verifikasi pembeli (30) |
| `ai.kpr_max_installment_ratio` | rasio cicilan maksimum KPR (35%) |
| `ai.web_research_enabled` | izinkan riset web di Copilot |
| `ai.privacy_notice` | teks pemberitahuan di balasan AI pertama |
| `ai.voice_enabled` | saklar suara (mati). Live hanya bila mode AI Live dan kunci suara tersimpan |
| `ai.stt_provider`, `ai.stt_model` | penyedia suara (`openai` / `groq`) dan modelnya |
| `ai.voice_daily_limit`, `ai.voice_wa_daily_limit` | batas harian mikrofon per orang (30) dan WhatsApp per kontak (10) |
| `ai.voice_max_seconds`, `ai.voice_wa_max_seconds` | durasi maksimum mikrofon (60) dan pesan suara WhatsApp (300) |

## 12. Menjalankan uji AI

Uji berjalan in-process tanpa jaringan dan tanpa kunci Anthropic (memakai klien Claude palsu). Perlu MongoDB lokal.
Langkah lengkap (pasang MongoDB, dependensi) ada di `backend/tests_ai/README.md`. Intinya:

```bash
export MONGO_URL=mongodb://127.0.0.1:27017
cd backend && python -m pytest tests_ai -q
```

Uji frontend: `cd frontend && yarn test --watchAll=false src/components/ai`.
Gerbang invarian AI: `MONGO_URL=mongodb://127.0.0.1:27017 python3 scripts/verify_ai.py` (in-process, DB `estora_ai_gate`
di-drop tiap run). Memeriksa delapan hal: (1) AI tidak mengubah data bisnis tanpa aksi `executed`, (2) tidak ada balasan
otomatis lewat kanal tidak resmi, (3) anggaran 100% menghentikan balasan otomatis, (4) data pembeli tidak lintas kontak,
(5) setiap aksi `executed` punya entri Audit, (6) aksi kanal portal hanya dieksekusi pemiliknya (pembeli, bukan staf), (7) saklar portal mati berarti nol panggilan model dan nol biaya kanal portal, (8) tiket chat portal tidak masuk statistik komplain. Gerbang ini juga terdaftar di `scripts/run_all_gates.sh`. Tanpa `MONGO_URL`
gerbang ini **dilewati** (mencetak `SKIPPED`, exit 3) dan `run_all_gates.sh` menampilkannya sebagai `SKIP`, bukan lulus:
ekspor `MONGO_URL` sebelum menjalankan semua gerbang.

Tangkapan layar mode simulasi ada di `docs/ai/screens/` (Copilot, persetujuan, Inbox, Pengaturan AI).

**Uji manual live** (hanya setelah kunci diisi): jalankan Tes koneksi, tanya satu pertanyaan stok di Copilot, minta satu aksi
dan cek kartu persetujuan serta entri Audit, lalu kirim satu pesan uji dari nomor sendiri ke nomor resmi dan lihat drafnya
di Inbox. Biarkan semua kategori di Draf sampai akurasi terbukti.

## 13. Agen portal (Tanya Estora)

Asisten AI untuk pembeli di Portal Pembeli (tombol "Tanya Estora"). Ia menjawab tagihan, progres rumah, dokumen, dan status
komplain, dan hanya membaca data pembeli yang sedang login (dipaksa ulang per transaksi/unit, bukan hanya oleh model).

- **Saklar**: Pengaturan AI > "Asisten portal pembeli" (`ai.portal_enabled`). **Default mati.** Saat mati, portal menampilkan
  "Asisten belum tersedia", tidak ada panggilan model dan tidak ada biaya. Mengubahnya meminta alasan (tercatat di Audit).
- **Batas harian**: 30 pesan per pembeli per hari (`ai.portal_daily_limit`, 1-500, hitungan hari WIB). Sisa kuota tampil di
  panel. Pesan "Bicara dengan CS" tetap dihitung agar tiket tidak bisa dibanjiri.
- **Anggaran bersama**: biaya portal masuk anggaran AI bulanan yang sama dengan Copilot dan WhatsApp (kartu Anggaran;
  rincian per kanal web/wa/portal di `GET /api/ai/usage` > `by_channel`, dalam rupiah). Di 100% asisten berhenti menjawab,
  tetapi permintaan bicara dengan CS tetap membuat tiket (tanpa model, tanpa biaya).
- **Serah ke CS (tiket chat)**: pertanyaan biasa atau permintaan bicara dengan staf menjadi tiket untuk sales unit tersebut
  (sales pemilik transaksi). Topik sensitif (diskon/negosiasi harga, janji/komitmen, pembatalan/pengembalian dana) tidak
  dijawab AI dan diteruskan ke Manajer Penjualan, atau owner bila tidak ada manajer; selain pemilah, penahan kata kunci
  (diskon, nego, potongan, refund, batal, uang kembali, janji, jamin) ikut memastikan arah ini. Pembeli menerima nomor tiket dan batas
  balasan **24 jam**; satu tugas SM-09 dan notifikasi staf dibuat. Tiket ini berjenis `pertanyaan_chat` (lencana "Pertanyaan
  dari chat" di Komplain, filter Jenis) dan **tidak dihitung** di statistik/hitungan komplain maupun pengingat SLA komplain.
- **Rumah pembeli**: BAST, masa garansi, dan klaim garansi hanya dari transaksi yang tidak batal. Unit dari transaksi
  batal bisa sudah dijual ke pembeli lain; pembeli lama tetap bisa membaca refund-nya di Pembatalan.
- **Konfirmasi pembeli**: membuat komplain atau mengajukan klaim garansi selalu lewat kartu "Kirim ... ini?" dan baru
  berjalan saat pembeli menekan Kirim (sekali saja, memakai token pembeli sendiri; staf tidak bisa menyetujuinya).
- **Privasi**: pemberitahuan penggunaan AI tampil sekali pada pembukaan pertama (teksnya bisa diubah di kartu pengaturan).
  Pembeli dapat memilih "Berhenti pakai asisten" (dan "Pakai asisten lagi"), serta "Hapus riwayat chat" untuk menghapus semua
  percakapan portalnya. Persetujuan disimpan di `ai_consents` dengan kunci `portal:<id pengguna portal>`.

Sisa pekerjaan tahap 1 yang sudah ditutup bersamaan: biaya riset web (model sonnet + pencarian web dihitung dan
memicu peringatan anggaran), ringkasan percakapan WhatsApp, dan lampiran Copilot diperlakukan sebagai rujukan (tiga lampiran
terakhir diperluas, maksimal 16 MB per permintaan dengan yang terbaru didahulukan; berkas > 8 MB ditolak 413).

Tangkapan layar (mode simulasi, saklar portal dinyalakan): `screens/05-portal-tanya-estora.png`, `05b-portal-ponsel.png`,
`06-portal-konfirmasi.png`, `07-portal-tiket-cs.png`, `08-pengaturan-portal.png`.

## 14. Operasi AI (tahap 2b-2e)

Empat fitur operasi. Semuanya **default mati** dan dinyalakan di **Pengaturan AI > Operasi AI** (`/ai/settings`) atau lewat
`PUT /api/ai/settings`. Semuanya berhenti bila mode AI mati atau anggaran AI bulanan sudah `stop` (100%), dan masuk ke
anggaran AI yang sama dengan Copilot. Di mode simulasi hasilnya bertanda "Mode simulasi" dan berasal dari data contoh.
Jadwal berjalan di zona waktu WIB (Asia/Jakarta) oleh worker AI (`AI_WORKER` tidak `off`).

### 14.1 Briefing pagi dan laporan mingguan
- **Apa**: ringkasan angka penjualan, penagihan, komplain, progres proyek, dan peringatan anggaran, disimpan sebagai
  percakapan Copilot milik penerima dan diberi notifikasi (tautan `/ai?c=<id>`). Laporan mingguan menambah artefak PDF/XLSX
  (disimpan sebagai teks + rujukan artefak, tanpa pasangan tool_use/tool_result sintetis; bila berkas gagal dibuat, narasi
  tetap terkirim). Angka diambil dari sistem, Claude hanya menarasikan; narasi yang terpotong (`max_tokens`) diganti
  ringkasan angka.
- **Kapan**: briefing setiap hari 06.40 WIB; laporan mingguan Senin 07.10 WIB. Tombol manual: `POST /api/ai/briefing/run-now`
  `{kind: "pagi"|"mingguan"}` (izin `ai_copilot.use`, hanya bila fitur jenis itu menyala; satu per jenis per hari, panggilan
  berikutnya mengembalikan percakapan yang sudah ada).
- **Menyalakan**: `briefing_enabled`, `weekly_report_enabled`; penerima = peran di `briefing_roles` (default owner, manajer
  penjualan, manajer keuangan, manajer proyek) yang punya izin Copilot. Manajer proyek kini mendapat `ai_copilot.use` secara
  bawaan (migrasi matriks `2026-11-ai-pm-use`); peran lain tanpa izin itu dilewati.
- **Biaya**: satu panggilan Claude per penerima per jalan (effort low, tanpa alat). Tidak ada biaya di simulasi.
- **Batas**: satu briefing per penerima per jenis per hari. Bagian yang 403 bagi penerima (mis. penagihan tanpa izin
  keuangan) dibuang; fakta dibaca dengan token penerima, bukan token sistem. Percakapan hanya dapat dibuka pemiliknya.

### 14.2 Penjaga anggaran proyek
- **Apa**: aturan deterministik atas angka halaman anggaran: realisasi + komitmen (eksposur, seperti halaman anggaran)
  melebihi RAB (tinggi), eksposur hampir habis padahal progres fisik tertinggal (sedang) — keduanya menampilkan realisasi dan
  komitmen — lonjakan realisasi 7 hari dibanding rata-rata mingguan sejak dokumen pertama item (maks 8 minggu; sedang),
  kategori melebihi RAB (tinggi). Claude hanya menulis
  penjelasan dan saran (gagal = templat). Tampil di **RAB/BoQ > Target & Budget** dan sebagai alat Copilot `peringatan_anggaran`.
- **Kapan**: setiap hari 05.50 WIB. Peringatan berstatus `open` > `ack` ("Tandai ditangani") > `resolved` ("Selesai");
  peringatan open atau ack tidak dibuat ulang; peringatan yang ditutup "Selesai" muncul lagi hanya bila angkanya berubah.
  Tombol ack/selesai hanya tampil bagi pemegang `budget.update`.
- **Menyalakan**: `budget_guard_enabled`; ambang `budget_near_pct` (0,9), `budget_progress_lag_pct` (0,8), `budget_spike_factor` (3).
- **Biaya**: satu panggilan kecil per pemindaian yang menemukan pelanggaran baru.
- **Persetujuan**: penjaga hanya membaca dan menulis `ai_budget_alerts`; tidak pernah mengubah `budget_items` atau RAB.

### 14.3 Cek berkas pra-KPR
- **Apa**: Claude membaca foto/PDF berkas (KTP, KK, NPWP, slip gaji, rekening koran, SK kerja / berkas wiraswasta), memeriksa
  keterbacaan, masa berlaku, kecocokan nama, lalu menyusun daftar kekurangan. Dari profil Lead atau Customer
  (tombol "Cek berkas KPR (AI)") dan dari WhatsApp.
- **Kapan**: sesuai permintaan (unggah staf atau kiriman foto di WA); tidak ada jadwal. Foto WA masuk alur ini hanya bila ada
  sinyal berkas KPR (keterangan/nama berkas seperti "KTP", pesan masuk 24 jam terakhir yang menyebut berkas KPR, izin dokumen
  sedang diminta, atau pemilah menggolongkannya `berkas_kpr`); foto lain lewat pemilah biasa. Kiriman beruntun diperiksa
  sekali (job dari berkas terakhir), dan berkas yang sudah diperiksa tidak diperiksa ulang.
- **Izin**: `ai_copilot.use` + boleh melihat lead/pelanggan itu (`leads.view`/`customers.view` + cakupan lead milik sales).
  Berkas asli (`owner_type: kpr_precheck`) hanya bisa diunduh oleh yang boleh melihat lead/pelanggannya. Anggaran AI `stop`
  -> 409 sebelum berkas disimpan.
- **Menyalakan**: `kpr_precheck_enabled`; daftar berkas wajib `kpr_required_docs`.
- **Batas**: maksimal 10 berkas, total 8 MB, hanya JPG/PNG/WebP/GIF/PDF. Di WA profil selalu "karyawan"; berkas berformat lain
  atau yang melewati batas 8 MB dicatat sebagai masalah per berkas tanpa menggagalkan pemeriksaan.
- **Status**: `lengkap` hanya bila tidak ada berkas wajib yang kurang, tidak ada yang kedaluwarsa/periode terlalu lama
  (`needs_fix`), dan nama konsisten (nama di KK dan surat nikah tidak dibandingkan).
- **Privasi**: NIK dan nomor rekening **disamarkan** (hanya digit terakhir) sebelum disimpan. Berkas dari WhatsApp **hanya
  diproses setelah kontak membalas YA pada permintaan izin dokumen** (opt-in `documents`); tanpa izin AI hanya meminta izin
  dan berkas tidak dikirim ke model. Hasil WA berupa draf untuk staf, bukan balasan otomatis (di mode simulasi berawalan
  "[Draf simulasi, bukan AI sungguhan]"). Foto KTP/KK dari staf dikodekan ulang tanpa EXIF/GPS sebelum disimpan.
- **Label wajib**: setiap hasil memuat "Pemeriksaan awal, bukan keputusan bank". Hasil bukan persetujuan atau penolakan KPR.

### 14.4 Analisis progres dari foto
- **Apa**: Claude menilai foto lapangan: tahap terlihat, rentang progres, temuan mutu/K3. Sumber: log progres fase (foto
  opsional di isian progres pekerjaan kawasan), foto **buku harian lapangan**, dan **bukti foto langkah jadwal unit**. Dua
  sumber terakhir hanya menghasilkan saran (tanpa kartu usulan). Tombol **Analisis AI** pada log berfoto, catatan buku harian
  berfoto, dan item jadwal ber-bukti foto; daftar analisis di halaman Konstruksi.
- **Izin**: izin konstruksi, bukan Copilot: `construction.view` untuk menganalisis/membaca
  (`GET /api/ai/photo-progress/status` menentukan tombol), `construction.update` untuk menyetujui/menolak usulan.
- **Kapan**: manual lewat tombol, dan otomatis harian 18.00 WIB untuk foto baru dari ketiga sumber.
- **Menyalakan**: `photo_progress_enabled`; tombol disembunyikan bila mati.
- **Biaya/batas**: satu panggilan vision per foto; `photo_progress_daily_limit` (default 30 **percobaan** per hari WIB;
  percobaan gagal ikut dihitung dan tidak diulang). Mode AI mati -> tidak ada analisis (409).
- **Persetujuan**: bila fase dicatat manual dan selisih perkiraan dengan progres tercatat >= `photo_progress_gap_points` (15),
  AI membuat **kartu usulan** ubah progres. Fase tidak berubah sebelum penyetuju (izin `construction.update`) menyetujui; satu
  kartu terbuka per fase. Perkiraan baru yang berbeda **menggantikan** kartu lama (ditolak sistem: `rejected` + `superseded`, tidak bisa disetujui
  lagi); kartu di UI selalu memakai aksi nyata dari server (angka, status, pratinjau). Fase yang dihitung otomatis dari jadwal unit hanya diberi saran. Simulasi tidak membuat usulan.

### 14.5 Gate dan tangkapan layar
`scripts/verify_ai.py` kini memeriksa 11 invarian (DB gate unik per proses, aman dijalankan paralel). Tambahan: 9 (WA tanpa
opt-in documents tidak punya precheck), 10 (fase/item anggaran tidak berubah tanpa aksi executed), 11 (briefing hanya milik
penerima dan tanpa bagian 403).
Tangkapan layar (mode simulasi): `screens/09-briefing-pagi.png`, `10-peringatan-anggaran.png`, `11-cek-berkas-kpr.png`,
`12-analisis-foto.png`, `13-pengaturan-operasi.png`.

### Catatan teknis: alat `strict` (hasil uji live 29 Nov 2026)
API Claude membatasi alat bertanda `strict` (maks 20 alat, maks 24 parameter opsional, dan ukuran grammar gabungan).
Estora hanya menandai `strict` alat yang menulis/meneruskan (usulan aksi & serah ke CS); alat baca dan laporan dikirim
tanpa `strict`, tetapi masukannya tetap divalidasi terhadap skema yang sama sebelum dijalankan.

## 15. Suara

Estora AI bisa mendengar. Teks hasil suara **tidak pernah terkirim otomatis**.

### 15.1 Apa yang dilakukan
- **Mikrofon** di Copilot (staf) dan "Tanya Estora" (pembeli). Ketuk, bicara, ketuk Selesai. Suara diubah jadi teks lalu
  ditambahkan ke kotak ketik. Pengguna membaca dan menekan kirim sendiri.
- **Pesan suara WhatsApp** diubah jadi teks untuk agen penjualan. Transkrip tersimpan di pesan dan tampil di Inbox dengan
  label "Transkrip otomatis · bisa keliru".
- **Bacakan**: tombol di bawah jawaban AI untuk membacakan jawaban dengan suara perangkat. Tombol ini tidak butuh kunci,
  tidak berbiaya, dan hanya tampil bila perangkat punya suara Bahasa Indonesia.

### 15.2 Cara memasang
1. Buka **Pengaturan AI > kartu Suara** (izin `ai_settings: manage`).
2. Pilih penyedia: OpenAI (model bawaan `gpt-transcribe`) atau Groq (`whisper-large-v3-turbo`). Mengganti penyedia
   mengganti model ke bawaan penyedia itu.
3. Simpan kunci API penyedia (**Simpan kunci**). Kunci disimpan terenkripsi per perusahaan, hanya 4 karakter terakhir yang
   tampil, dan tidak dicatat di log atau audit. Menyimpan kunci **juga memilih penyedianya** (`ai.stt_provider`). Bila model
   masih model bawaan penyedia lain, model ikut diganti ke bawaan penyedia ini; model kustom dibiarkan. Perubahan lain di
   kartu (saklar, model, batas) perlu tombol **Simpan** dulu, karena kartu dimuat ulang setelah kunci tersimpan.
4. Tekan **Uji**. Uji memanggil daftar model penyedia, jadi tidak ada biaya transkripsi.
5. Nyalakan saklar **Suara** (`ai.voice_enabled`).

Suara **live** hanya bila ketiganya terpenuhi: saklar hidup, mode AI **Live**, dan kunci tersimpan untuk penyedia yang
dipilih. Selain itu mikrofon Copilot tampil nonaktif dengan keterangan, mikrofon portal tersembunyi, dan pesan suara
WhatsApp diperlakukan seperti sebelumnya. Tidak ada transkrip contoh di mode simulasi.

Kunci terikat pada penyedianya. Bila penyedia diganti (lalu **Simpan**) tanpa menyimpan kunci baru, suara tidak live dan
kartu memberi peringatan. `PUT /api/ai/settings` menolak penyedia selain `openai` dan `groq` (400). Bila penyedia menolak
kunci, galat terakhir (`last_error`) tampil di kartu. Suara tidak dimatikan otomatis; simpan kunci baru untuk menghapus
galat itu.

### 15.3 Biaya dan batas
- Tarif per transkripsi: `gpt-transcribe` USD 0,0045 per menit (sekitar Rp72 dengan kurs bawaan Rp16.000). `whisper-large-v3-turbo` USD 0,04 per jam, minimum
  tagih 10 detik. Model yang tidak dikenal memakai tarif termahal.
- Biaya dicatat di `ai_usage` (`context.kind = "stt"`), jadi masuk **anggaran AI bulanan** yang sama. Peringatan di 80%,
  dan transkripsi berhenti saat anggaran habis (`stop`). Rekaman hening tetap ditagih penyedia dan tetap dicatat.
- Detik yang ditagih memakai durasi dari penyedia. Bila penyedia tidak memberi durasi, dipakai durasi berkas ogg, lalu
  **perkiraan sisi tinggi** dari ukuran berkas: nilai terbesar antara durasi dari browser dan ukuran / 4000 byte per detik.
  Perekam meminta 32 kbps (sekitar 4 KB per detik). Browser yang mengabaikan permintaan itu bisa tercatat lebih mahal dari
  sebenarnya, tetapi tidak pernah lebih murah.
- Batas durasi tidak hanya percaya pada durasi dari browser: tanpa durasi ogg, yang dipakai adalah nilai terbesar antara
  durasi dari browser dan ukuran / 24000 byte per detik. Berkas besar yang mengaku pendek ditolak (413).
- Jatah harian dihitung dengan reservasi: setiap rekaman memesan satu jatah di `ai_usage` (`reserved: true`, biaya 0)
  sebelum memanggil penyedia. Reservasi yang gagal dihapus; yang berhasil menjadi catatan biaya. Permintaan bersamaan
  tidak bisa melewati batas.
- Batas: `ai.voice_daily_limit` 30 per orang per hari (staf dan pembeli, WIB); `ai.voice_wa_daily_limit` 10 per kontak
  WhatsApp per hari; `ai.voice_max_seconds` 60 detik untuk mikrofon (perekam berhenti sendiri);
  `ai.voice_wa_max_seconds` 300 detik untuk pesan suara WhatsApp. Berkas maksimal 10 MB.
- Di atas batas, pesan suara WhatsApp diperlakukan seperti sebelum fitur ini ada.

### 15.4 Batasan
- **Gateway WhatsApp tidak resmi tidak didukung.** Hanya pesan suara yang berkasnya tersimpan (Cloud API dan Coexistence
  mode live) yang ditranskripsi.
- **Balasan atas pesan suara selalu draf** dengan flag `dari_pesan_suara`, walau kategorinya Otomatis. Staf yang mengirim.
- **Verifikasi identitas tetap harus diketik.** Transkrip tidak pernah dipakai sebagai jawaban verifikasi. Bila kontak
  sedang diminta jawaban verifikasi lalu mengirim pesan suara yang berisi jawaban 4 digit (minimal 4 angka berurutan, boleh
  dipisah spasi, titik, koma, atau strip, atau minimal 4 kata angka berturut-turut seperti "satu dua tiga empat"),
  transkrip itu **tidak dikirim ke pemilah maupun model**. Draf templat meminta kontak mengetik jawabannya, maksimal satu per percakapan
  per 30 menit; di dalam jendela itu hanya label "Butuh sales" yang dipasang. Pesan suara lain saat verifikasi tertunda
  diproses seperti biasa (draf dengan flag `dari_pesan_suara`), dan permintaan verifikasi tetap menunggu.
- **Kata STOP yang diucapkan tidak dihitung.** STOP harus diketik.
- Bila transkripsi tidak bisa atau gagal, pesan suara jatuh ke perilaku lama ("Butuh sales · pesan suara", draf meminta
  kontak menulis). Galat dicatat di `media.transcript_error` (termasuk `file_unreadable` bila berkas tidak bisa dibaca).
  Bila suara tidak live, berkas pesan suara tidak dibaca sama sekali.

### 15.5 Privasi
- Rekaman mikrofon tidak disimpan di server. Rekaman diteruskan ke penyedia suara lalu dibuang.
- Pesan suara WhatsApp tetap tersimpan seperti sebelumnya. Transkripnya ditambahkan di pesan itu.
- Isi transkrip tidak dicatat di log.
- Teks pemberitahuan bawaan WhatsApp dan portal kini memuat kalimat: "Pesan suara diubah menjadi teks secara otomatis oleh
  penyedia layanan suara." Perusahaan yang sudah mengganti teks pemberitahuannya harus menambahkan kalimat itu sendiri.
- Kartu Privasi menyebut penyedia suara yang aktif. Tinjau juga kebijakan privasi perusahaan.

### 15.6 Uji manual sekali dengan kunci sungguhan
Dilakukan saat pemasangan, bukan di CI. Catat hasilnya di bawah ini. Rancangan lengkap:
`docs/superpowers/specs/2026-12-20-estora-ai-suara-design.md`.
- Rekaman mikrofon dari Chrome (webm), dari Safari iPhone (mp4), dan satu pesan suara WhatsApp (ogg/opus), masing-masing
  ke OpenAI dan ke Groq.
- Periksa: teks masuk ke kotak ketik tanpa terkirim, istilah seperti KPR, IPL, BAST dikenali, dan biaya muncul di `ai_usage`
  sesuai tarif di atas.
- Ukuran berkas jujur per browser: rekam 30 detik di Chrome, Safari iPhone, dan Firefox, lalu catat ukuran berkas
  (harapan sekitar 4 KB per detik dengan 32 kbps). Rekaman 60 detik tidak boleh ditolak sebagai terlalu panjang.
- Apakah jawaban JSON OpenAI (`gpt-transcribe`) memuat durasi (`usage.seconds`). Bila tidak, biaya memakai
  perkiraan sisi tinggi di 15.3.
- Satu uji OpenAI dan satu uji Groq dengan 20 nama proyek di prompt (prompt kosakata terpanjang): transkripsi tetap
  berhasil. Batas panjang prompt `gpt-transcribe` tidak disebut di dokumentasi resmi; prompt kita maksimal 800 karakter.
- Chrome desktop: **Bacakan** pada jawaban panjang. Suara jaringan Chrome diketahui berhenti setelah sekitar 15 detik;
  catat apakah itu terjadi.

| Tanggal | Penyedia | Sumber | Hasil | Biaya |
|---|---|---|---|---|
| (belum dicatat) | | | | |

### 15.7 Risiko
Rincian risiko dan keputusan ada di rancangan: `docs/superpowers/specs/2026-12-20-estora-ai-suara-design.md`.
- **Format ogg WhatsApp** belum diuji dengan kunci sungguhan. Bila penyedia menolaknya, pesan suara jatuh ke perilaku lama
  dan galat tercatat di `media.transcript_error`. Perbaikan (mis. konversi format) jadi pekerjaan lanjutan.
- **Model lama dihentikan.** OpenAI mematikan `gpt-4o-mini-transcribe`, `gpt-4o-transcribe`, dan `whisper-1` pada
  26 Februari 2027 (<https://developers.openai.com/api/docs/deprecations>). Bawaan kita `gpt-transcribe`, dan perusahaan
  yang terlanjur menyimpan model lama otomatis dibaca sebagai `gpt-transcribe` (`RETIRED_STT_MODELS` di
  `backend/ai/settings_defs.py`).
- **Mengganti ke model OpenAI lain** belum tentu cukup lewat setting. `gpt-transcribe` memakai field `languages`,
  sedangkan model lain memakai `language` (`backend/ai/stt.py`). Tarif model baru perlu entri di `backend/ai/budget.py`;
  tanpa entri, dipakai tarif termahal.
