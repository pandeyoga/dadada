# Video Launch Estora — Alur dan Naskah (Developer dan Penghuni)

Status: **revisi 5** (15 Des 2026). Video 1 (Developer) selesai dirender utuh: 2 menit 25 detik, satu berkas MP4 (1920×1080, 30 fps).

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
| Durasi | ± 2 menit 25 detik | ± 2 menit 45 detik |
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

## 3. Video 2 — Estora untuk Penghuni (± 2:45)

Urutan bab mengikuti perjalanan warga:
1. menunggu rumah;
2. pindah;
3. merasa aman;
4. mengurus rumah;
5. berbelanja dan memakai jasa tetangga;
6. menjadi bagian dari komunitas.

Video ditutup dengan bab paling hangat (komunitas) supaya mengalir ke "a better way to live".

### 3.0 Pembuka: kacau (00:00–00:10)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:00–00:08 | Kartu muncul dengan nuansa personal:<br>• chat ke marketing "Rumah saya sudah sampai mana?" (centang dua, belum dibalas);<br>• "Uang muka 3 dari 5: transfer ke rekening mana?";<br>• grup warga "Air mati lagi?";<br>• kurir "Bu, paketnya dititip di mana?";<br>• "Atap bocor, sudah lapor 2 minggu";<br>• kwitansi IPL kertas;<br>• "Ada yang tahu tukang AC dekat sini?" | **"Menunggu kabar rumah."** → **"Bingung bayar ke mana."** → **"Lapor, lalu menunggu lagi."** |
| 00:08–00:10 | Kartu tersedot ke tengah | **"Seharusnya punya rumah tidak serepot ini."** |

### 3.1 Perkenalan (00:10–00:18)

**"Kenalkan"** → logo → **"Satu aplikasi untuk rumah Anda. Dari booking sampai tinggal di dalamnya."**

Setelah itu chip bab berderet: Progres · Serah terima · Keamanan · Urusan rumah · Pasar & jasa · Komunitas.

### 3.2 Bab Menunggu rumah jadi (00:18–00:40, 22 detik)

Layar: P01, P02, P04, P05, P06.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:18–00:21 | Kartu judul | Kicker **"Saat rumah dibangun"** · Judul **"Lihat rumah Anda tumbuh, setiap minggu."** |
| 00:21–00:27 | Kartu "Perjalanan rumah Anda": Booking ✓ dan Cek kredit ✓ menyala, lalu titik "Bangun" berdenyut | **"Setiap tahap terlihat, dari booking sampai serah terima."** |
| 00:27–00:33 | Adegan klip uji: kartu progres 72 % dan foto "Pintu, jendela, dan listrik" terangkat | **"Foto lapangan dan persentase bangun langsung di ponsel."** |
| 00:33–00:40 | "Uang muka 3 dari 5" dibayar lewat virtual account. Status berubah menjadi **Lunas** dan kuitansi muncul. Kartu simulasi KPR "Rp1.062.500 / bulan" menyusul | **"Cicilan uang muka dan status KPR, jelas tanpa bertanya."** |

### 3.3 Bab Serah terima (00:40–00:54, 14 detik)

Layar: T01, ConnectStep, PeopleStep, W01.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:40–00:44 | Layar "Selamat datang di rumah baru" disertai kilau cahaya | **"Kunci diserahkan. Aplikasinya ikut pindah rumah."** |
| 00:44–00:50 | Tiga langkah berurutan, masing-masing dicentang:<br>1. "Menghubungkan kunci pintu…" → "Kunci pintu terhubung", lalu kamera;<br>2. undang keluarga (Dimas, suami; Alya, anak);<br>3. kontak darurat. | **"Hubungkan rumah, undang keluarga, isi kontak darurat. Sekali jalan."** · label kecil **"Visi Estora · segera hadir"** pada langkah perangkat |
| 00:50–00:54 | Tampilan berubah dari beranda pembeli ke beranda warga dengan status **"Rumah aman"** | — |

### 3.4 Bab Keamanan (00:54–01:24, 30 detik)

Layar: W02, W03, W07, S03, W27, W08, S02, W05.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 00:54–00:57 | Kartu judul | Kicker **"Keamanan"** · Judul **"Rumah dan kawasan, terjaga dari genggaman."** |
| 00:57–01:03 | **Pintu.** Tombol "Geser untuk buka" bergerak, status "Terkunci" berubah menjadi "Terbuka". Lalu kartu kode akses sementara terangkat: "Bu Siti · ART · PIN 4821 · sampai 25 Des", dengan tombol WhatsApp dan Cabut | **"Kode sementara untuk ART atau tukang. Bisa dicabut kapan saja."** · label **"Visi Estora · segera hadir"** |
| 01:03–01:11 | **Tamu.** Warga membuat undangan, dan QR tamu terangkat lalu dikirim lewat WhatsApp. Layar terbagi: ponsel satpam memindai QR → **"Tamu valid"** → dicatat masuk. Di ponsel warga muncul notifikasi "Tamu tiba di gerbang" | **"Tamu cukup tunjukkan QR. Satpam memeriksa, Anda langsung diberi tahu."** |
| 01:11–01:20 | **SOS.** Jari menahan tombol SOS, dan cincin hitung mundur 3 detik terisi. Pilih "Kemalingan". Layar terbagi: ponsel satpam berubah merah ("DARURAT · Kemalingan · Blok C-12") dan tombol "Terima & menuju" ditekan. Ponsel warga: langkah Terkirim → Diterima menyala, "Pak Joko menuju rumah Anda" | **"Tahan 3 detik. Satpam dan keluarga langsung tahu."** |
| 01:20–01:24 | **Kawasan.** Grid CCTV kawasan "LIVE" dengan kartu "6 kamera aktif · 2 satpam bertugas" | **"Kamera kawasan dan satpam bertugas, terlihat dari rumah."** · label **"Visi Estora · segera hadir"** |

### 3.5 Bab Urusan rumah (01:24–01:46, 22 detik)

Layar: W10, W12, W21, W22, W25.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:24–01:27 | Kartu judul | Kicker **"Urusan rumah"** · Judul **"Iuran, laporan, dan garansi tanpa antre ke kantor pengelola."** |
| 01:27–01:33 | Kartu "IPL Desember · Rp150.000" terangkat, "Bayar sekarang" ditekan, status berubah menjadi **Lunas**. Grafik kas kawasan tumbuh: "Masuk Rp3.600.000 · Keluar Rp2.500.000" | **"Iuran jelas. Kas kawasan terbuka untuk semua warga."** |
| 01:33–01:40 | Lapor kerusakan "Atap dapur merembes saat hujan deras" dengan foto. Langkah Dibuat → Diverifikasi → Dikerjakan → Selesai menyala satu per satu | **"Lapor kerusakan dengan foto, pantau sampai selesai."** |
| 01:40–01:46 | Kartu garansi "Struktur dan pondasi · sisa 9 tahun 5 bulan" | **"Garansi rumah tercatat, klaim dari aplikasi."** |

### 3.6 Bab Pasar warga dan jasa rumah (01:46–02:14, 28 detik)

Layar: W18 (dengan keranjang dan bayar), W19 (dengan pesan jadwal), K07.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 01:46–01:49 | Kartu judul | Kicker **"Pasar warga"** · Judul **"Belanja dari tetangga."** |
| 01:49–01:57 | Kartu produk melayang masuk berlapis: Nasi kuning komplit (Bu Ratna · D-10 · Rp15.000), Kue brownies kukus, Es kopi susu botol, Bibit cabai rawit, Beras premium 5 kg (Minimarket Estora · Ruko R-01). Filter "Warga / Tenant" berpindah | **"Dagangan warga dan tenant ruko kawasan, dalam satu pasar."** |
| 01:57–02:03 | "Tambah" ditekan dua kali, badge keranjang naik 1 → 3. Keranjang naik dari bawah: 2 × Nasi kuning, 1 × Es kopi, total **Rp42.000**. "Bayar sekarang" ditekan, lalu kuitansi "Pesanan terbayar" | **"Pesan, bayar, selesai. Penjual cukup di ujung gang."** |
| 02:03–02:11 | Pindah ke jasa rumah. Daftar jasa dengan rating bergulir: Servis AC ★4,8, Laundry kiloan, Katering harian, Les privat SD, Isi ulang galon. Pilih "Servis AC · Pak Hendra · B-05". Lembar "Pesan jadwal" terisi: tanggal, jam kedatangan, catatan "AC kamar utama kurang dingin". Status **"Dijadwalkan"** | **"Servis AC, laundry, katering, sampai les privat. Pesan jadwal dalam beberapa ketukan."** |
| 02:11–02:14 | Lencana kecil "Mitra dikurasi pengelola kawasan" | **"Warga berjualan, tetangga berbelanja, ekonomi kawasan tumbuh."** |

### 3.7 Bab Komunitas (02:14–02:34, 20 detik)

Layar: W14, W15, W17, W16, W25.

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 02:14–02:17 | Kartu judul | Kicker **"Komunitas"** · Judul **"Kenal tetangga, bukan hanya alamatnya."** |
| 02:17–02:22 | Pengumuman tersemat "Penyemprotan nyamuk (fogging)" turun dari atas. Acara "Kerja bakti Minggu, 6 Des": "Saya ikut" ditekan, angka hadir 14 → 15 | **"Pengumuman dan acara warga, langsung dari pengelola."** |
| 02:22–02:27 | Polling "Jam ronda malam sebaiknya mulai pukul berapa?": pilih 22.00, lalu batang hasil tumbuh (21.00: 18 · 22.00: 26 · 23.00: 7) | **"Keputusan kawasan diambil bersama."** |
| 02:27–02:34 | Kartu grup hobi beterbangan (Ibu-ibu Estora 48, Bapak-bapak Ronda 36, Pecinta Tanaman 27, Klub Futsal Estora 22) dan "Gabung" ditekan. Lalu booking "Lapangan serbaguna · 19.00" berstatus **Dikonfirmasi** | **"Grup hobi, lapangan, dan balai warga. Tinggal pilih."** |

### 3.8 Penutup (02:34–02:44)

| Waktu | Gerak di layar | Teks di layar |
|---|---|---|
| 02:34–02:39 | Chip enam bab beterbangan masuk ke satu ponsel | **"Semua urusan rumah, satu aplikasi."** |
| 02:39–02:44 | Logo dan tagline | **"a better way to live"** · **"Tanyakan Estora di perumahan pilihan Anda."** |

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
- **Fitur yang butuh perangkat** (kunci pintu pintar, CCTV rumah dan kawasan, gerbang pintar, energi rumah) selalu berlabel **"Visi Estora · segera hadir"**.
  - SOS dan QR tamu tidak butuh perangkat, sehingga mengikuti catatan rilis di atas.
- Isi ulang token listrik dan pulsa masih simulasi dan tidak dijadikan klaim.
- Foto lapangan, produk, dan fasilitas berlabel "Foto ilustrasi" di aplikasi. Label itu dibiarkan.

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
- **Kartu yang terangkat** dibuat ulang dalam HTML dengan isi yang sama, supaya tetap tajam saat diperbesar.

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
- graf empat peran.

**Urutan kerja:**
1. Naskah ini disetujui atau dikoreksi.
2. **Video 1 (Developer)** dikerjakan lebih dulu, karena semua layarnya dari sistem yang sudah berjalan. Saya kirim draf lengkap, lalu satu atau dua putaran revisi.
3. **Video 2 (Penghuni)** memakai ulang komponen Video 1, dengan proses yang sama.
4. Potongan per bab (20–30 detik) dan versi 9:16 untuk media sosial.

**Yang dibutuhkan dari pemilik:**
- kontak untuk ajakan Video 1 (situs atau nomor WhatsApp), untuk ditambahkan di bawah tombol "Jadwalkan demo Estora";
- lagu berlisensi bila ingin potongan adegan mengikuti ketukan;
- keputusan waktu rilis Video 2 (lihat bagian 4).

Batas mutu: hasilnya setara motion design yang rapi, tetapi belum setara studio animasi.
- Blur gerak dihitung dari 4 sub-frame, hanya pada bagian yang bergerak cepat.
- Tokoh berupa ilustrasi datar berwajah sederhana dengan gerak lengan sederhana, bukan animasi karakter penuh. "Jari" yang menekan tombol digambarkan sebagai lingkaran sentuh.
