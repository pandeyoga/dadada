# Video Launch Estora — Alur dan Naskah (Developer dan Penghuni)

Status: **revisi 6** (15 Des 2026). Kedua video selesai dirender utuh, masing-masing satu berkas MP4 (1920×1080, 30 fps):
- Video 1 (Developer): 2 menit 25 detik.
- Video 2 (Penghuni): 2 menit 44,5 detik.

Perubahan dari revisi 5:
- Video 2 dibangun dengan gaya dan komponen Video 1, tetapi memakai **palet hijau** aplikasi penghuni. Lihat bagian 3, "Arah visual".
- Isi dan waktu bagian 3 disesuaikan dengan video jadi. Teks di layar yang berbeda dari naskah revisi 5 ditandai di tiap bab.
- Bab 05 mendapat beat keempat, **"Mitra kawasan"**: layar pengelola "Mitra layanan dan pasar" (K07) dan lencana "Mitra dikurasi pengelola kawasan".
- Penutup Video 2 tidak memakai tombol. Ajakannya berupa kalimat "Tanyakan Estora di perumahan pilihan Anda."
- Bagian 4 mencatat semua yang ditutup, diganti, atau dibuat ulang di Video 2.
- Semua teks di layar Video 2 diperiksa kontrasnya. Rasio terendah 4,7:1 (batas 4,5:1).

Perubahan dari revisi 4:
- Bab 02–06 dan penutup dibangun dengan gaya yang sama dengan bab 01.
- Bab 06 diberi kartu judul baru: kicker **"Purnajual"**, judul **"Serah terima, bukan akhir."** Developer menyerahkan kunci kepada keluarga pembeli.
- Isi bab 06 dan layar yang dipakai disesuaikan. Lihat bagian 2.7.
- Kamera di kartu judul berhenti sedikit lebih jauh, agar judul tidak terpotong di tepi kiri.
- Jendela lama memudar sebelum teks bab berikutnya muncul. Teks putih tidak pernah berada di atas layar putih.
- Semua teks di layar diperiksa kontrasnya. Rasio terendah 4,9:1 (batas 4,5:1).

Perubahan dari revisi 3:
- Lantai grid dihapus dari semua adegan. Ruang biru kini memakai berkas cahaya lembut, kabut, dan partikel.
- Perkenalan menampilkan ilustrasi kawasan: rumah, pohon, developer, sales, dan keluarga penghuni.
- Kartu judul bab 01 ditemani karakter sales. Notifikasi lead muncul dari ponselnya.
- Transisi dibuat lebih halus:
  - kilau putih lembut menggantikan lingkaran biru es;
  - chip bab membesar dan menjadi jendela ke bab 01, tanpa jeda layar biru datar;
  - perpindahan antar layar dipercepat dan diperlambat secara lembut;
  - blur gerak dari 4 sub-frame per frame di bagian yang bergerak cepat.

Perubahan dari revisi 2:
- Video 1 (Developer) memakai palet biru sistem dan ruang 3D yang lebih imersif. Lihat bagian 2, "Arah visual".
- Layar sistem tampil sebagai jendela aplikasi melayang, bukan mockup laptop.
- Bagian 4 mencatat teks contoh dan label demo yang ditutup.

Perubahan dari draf 1:
- Setiap bagian dibuat lebih panjang, 18–30 detik per bab. Draf 1 hanya 6–12 detik.
- Video Penghuni kini punya bab tersendiri untuk **keamanan**, **pasar warga dan jasa rumah**, dan **komunitas**. Isinya mengikuti alur yang sudah dirancang di prototipe, bukan hanya layar pertama.

Gaya mengikuti klip uji 15 detik yang sudah disetujui, dengan acuan video Numtera:
- animasi antarmuka dengan teks besar dan fokus kabur;
- kartu UI terangkat keluar dari layar;
- layar asli Estora. Rumah dan orang tampil sebagai ilustrasi datar, bukan model 3D.

## 1. Ringkasan

| | Video 1: Developer | Video 2: Penghuni |
|---|---|---|
| Penonton | Pemilik dan direksi developer perumahan | Pembeli rumah dan warga kawasan |
| Pesan inti | Satu sistem dari lead pertama sampai serah terima, dan hubungan dengan pembeli tidak putus setelahnya | Satu aplikasi dari booking sampai hidup sehari-hari di kawasan |
| Durasi | 2 menit 25 detik | 2 menit 44,5 detik |
| Jumlah bab | 6 bab fitur | 6 bab fitur |
| Ajakan | Jadwalkan demo (kontak menyusul) | Tanyakan Estora di perumahan pilihan Anda |

Pola tiap bab, agar penonton sempat membaca dan melihat:
1. **Kartu judul bab** (2–3 detik): kicker dan judul besar.
2. **Alur di layar** (12–22 detik): dua sampai empat langkah nyata dari aplikasi, dengan kartu UI terangkat dan status yang berubah. Contohnya keranjang bertambah lalu lunas, atau SOS diterima satpam.
3. **Kalimat manfaat** (2–3 detik) sebelum pindah bab.

Karena tiap bab berdiri sendiri, bab itu bisa dipotong menjadi **klip media sosial 20–30 detik** tanpa diedit ulang.

Asumsi (bisa diubah):
- **Tanpa voice-over.** Naskah di bawah adalah **teks di layar**, ditambah musik.
- **Format 16:9, 1920×1080, 30 fps.** Versi 9:16 dibuat setelah master disetujui.
- **Musik dan efek suara disediakan pemilik**, atau ditambahkan di editor. Bila berkas lagu dikirim, potongan adegan saya selaraskan dengan ketukannya.
- **Semua nama, angka, dan foto adalah data contoh** dari prototipe dan demo.

Istilah di tabel:
- **Kicker**: label kecil di atas judul.
- **Judul**: teks besar.
- **Sub**: satu kalimat penjelas.
- Teks dalam **tanda kutip tebal** adalah teks yang tampil di layar.

---

## 2. Video 1 — Estora untuk Developer (± 2:25)

**Arah visual.** Video ini mengikuti warna sistem developer yang biru, bukan hijau mint klip uji.
- **Palet:**
  - Biru sistem `#066784`, sama dengan warna utama aplikasi.
  - Biru langit `#18A9EB` dan biru es `#7DD3FC` untuk cahaya dan garis.
  - Navy `#030E1C`–`#0A2E52` untuk ruang gelap.
  - Tinta `#0B2540` untuk teks di latar terang.
  - Hijau `#209F59` hanya ada di logo.
- **Ruang imersif.** Bab fitur berlangsung di ruang biru gelap, dengan berkas cahaya lembut, kabut, dan partikel berkedalaman. Tanpa grid.
  - Kamera terbang menembus judul bab, lalu berpindah antar layar dengan gerak yang dipercepat dan diperlambat halus, ditambah blur gerak.
  - Layar sistem tampil sebagai **jendela aplikasi melayang** yang miring dalam 3D.
  - Bagian UI **terangkat berlapis**: kartu angka, tab tahap, dan baris lead naik ke arah kamera, lalu kembali ke tempatnya.
  - Perkenalan memakai latar biru es yang terang. Chip bab yang terpilih membesar dan menjadi jendela ke bab itu.
- **Ilustrasi.** Rumah isometrik, pohon, dan orang digambar datar (SVG) dengan palet yang sama.
  - Rumah: genteng bergaris, kusen jendela dengan pantulan kaca, panel kayu, teras dengan kanopi, lampu dinding, semak, pagar rendah, dan jalan setapak.
  - Pohon ketapang kencana bertingkat yang khas perumahan, ditambah pohon bulat.
  - Tokoh berwajah sederhana: developer dengan helm dan rompi proyek, sales berblazer dan berlanyard dengan tablet atau ponsel, serta keluarga penghuni (ayah, anak, ibu berhijab).
  - Dipakai untuk mengisi adegan yang tidak menampilkan layar sistem.
- **Kontras teks.** Setiap teks di layar minimal **4,5:1** terhadap latar di belakangnya (WCAG AA).
  - Teks putih hanya di atas navy, ditambah lapisan gelap di sisi kiri tempat teks.
  - Teks tinta hanya di atas biru es.
  - Gradasi "Kenalkan" dibatasi ke biru tua. Ujung biru langit dibuang karena hanya mencapai 2,4:1 di latar es.
  - Diperiksa dengan skrip yang mengukur piksel teks terhadap latar pada frame hasil render. Hasil draf 0:00–0:42 revisi 4: terendah 6,0:1.

### 2.0 Pembuka: kacau (00:00–00:10)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:00–00:08 | Kartu muncul bertumpuk dan bergerak:<br>• badge "48 lead belum di-follow up";<br>• grup WA "Mandor Blok A — 37 foto";<br>• `data_lead_pameran_FINAL_v3.xlsx`;<br>• `RAB_struktur_rev5.xlsx` dengan sel `#REF!`;<br>• chat "Pak, berkas KPR saya kurang apa?";<br>• chat "Rumah saya sudah sampai mana?";<br>• tagihan subkon jatuh tempo;<br>• "12 panggilan tak terjawab". | Bergantian: **"Lead di lima kanal."** → **"Progres di grup WhatsApp."** → **"Anggaran di file Excel ke-7."** |
| 00:08–00:10 | Semua kartu tersedot ke tengah | **"Semuanya terpisah."** |

### 2.1 Perkenalan (00:10–00:16)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:10–00:16 | Kilau putih lembut membuka adegan biru es. Rumah digambar dengan garis cahaya, lalu terisi warna dan lampu jendelanya menyala. Dua rumah tetangga dan pohon muncul, lalu developer, sales, dan keluarga penghuni. "Kenalkan" muncul huruf demi huruf, lalu logo, lalu chip bab berderet (Penjualan · Stok · KPR · Pembangunan · AI · Purnajual). Chip 01 menyala, lalu membesar menjadi jendela ke bab Penjualan | **"Kenalkan"** → logo → **"Satu sistem untuk developer perumahan. Dari lead pertama sampai serah terima kunci."** |

### 2.2 Bab Penjualan (00:16–00:42, 26 detik)

Layar: H04, H07, I03, H06, H13.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:16–00:21 | Kamera masuk lewat chip 01. Kartu judul di kiri. Di kanan, sales memegang ponsel, dan tiga notifikasi lead (Meta Ads, Walk-in, WhatsApp) muncul dari ponselnya | Kicker **"Penjualan"** · Judul **"Tidak ada lead yang terlewat."** |
| 00:21–00:28 | Jendela pipeline lead terbang masuk dan melayang di ruang biru. Chip sumber (Meta Ads, Google Ads, Walk-in, Pameran, WhatsApp, Website) melayang masuk ke pipeline, dan Total Lead naik dari 42 ke 48. Kartu angka, tab tahap, dan satu baris lead terangkat berlapis. Tahap baris itu berganti dari *Nurturing* ke *Booking*, dan angka tab Booking bertambah | **"Lead dari iklan, pameran, dan walk-in masuk ke satu pipeline."** |
| 00:28–00:35 | Pindah ke inbox WhatsApp. Pesan masuk: "Halo, saya tertarik unit Tipe 45…". Kartu "Draf balasan AI" terangkat ke arah kamera, tombol "Kirim" ditekan, gelembung terkirim | **"AI menyiapkan draf balasan. Tim Anda yang menekan kirim."** |
| 00:35–00:40 | Kartu agenda "Survei lokasi · Sabtu 10.00" jatuh ke tanggal 19 Desember. Kartu atribusi menumbuhkan batang booking per sumber iklan | **"Dari chat pertama sampai survei, semuanya tercatat."** · Sub **"Termasuk iklan mana yang menghasilkan booking."** |
| 00:40–00:42 | Kamera mundur. Pipeline, inbox, dan kartu survei tersambung garis cahaya | **"Satu alur penjualan, dari iklan sampai survei."** |

### 2.3 Bab Stok unit dan jaringan agen (00:42–01:02, 20 detik)

Layar: H19, P03, M03.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:42–00:45 | Kartu judul | Kicker **"Stok unit"** · Judul **"Unit ready, terlihat saat itu juga."** |
| 00:45–00:52 | Site plan diperbesar perlahan. Kavling "Tersedia" menyala satu per satu dan penghitung naik ke 15. Kavling A-04 berubah warna menjadi "Dipesan", dan penghitung turun ke **14 tersedia** | **"Satu site plan untuk tim marketing, pembeli, dan agen."** |
| 00:52–00:57 | Ponsel pembeli masuk dari kanan dengan peta kavling yang sama dan tanda "Milik Anda" | **"Pembeli melihat unitnya sendiri."** |
| 00:57–01:02 | Ponsel agen: katalog unit tersedia. Tautan beratribusi dan simulasi KPR dibagikan ke WhatsApp. Di papan "Rujukan saya", kartu pembeli bergerak dari "Calon" ke "Booking" | **"Agen membagikan unit ready dengan tautan yang tercatat atas namanya."** |

### 2.4 Bab KPR dan pembayaran (01:02–01:20, 18 detik)

Layar: I12, P04, H23. P06 tidak dipakai karena menampilkan nama bank.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:02–01:05 | Kartu judul | Kicker **"KPR"** · Judul **"Berkas KPR lengkap sebelum ke bank."** |
| 01:05–01:12 | Jendela "Cek berkas KPR": daftar dokumen dicentang satu per satu (KTP ✓, KK ✓), lalu "NPWP · kurang" dan "Slip gaji · kurang" menyala merah | **"AI membaca foto dokumen dan menandai yang masih kurang."** |
| 01:12–01:20 | Ponsel pembeli (jadwal cicilan uang muka) dan kartu piutang tim keuangan berdampingan. Pembeli menekan "Bayar" untuk uang muka 3. Seberkas cahaya membawa pembayaran ke kartu keuangan, dan baris yang sama berubah menjadi **Lunas** di kedua sisi | **"Pembeli dan tim keuangan melihat jadwal cicilan yang sama."** · Sub **"Satu pembayaran, tercatat di kedua sisi."** |

### 2.5 Bab Pembangunan (01:20–01:44, 24 detik)

Layar: H16, I13, I11, P02.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:20–01:23 | Kartu judul | Kicker **"Pembangunan"** · Judul **"Progres dan anggaran, tanpa menunggu laporan akhir bulan."** |
| 01:23–01:30 | Papan unit: baris unit A-01 menyala dengan deviasi "−33 %". Garis kurva-S rencana dan realisasi tergambar | **"Deviasi jadwal terlihat per unit."** |
| 01:30–01:35 | Kartu foto lapangan terangkat dengan label analisis "Perkiraan progres 45–55 %" | **"AI membaca foto lapangan dan memperkirakan progres."** |
| 01:35–01:40 | Kartu peringatan anggaran meluncur masuk: "Struktur: realisasi 114,8 % dari RAB" | **"Anggaran meleset? Anda tahu lebih dulu."** |
| 01:40–01:44 | Ponsel pembeli (P02): kartu "Tahap Bangun 72 %" dan foto terangkat | **"Pembeli melihat progresnya sendiri. Telepon 'sudah sampai mana?' berkurang."** |

### 2.6 Bab Estora AI (01:44–02:02, 18 detik)

Layar: I10. Kartu briefing, laporan, dan persetujuan dibuat ulang di depan jendela Copilot.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:44–01:47 | Kartu judul | Kicker **"Estora AI"** · Judul **"Setiap pagi, ringkasan proyek sudah siap."** |
| 01:47–01:53 | Kartu "Briefing pagi" tampil baris demi baris seperti diketik: penjualan, komplain melewati SLA, progres dan deviasi, peringatan anggaran | **"Penjualan, komplain, progres, dan anggaran dalam satu ringkasan."** |
| 01:53–01:58 | Copilot: pertanyaan "Buat laporan funnel penjualan bulan ini" diketik, panel laporan dengan grafik bergeser masuk, tombol "Unduh PDF" berdenyut | **"Tanya dengan bahasa sehari-hari. Laporan langsung jadi."** |
| 01:58–02:02 | Kartu persetujuan: AI mengusulkan tindakan dan menunggu tombol "Setujui" | **"AI tidak bertindak tanpa persetujuan Anda."** |

### 2.7 Bab Purnajual (02:02–02:16, 14 detik)

Layar: T01, W01, H27, H01, K01, M02.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 02:02–02:05 | Kartu judul. Developer menyerahkan kunci kepada ayah, lalu sang ayah mengangkat kunci bersama ibu dan anak | Kicker **"06 · Purnajual"** · Judul **"Serah terima, bukan akhir."** |
| 02:05–02:10 | Ponsel penghuni: "Selamat datang di rumah baru", lalu beranda. Jari menekan "Lapor rusak". Kartu laporan "Keran dapur bocor · Rina Ayu · C-12" terbang ke antrean Komplain & CS. Baris baru masuk di urutan teratas, Total Komplain naik dari 3 ke 4, Terbuka dari 1 ke 2 | **"Setelah kunci diserahkan, hubungan Anda dengan pembeli tidak berhenti."** |
| 02:10–02:16 | Kamera mundur. Empat layar (Developer, Penghuni, Pengelola, Mitra) tersusun mengelilingi logo Estora dan tersambung garis cahaya | **"Satu ekosistem: developer, penghuni, pengelola, dan mitra."** |

"Tanya Estora" (I05) tidak dipakai, supaya bab 14 detik ini tetap fokus pada satu alur.

### 2.8 Penutup (02:16–02:25)

Kilau putih membuka adegan biru es. Kawasan ilustrasi muncul bersama tim developer dan keluarga penghuni; sang ayah mengangkat kunci. Lalu logo, **"a better way to live"**, dan tombol **"Jadwalkan demo Estora"**. Video berakhir dengan pudar ke putih.

Kontak (situs atau WhatsApp) belum dicantumkan karena masih menunggu pemilik. Baris kontak bisa ditambahkan di bawah tombol tanpa mengubah adegan lain.

---

## 3. Video 2 — Estora untuk Penghuni (2:44,5)

Urutan bab mengikuti perjalanan warga:
1. menunggu rumah;
2. pindah;
3. merasa aman;
4. mengurus rumah;
5. berbelanja dan memakai jasa tetangga;
6. menjadi bagian dari komunitas.

Video ditutup dengan bab paling hangat (komunitas) supaya mengalir ke "a better way to live".

**Arah visual.** Komponen dan gerak sama dengan Video 1. Warnanya mengikuti aplikasi penghuni yang hijau.
- **Palet:**
  - Hijau sistem `#006E5A`, sama dengan warna utama aplikasi penghuni.
  - Hijau muda `#2FBF8A` dan hijau es `#8EF0C4` untuk cahaya dan garis.
  - Hijau gelap `#072D2A`–`#041E1D` untuk ruang gelap.
  - Tinta `#00353B` untuk teks di latar terang.
- **Ruang imersif** sama dengan Video 1: berkas cahaya lembut, kabut, dan partikel, tanpa grid. Layar aplikasi tampil di **ponsel melayang** yang miring dalam 3D. Layar pengelola (K07) tampil sebagai jendela.
- **Ilustrasi.** Rumah, pohon, dan tokoh sama dengan Video 1, ditambah:
  - satpam kawasan berseragam dengan ponsel;
  - tetangga berhijab hijau;
  - lapak pasar warga isometrik dengan tenda bergaris, papan "Pasar warga", nasi kuning, kotak brownies, kopi botol, dan keranjang cabai.
- **Kontras teks.** Sama dengan Video 1: minimal 4,5:1. Judul bab diberi bayangan gelap tipis agar tetap terbaca di atas cahaya figur. Hasil ukur Video 2: terendah 4,7:1.
- **Label "Visi Estora · segera hadir"** tampil setiap kali fitur perangkat diangkat ke depan: langkah kunci pintu dan kamera (bab 02), kartu "Rumah aman" yang memuat status pintu dan kamera (bab 02), kunci pintu (bab 03), dan kamera kawasan (bab 03).

### 3.0 Pembuka: kacau (00:00–00:10)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:00–00:08 | Kamera terbang menembus ruang penuh kartu:<br>• chat ke Marketing Estora "Rumah saya sudah sampai mana?" (belum dibalas, 3 hari);<br>• ke Admin Keuangan "Uang muka 3 dari 5: transfer ke rekening mana?";<br>• grup warga "Air mati lagi?", "Ada yang tahu tukang AC dekat sini?", "Siapa yang jual nasi kuning pagi-pagi?";<br>• kurir "Bu, paketnya dititip di mana?";<br>• ke pengelola "Atap bocor, sudah lapor 2 minggu.";<br>• satpam "Pak, ada tamu di depan. Atas nama siapa?";<br>• kwitansi IPL tulisan tangan, tagihan IPL "Bayar tunai di kantor pengelola";<br>• badge "128 pesan di Grup Warga Blok C", "4 panggilan tak terjawab", "12 foto progres tanpa keterangan", "5 pengumuman, mana yang terbaru?". | **"Menunggu kabar rumah."** → **"Bingung bayar ke mana."** → **"Lapor, lalu menunggu lagi."** |
| 00:08–00:10 | Kartu tersedot ke pusaran, lalu kilau putih | **"Seharusnya punya rumah tidak serepot ini."** |

### 3.1 Perkenalan (00:10–00:16)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:10–00:16 | Kilau membuka adegan hijau es. Rumah digambar dengan garis cahaya lalu terisi warna. Dua rumah tetangga, pohon, dan warga muncul. "Kenalkan" muncul huruf demi huruf, lalu logo. Chip bab berderet: Progres · Serah terima · Keamanan · Urusan rumah · Pasar & jasa · Komunitas. Chip 01 menyala, lalu membesar menjadi jendela ke bab 01 | **"Kenalkan"** → logo → **"Satu aplikasi untuk rumah Anda."** · **"Dari booking sampai tinggal di dalamnya."** |

### 3.2 Bab 01 · Saat rumah dibangun (00:16–00:40, 24 detik)

Layar: P01, P02, P04, P05, kartu simulasi KPR.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:16–00:20 | Kartu judul. Ibu pembeli dan anaknya berdiri di samping rumah yang menggambar dirinya sendiri. Pil "Tahap Bangun" naik sampai 72 % | Kicker **"01 · Saat rumah dibangun"** · Judul **"Lihat rumah Anda tumbuh, setiap minggu."** |
| 00:20–00:25 | Kartu "Perjalanan rumah Anda" terangkat. Booking ✓ dan Cek kredit ✓ menyala, titik "Bangun" berdenyut | Kicker **"Perjalanan rumah"** · **"Setiap tahap terlihat, dari booking sampai serah terima."** |
| 00:26–00:31 | Kartu progres 72 % dan foto terbaru "Pintu, jendela, dan listrik" terangkat | Kicker **"Foto progres"** · **"Foto lapangan dan persentase bangun langsung di ponsel."** |
| 00:32–00:40 | Jadwal cicilan: "Uang muka 3 dari 5" dibayar lewat virtual account. Baris berubah **Lunas**, kuitansi "Pembayaran berhasil · Rp1.000.000" muncul. Kartu "Simulasi KPR · C-12 · Rp1.062.500/bulan × 20 tahun" dengan status "Menunggu rumah siap" menyusul | Kicker **"Cicilan dan KPR"** · **"Cicilan uang muka dan status KPR, jelas tanpa bertanya."** |

### 3.3 Bab 02 · Serah terima (00:40–00:54, 14 detik)

Layar: T01, langkah hubungkan perangkat, keluarga, kontak darurat, W01.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:40–00:44 | Kartu judul. Keluarga menerima kunci di depan rumah yang lampunya menyala; sang ayah mengangkat kunci | Kicker **"02 · Serah terima"** · Judul **"Kunci diserahkan. Aplikasinya ikut pindah rumah."** |
| 00:44–00:51 | "Selamat datang di rumah baru", lalu tiga langkah:<br>1. "Menghubungkan…" → kunci pintu dan kamera terhubung (berlabel **"Visi Estora · segera hadir"**);<br>2. undang keluarga (Dimas Pratama, suami; Alya Pratama, anak);<br>3. kontak darurat. | Kicker **"Siap huni"** · **"Hubungkan rumah, undang keluarga, isi kontak darurat. Sekali jalan."** |
| 00:52–00:54 | Beranda pembeli tersapu menjadi beranda warga. Kartu **"Rumah aman"** terangkat, dengan label **"Visi Estora · segera hadir"** | Kicker **"Beranda warga"** · **"Beranda pembeli berganti menjadi beranda warga."** (baru; naskah revisi 5 tanpa teks) |

### 3.4 Bab 03 · Keamanan (00:54–01:24, 30 detik)

Layar: W03, W07, S03, W27, W08, S02, W05.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:54–00:58 | Kartu judul. Warga dan satpam kawasan di depan rumah; pil "Rumah aman" | Kicker **"03 · Keamanan"** · Judul **"Rumah dan kawasan, terjaga dari genggaman."** |
| 00:58–01:04 | **Pintu.** "Geser untuk buka", status "Terkunci" menjadi "Terbuka". Kartu kode sementara "Bu Siti · ART · PIN 4821 · sampai 25 Des 2026" terangkat, dengan tombol WhatsApp dan Cabut | Kicker **"Kunci pintu"** · **"Kode sementara untuk ART atau tukang. Bisa dicabut kapan saja."** · label **"Visi Estora · segera hadir"** |
| 01:05–01:11 | **Tamu.** QR undangan tamu terangkat. Ponsel satpam masuk di sebelahnya: garis pindai menyapu, lalu **"Tamu valid"**. Di ponsel warga muncul notifikasi "Tamu Sari Lestari sudah masuk" | Kicker **"Tamu"** · **"Tamu cukup tunjukkan QR. Satpam memeriksa, Anda langsung diberi tahu."** |
| 01:12–01:20 | **SOS.** Tombol SOS ditahan, cincin 3 detik terisi. Pilih "Kemalingan", kirim. Ponsel satpam berubah merah ("DARURAT · Kemalingan · Blok C-12"), "Terima & menuju" ditekan. Ponsel warga: "Pak Joko menuju rumah Anda" | Kicker **"Tombol darurat"** · **"Tahan 3 detik. Satpam dan keluarga langsung tahu."** |
| 01:20–01:24 | **Kawasan.** "Keamanan kawasan · 6 kamera aktif". Grid kamera berlabel LIVE dan "Simulasi" terangkat, lalu daftar satpam bertugas | Kicker **"Kamera kawasan"** · **"Kamera kawasan dan satpam bertugas, terlihat dari rumah."** · label **"Visi Estora · segera hadir"** |

### 3.5 Bab 04 · Urusan rumah (01:24–01:46, 22 detik)

Layar: W10, W12, W21, W22.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:24–01:28 | Kartu judul. Ayah dengan ponsel dan anaknya; pil "IPL Desember · Lunas" | Kicker **"04 · Urusan rumah"** · Judul **"Iuran, laporan, dan garansi tanpa antre ke kantor pengelola."** |
| 01:28–01:35 | "IPL Desember · Rp150.000" → bayar lewat virtual account → kuitansi **Lunas**. Laporan kas kawasan November terangkat: saldo Rp23.600.000, masuk Rp3.600.000, keluar Rp2.500.000 | Kicker **"Iuran dan kas"** · **"Iuran jelas. Kas kawasan terbuka untuk semua warga."** |
| 01:35–01:41 | Formulir lapor kerusakan dengan foto dan teks "Atap dapur merembes saat hujan deras", dikirim. Status "Dibuat", dan laporan sebelumnya sudah "Dikerjakan" | Kicker **"Lapor kerusakan"** · **"Lapor kerusakan dengan foto, pantau sampai selesai."** |
| 01:41–01:46 | Daftar garansi rumah. Kartu "Struktur dan pondasi" terangkat, tombol "Klaim" berdenyut | Kicker **"Garansi"** · **"Garansi rumah tercatat, klaim dari aplikasi."** |

### 3.6 Bab 05 · Pasar & jasa (01:46–02:14, 28 detik)

Layar: W18 (dengan keranjang dan bayar), W19 (dengan pesan jadwal), K07.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:46–01:50 | Kartu judul. Lapak pasar warga: penjual tetangga di balik meja melambai, ibu membeli lewat ponsel, anak menunjuk dagangan; pil "Pesanan terbayar" | Kicker **"05 · Pasar & jasa"** · Judul **"Belanja dari tetangga."** |
| 01:50–01:56 | Kartu produk terangkat berlapis (nasi kuning, brownies, kopi botol, dan lainnya). Filter berpindah ke "Tenant": produk ruko seperti beras premium dari Minimarket Estora | Kicker **"Pasar warga"** · **"Dagangan warga dan tenant ruko kawasan, dalam satu pasar."** |
| 01:57–02:04 | "Tambah" ditekan, badge keranjang 1 → 3. Keranjang naik dari bawah, total **Rp42.000**. Bayar lewat virtual account, lalu kuitansi "Pembayaran berhasil" | Kicker **"Pesan dan bayar"** · **"Pesan, bayar, selesai. Penjual cukup di ujung gang."** |
| 02:04–02:11 | Daftar jasa rumah bergulir. "Pesan" pada Servis AC (Pak Hendra · B-05). Lembar pesan jadwal: tanggal, jam kedatangan, catatan "AC kamar utama kurang dingin". Status **"Dijadwalkan"** | Kicker **"Jasa rumah"** · **"Servis AC, laundry, katering, sampai les privat. Pesan jadwal dalam beberapa ketukan."** |
| 02:11–02:14 | Ponsel mundur. Jendela pengelola "Mitra layanan dan pasar" (K07) masuk, baris Pak Hendra menyala. Lencana **"Mitra dikurasi pengelola kawasan"** | Kicker **"Mitra kawasan"** (baru) · **"Warga berjualan, tetangga berbelanja, ekonomi kawasan tumbuh."** |

### 3.7 Bab 06 · Komunitas (02:14–02:34, 20 detik)

Layar: W14, W15, W17, W16, W25.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 02:14–02:18 | Kartu judul. Dua rumah bertetangga; ibu dan tetangga saling melambai, anak di antara mereka; pil "Kerja bakti · 15 warga ikut" | Kicker **"06 · Komunitas"** · Judul **"Kenal tetangga, bukan hanya alamatnya."** |
| 02:18–02:23 | Pengumuman tersemat "Penyemprotan nyamuk (fogging)" turun dari atas. Acara "Kerja bakti Minggu, 6 Des": "Saya ikut" ditekan, angka ikut 14 → 15 | Kicker **"Pengumuman dan acara"** · **"Pengumuman dan acara warga, langsung dari pengelola."** |
| 02:23–02:28 | Polling "Jam ronda malam sebaiknya mulai pukul berapa?": pilih 22.00, batang hasil tumbuh (21.00: 18 · 22.00: 26 · 23.00: 7) | Kicker **"Polling warga"** · **"Keputusan kawasan diambil bersama."** |
| 02:28–02:34 | Kartu grup hobi mengipas (Ibu-ibu Estora, Bapak-bapak Ronda, Pecinta Tanaman, Klub Futsal Estora, dan lainnya). "Gabung" pada Pecinta Tanaman. Lalu booking "Lapangan serbaguna · 28 Nov 2026 · 19.00" berstatus **Dikonfirmasi** | Kicker **"Grup dan fasilitas"** · **"Grup hobi, lapangan, dan balai warga. Tinggal pilih."** |

### 3.8 Penutup (02:34–02:44,5)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 02:34–02:39 | Kilau putih membuka adegan hijau es. Satu ponsel dengan beranda warga di tengah, enam chip bab mengelilinginya, lalu terbang masuk satu per satu ke ponsel | **"Semua urusan rumah, satu aplikasi."** |
| 02:39–02:44,5 | Ponsel turun dan memudar. Kawasan muncul: satpam dan tetangga di kiri, keluarga di kanan; sang ayah mengangkat kunci, ibu dan anak melambai. Logo, tagline, dan kalimat ajakan. Pudar ke putih | logo → **"a better way to live"** → **"Tanyakan Estora di perumahan pilihan Anda."** |

---

## 4. Catatan kejujuran isi

- **Sistem developer dan Estora AI** (layar H dan I) sudah berjalan, dengan data demo.
  - Label demo pada tangkapan layar ditutup: "DATA DEMO", "SIMULASI", "Data simulasi", "Kanal: simulation", dan tombol "Simulasi Lead Masuk".
  - Alamat email PIC di pipeline diganti "Tim Sales A/B". Alamat email PIC di papan unit (H16) dan log lapangan (I13) diganti "Tim Lapangan". Alamat email di Control Tower (H01) ditutup.
  - Label "Mode simulasi" di jendela Cek berkas KPR (I12), Copilot (I10), dan peringatan anggaran (I11) ditutup.
  - **Isi kartu AI di bab 03–05 adalah contoh ilustrasi** dengan angka data contoh: hasil cek berkas KPR, analisis foto lapangan ("45–55 %"), peringatan anggaran ("114,8 %"), briefing pagi, laporan funnel, dan kartu persetujuan. Fiturnya ada di sistem (Estora AI tahap 2b–2e); kartunya dibuat ulang dalam HTML agar tajam saat diperbesar.
  - Pembayaran uang muka 3 di bab 03 dan tiket "Keran dapur bocor" di bab 06 adalah data contoh yang ditambahkan ke tangkapan layar.
  - Tidak ada nama bank di video.
  - **Teks draf balasan AI di video adalah contoh ilustrasi.** Mode demo menghasilkan teks pengganti. Alurnya sama dengan sistem: AI menyusun draf, dan staf menekan Kirim.
  - Angka pada kartu atribusi dan agenda survei adalah data contoh.
- **Aplikasi penghuni** sebagian besar masih prototipe: keamanan, tagihan, pasar, jasa, komunitas, dan pembayaran di aplikasi. Yang sudah berjalan sungguhan baru login warga, rumah tangga, dan undangan anggota (F2).
  - Saran: **rilis Video 2 bersamaan dengan peluncuran aplikasi ke kawasan pertama**.
  - Bila tayang lebih awal, tambahkan teks kecil **"Fitur hadir bertahap"** di penutup.
- **Fitur yang butuh perangkat** (kunci pintu pintar, CCTV rumah dan kawasan, gerbang pintar, energi rumah) berlabel **"Visi Estora · segera hadir"** setiap kali diangkat ke depan.
  - SOS dan QR tamu tidak butuh perangkat, sehingga mengikuti catatan rilis di atas.
  - Beranda warga juga tampil kecil di penutup, tanpa label, karena tidak diangkat atau disorot.
- Isi ulang token listrik dan pulsa masih simulasi dan tidak dijadikan klaim.
- Foto lapangan, produk, dan fasilitas berlabel "Foto ilustrasi" di aplikasi. Label itu dibiarkan, termasuk "Foto ilustrasi — bukan foto fasilitas Estora sebenarnya" di layar booking fasilitas.

**Yang ditutup, diganti, atau dibuat ulang di Video 2.** Semua layar warga diambil dari prototipe yang dijalankan dalam mode demo.
- **Spanduk "Mode demo"** di atas setiap layar prototipe dipotong. Bilah navigasi dan tombol SOS di bawahnya dipasang kembali dari layar yang sama.
- **Nama bank dihapus.** Prototipe menulis nama bank pada layar virtual account (uang muka, IPL, dan pasar), langkah pembayaran, dan kuitansi. Lembar pilihan metode menampilkan beberapa nama bank. Di video:
  - lembar pilihan metode tidak ditampilkan;
  - nama bank di layar virtual account dan kuitansi dihapus, sehingga hanya tertulis "VA";
  - kartu simulasi KPR dibuat ulang tanpa nama bank;
  - layar P06 tidak dipakai.
- **Label simulasi:**
  - label "Simulasi pemindai" di layar pindai satpam ditutup;
  - chip "Simulasi" di grid kamera kawasan dibiarkan, ditambah label Visi.
- **Format tanggal.** Kolom tanggal di lembar pesan jadwal jasa dan booking fasilitas tertangkap dalam format Amerika (11/27/2026, 11/28/2026), karena bahasa peramban saat tangkapan layar. Digeser menjadi 27/11/2026 dan 28/11/2026, sesuai yang tampil di peramban berbahasa Indonesia.
- **K07** (dasbor pengelola "Mitra layanan dan pasar") tampil sebagai potongan: tabel penyewa ruko dan penyedia jasa rumah saja.
- **Kartu yang terangkat** adalah potongan dari tangkapan layar yang sama, kecuali:
  - kuitansi uang muka dan kartu simulasi KPR di bab 01, yang dibuat ulang dalam HTML;
  - badge keranjang 1 → 3 di bab 05, yang digambar di atas layar.
- **Data contoh:**
  - semua nama warga, tamu ("Sari Lestari"), penjual, satpam, dan mitra;
  - nomor virtual account, nomor kuitansi, dan PIN 4821;
  - angka kas kawasan, harga produk, dan hasil polling.
- **Beda dari naskah revisi 5:**
  - notifikasi tamu di prototipe berbunyi "Tamu Sari Lestari sudah masuk", bukan "Tamu tiba di gerbang";
  - di prototipe, "Kemalingan" sudah terpilih saat lembar jenis darurat terbuka;
  - pembayaran di aplikasi melewati lembar metode, lalu "Saya sudah bayar", lalu kuitansi; video memotong lembar metode;
  - "Bibit cabai rawit" tidak ditampilkan, karena tidak terlihat di layar pasar yang ditangkap;
  - dari Komunitas, video langsung memotong ke detail acara tanpa menampilkan daftar agenda;
  - daftar jasa rumah bergulir memakai tangkapan layar panjang. Bilah navigasi dipasang tetap di bawahnya.

## 5. Produksi

**Cara membuat.** Sama dengan klip uji: halaman HTML/CSS dengan linimasa tetap, dirender per frame dengan Playwright, lalu dirakit dengan ffmpeg.
- Tidak memakai generator video AI, sehingga teks dan angka di layar tetap tepat.

**Sumber layar:**
- **Layar pertama** dari tangkapan layar yang sudah ada (`docs/prototype/screens`, `docs/developer/screens`).
- **Layar lanjutan diambil langsung dari prototipe yang dijalankan**, bukan digambar ulang:
  - keranjang dan kuitansi pasar;
  - lembar pesan jadwal jasa;
  - SOS yang diterima satpam;
  - QR tamu yang valid;
  - langkah serah terima;
  - polling setelah memilih.
- **Kartu yang terangkat:**
  - di Video 1, kartu AI dan beberapa kartu lain dibuat ulang dalam HTML dengan isi yang sama, supaya tetap tajam saat diperbesar;
  - di Video 2, kartu umumnya berupa potongan layar asli beresolusi ganda. Pengecualiannya tercatat di bagian 4.

**Komponen dari klip uji** (dipakai ulang):
- kartu kacau dengan kedalaman kabur;
- teks kinetik;
- "Kenalkan" bergradasi;
- logo dan chip;
- mockup ponsel 3D;
- kartu terangkat dan angka bertambah;
- zoom-through.

**Komponen baru:**
- jendela aplikasi melayang 3D dengan lapisan UI terangkat;
- ruang biru dengan berkas cahaya dan kabut, tanpa grid;
- ilustrasi rumah isometrik, pohon, dan tokoh (developer, sales, penghuni);
- transisi kilau putih dan chip yang membuka menjadi jendela;
- blur gerak dari sub-frame;
- layar terbagi warga dan satpam;
- kartu lead berpindah kolom;
- kurva-S tergambar;
- teks diketik;
- daftar centang dokumen;
- kavling menyala;
- keranjang naik dari bawah;
- tombol tahan 3 detik;
- batang polling tumbuh;
- graf empat peran;
- chip bab yang terbang masuk ke satu ponsel;
- lapak pasar warga isometrik.

**Urutan kerja:**
1. Naskah ini disetujui atau dikoreksi. *(selesai)*
2. **Video 1 (Developer)** dikerjakan lebih dulu, karena semua layarnya dari sistem yang sudah berjalan. *(selesai, revisi 5)*
3. **Video 2 (Penghuni)** memakai ulang komponen Video 1, dengan proses yang sama. *(selesai, revisi 6)*
4. Potongan per bab (20–30 detik) dan versi 9:16 untuk media sosial.

**Yang dibutuhkan dari pemilik:**
- kontak untuk ajakan Video 1 (situs atau nomor WhatsApp), untuk ditambahkan di bawah tombol "Jadwalkan demo Estora";
- lagu berlisensi bila ingin potongan adegan mengikuti ketukan;
- keputusan waktu rilis Video 2, atau penambahan teks "Fitur hadir bertahap" (lihat bagian 4).

Batas mutu: hasilnya setara motion design yang rapi, tetapi belum setara studio animasi.
- Blur gerak dihitung dari 4 sub-frame, hanya pada bagian yang bergerak cepat.
- Tokoh berupa ilustrasi datar berwajah sederhana dengan gerak lengan sederhana, bukan animasi karakter penuh. "Jari" yang menekan tombol digambarkan sebagai lingkaran sentuh.
