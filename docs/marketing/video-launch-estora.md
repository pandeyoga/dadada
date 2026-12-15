# Video Launch Estora — Alur dan Naskah (Developer dan Penghuni)

Status: **draf untuk disetujui** (15 Des 2026).

Gaya mengikuti klip uji 15 detik yang sudah disetujui, dengan acuan video Numtera:
- animasi antarmuka dengan teks besar dan fokus kabur;
- kartu UI terangkat keluar dari layar;
- layar asli Estora, tanpa 3D rumah.

## 1. Ringkasan

| | Video 1: Developer | Video 2: Penghuni |
|---|---|---|
| Penonton | Pemilik dan direksi developer perumahan | Pembeli rumah dan warga kawasan |
| Pesan inti | Satu sistem dari lead pertama sampai serah terima, dan hubungan dengan pembeli tidak putus setelahnya | Satu aplikasi dari booking sampai tinggal di rumah |
| Durasi | ± 80 detik | ± 60 detik |
| Ajakan | Jadwalkan demo (kontak menyusul) | Tanyakan Estora di perumahan pilihan Anda |
| Layar utama | Sistem developer (H01–H29) dan Estora AI (I01–I14), ditambah sedikit layar pembeli | Pembeli (P01–P11), serah terima (T01), warga (W01–W28) |

Kedua video memakai kerangka yang sama dengan klip uji:
1. **Kacau.** Masalah sehari-hari tampil sebagai kartu chat, file, dan notifikasi.
2. **Kenalkan, Estora.** Kata "Kenalkan", lalu logo.
3. **Fitur.** Tiga sampai lima bagian, masing-masing dengan satu momen kartu UI terangkat dari layar.
4. **Ekosistem atau momen emosional.**
5. **Penutup.** Logo, tagline, dan ajakan.

Asumsi (bisa diubah):
- **Tanpa voice-over.** Naskah di bawah adalah **teks di layar**, ditambah musik. Ini sama dengan klip uji dan video acuan, dan tetap jelas saat ditonton tanpa suara di media sosial.
- **Format 16:9, 1920×1080, 30 fps.** Versi 9:16 untuk Reels/TikTok dan potongan 15 detik bisa dibuat setelah master disetujui.
- **Musik dan efek suara disediakan pemilik** (lagu berlisensi), atau ditambahkan di editor. Bila berkas lagu dikirim, potongan adegan saya selaraskan dengan ketukannya.
- **Semua angka dan nama adalah data contoh** yang sudah tampil di layar prototipe dan demo. Tidak ada data pelanggan asli.

Cara membaca tabel naskah:
- **Kicker** adalah label kecil di atas judul, misalnya "Penjualan".
- **Judul** adalah teks besar.
- **Sub** adalah satu kalimat penjelas di bawah judul.

## 2. Video 1 — Estora untuk Developer (± 80 detik)

| Waktu | Adegan dan gerak | Teks di layar (naskah) | Layar sumber |
|---|---|---|---|
| 00:00–00:08 | **Kacau.** Kartu muncul bertumpuk dan bergerak. Isinya: badge "48 lead belum di-follow up", grup WA "Mandor Blok A — 37 foto", `data_lead_pameran_FINAL_v3.xlsx`, `RAB_struktur_rev5.xlsx` dengan sel `#REF!`, chat "Pak, berkas KPR saya kurang apa?", chat "Rumah saya sudah sampai mana?", tagihan subkon jatuh tempo, dan "12 panggilan tak terjawab". Di akhir, semua kartu tersedot ke tengah | Bergantian di tengah: **"Lead di lima kanal."** → **"Progres di grup WhatsApp."** → **"Anggaran di file Excel ke-7."** → **"Semuanya terpisah."** | Kartu dibuat ulang (HTML) |
| 00:08–00:14 | **Perkenalan.** Lingkaran mint membuka adegan. "Kenalkan" muncul huruf demi huruf, lalu logo Estora | **"Kenalkan"** → logo → sub: **"Satu sistem untuk developer perumahan. Dari lead pertama sampai serah terima kunci."** | Logo |
| 00:14–00:26 | **Penjualan.** Laptop melayang menampilkan pipeline. Satu kartu lead terangkat dan berpindah dari kolom *Nurturing* ke *Booking*, sementara angka "Booking" bertambah. Lalu ganti ke inbox WhatsApp: kartu "Draf balasan AI" terangkat ke arah kamera, dan tombol "Kirim" berdenyut | Kicker **"Penjualan"** · Judul **"Tidak ada lead yang terlewat."** · Sub **"Lead dari iklan, pameran, dan WhatsApp masuk ke satu pipeline. AI menyiapkan draf balasan, tim Anda yang menekan kirim."** | H04, H07, I03 |
| 00:26–00:34 | **Stok unit.** Site plan diperbesar perlahan. Kavling "Tersedia" menyala satu per satu, dan penghitung naik ke **14 tersedia**. Ponsel pembeli masuk dari kanan, menampilkan peta kavling yang sama dengan tanda "Milik Anda" | Kicker **"Stok unit"** · Judul **"Unit ready, terlihat saat itu juga."** · Sub **"Site plan yang sama di layar marketing dan di ponsel pembeli."** | H19, P03 |
| 00:34–00:42 | **KPR.** Jendela "Cek berkas KPR" muncul. Daftar dokumen dicentang satu per satu (KTP ✓, KK ✓), lalu dua baris menyala merah: "NPWP · kurang", "Slip gaji · kurang". Di ponsel pembeli, status KPR ikut tampil | Kicker **"KPR"** · Judul **"Berkas KPR lengkap sebelum ke bank."** · Sub **"AI membaca foto dokumen dan menandai yang masih kurang."** | I12, P06 |
| 00:42–00:54 | **Pembangunan.** Garis kurva-S (rencana dan realisasi) tergambar. Kartu foto lapangan terangkat dengan label "Perkiraan progres 45–55 %". Kartu peringatan anggaran meluncur masuk: "Struktur: realisasi 114,8 % dari RAB". Penutup bagian ini adalah adegan dari klip uji: ponsel pembeli, kartu "Tahap Bangun 72 %" terangkat | Kicker **"Pembangunan"** · Judul **"Progres dan anggaran, tanpa menunggu laporan akhir bulan."** · Lalu judul kedua: **"Pembeli melihat progresnya sendiri. Telepon 'sudah sampai mana?' berkurang."** | H17, I13, I11, P02 |
| 00:54–01:02 | **Estora AI.** Kartu "Briefing pagi" muncul baris demi baris seperti diketik. Lalu jendela Copilot: pertanyaan diketik, panel laporan bergeser masuk, dan tombol "Unduh PDF" / "Unduh Excel" berdenyut. Angka utama dasbor bertambah dari nol | Kicker **"Estora AI"** · Judul **"Setiap pagi, ringkasan proyek sudah siap."** · Sub **"Tanya dengan bahasa sehari-hari. Laporan PDF dan Excel langsung jadi."** | I10, I01, H14 |
| 01:02–01:12 | **Ekosistem.** Ponsel menampilkan "Selamat datang di rumah baru". Kamera mundur: empat layar (developer, penghuni, pengelola, mitra) tersusun dan tersambung garis cahaya ke titik tengah Estora | **"Setelah kunci diserahkan, hubungan Anda dengan pembeli tidak berhenti."** → **"Satu ekosistem: developer, penghuni, pengelola, mitra."** | T01, H01, W01, K01, M02 |
| 01:12–01:20 | **Penutup.** Latar mint, logo dan tagline, lalu ajakan | Logo · **"a better way to live"** · **"Jadwalkan demo Estora"** · [situs atau WhatsApp] | Logo |

## 3. Video 2 — Estora untuk Penghuni (± 60 detik)

| Waktu | Adegan dan gerak | Teks di layar (naskah) | Layar sumber |
|---|---|---|---|
| 00:00–00:07 | **Kacau.** Kartu muncul dengan nuansa lebih personal:<br>• chat ke marketing "Rumah saya sudah sampai mana?" (centang dua, belum dibalas);<br>• "Uang muka 3 dari 5: transfer ke rekening mana?";<br>• grup warga "Air mati lagi?";<br>• kurir "Bu, paketnya dititip di mana?";<br>• "Atap bocor, sudah lapor 2 minggu";<br>• kwitansi IPL kertas. | **"Menunggu kabar rumah."** → **"Bingung bayar ke mana."** → **"Lapor, lalu menunggu lagi."** | Kartu dibuat ulang (HTML) |
| 00:07–00:12 | **Perkenalan.** Sama dengan klip uji | **"Kenalkan"** → logo → sub **"Aplikasi untuk rumah Anda, dari booking sampai tinggal di dalamnya."** | Logo |
| 00:12–00:24 | **Saat rumah dibangun.** Ponsel menampilkan "Perjalanan rumah Anda": tahap Booking ✓ dan Cek kredit ✓ menyala, lalu titik "Bangun" berdenyut. Adegan progres dari klip uji: kartu 72 % dan foto lapangan terangkat. Terakhir, daftar cicilan: "Uang muka 3 dari 5" berubah menjadi "Lunas" | Kicker **"Saat rumah dibangun"** · Judul **"Lihat rumah Anda tumbuh, setiap minggu."** · Sub **"Foto lapangan, persentase bangun, cicilan, dan status KPR di satu tempat."** | P01, P02, P04, P06 |
| 00:24–00:30 | **Serah terima.** Layar "Selamat datang di rumah baru" disertai kilau cahaya. Tampilan ponsel berubah dari beranda pembeli ke beranda warga ("Rumah aman") | **"Kunci diserahkan. Aplikasinya ikut pindah rumah."** | T01, W01 |
| 00:30–00:47 | **Tinggal di rumah.** Empat ketukan cepat, masing-masing sekitar 4 detik, dengan satu kartu terangkat:<br>(a) kartu "IPL Desember Rp150.000 · Bayar", lalu grafik kas kawasan;<br>(b) laporan kerusakan dengan langkah 1 → 2 → 3 menyala;<br>(c) kode QR tamu;<br>(d) kartu pasar warga ("Nasi kuning komplit", "Kue brownies kukus") beterbangan | (a) **"Iuran jelas. Kas kawasan terbuka."**<br>(b) **"Lapor kerusakan, pantau sampai selesai."**<br>(c) **"Tamu datang? Cukup kirim QR."**<br>(d) **"Kenal tetangga, belanja dari tetangga."** | W10, W12, W21, W07, W14, W18 |
| 00:47–00:54 | **Visi rumah pintar.** Tombol geser "Geser untuk buka" bergerak, lalu kamera teras "LIVE", lalu tombol SOS berdenyut. Label kecil tetap tampil di pojok selama adegan | **"Pintu, kamera, dan tombol darurat. Satu genggaman."** · label **"Visi Estora · segera hadir"** | W03, W04, W08 |
| 00:54–01:00 | **Penutup** | Logo · **"a better way to live"** · **"Tanyakan Estora di perumahan pilihan Anda."** | Logo |

## 4. Catatan kejujuran isi

- **Sistem developer dan Estora AI** (layar H dan I) sudah berjalan, dengan data demo.
  - Banner "Mode simulasi" di tangkapan layar AI tidak ikut ditampilkan. Kartu yang terangkat dibuat ulang dari isi layar.
  - Isi kartu tetap sama dengan yang dihasilkan sistem.
- **Aplikasi penghuni** sebagian besar masih prototipe. Yang sudah berjalan sungguhan: login warga, rumah tangga, dan undangan anggota (F2).
  - Saran: **rilis Video 2 bersamaan dengan peluncuran aplikasi ke kawasan pertama**. Bila ingin tayang lebih awal, tambahkan teks kecil "Fitur hadir bertahap" di penutup.
- **Fitur IoT** (kunci pintu, CCTV, gerbang, energi, SOS) selalu berlabel **"Visi Estora · segera hadir"**.
- **Isi ulang token listrik dan pulsa** di prototipe masih simulasi, sehingga tidak dijadikan klaim di naskah.
- **Foto lapangan dan fasilitas** sudah berlabel "Foto ilustrasi" di layar. Label itu dibiarkan.

## 5. Produksi

**Cara membuat.** Sama dengan klip uji: halaman HTML/CSS dengan linimasa tetap, dirender per frame dengan Playwright, lalu dirakit dengan ffmpeg.
- Tidak memakai generator video AI, sehingga teks dan angka di layar tetap tepat.

**Komponen yang dipakai ulang dari klip uji:**
- kartu kacau dengan kedalaman kabur;
- teks kinetik;
- "Kenalkan" bergradasi;
- logo, tagline, dan chip peran;
- mockup ponsel 3D;
- kartu UI terangkat dan angka bertambah;
- transisi lingkaran dan zoom-through.

**Komponen baru:**
- mockup laptop untuk layar developer;
- kartu lead berpindah kolom;
- kurva-S tergambar;
- teks diketik (briefing, Copilot);
- daftar centang dokumen;
- kavling menyala di site plan;
- graf empat peran tersambung;
- perubahan beranda pembeli → warga;
- langkah laporan kerusakan;
- kode QR.

**Urutan kerja:**
1. Naskah ini disetujui atau dikoreksi.
2. **Video 1 (Developer)** dikerjakan lebih dulu, karena semua layarnya berasal dari sistem yang sudah berjalan. Saya kirim draf lengkap, lalu satu atau dua putaran revisi.
3. **Video 2 (Penghuni)** memakai ulang komponen Video 1, dengan alur dan revisi yang sama.
4. Opsional: versi 9:16 dan potongan 15 detik dari tiap video.

**Yang dibutuhkan dari pemilik:**
- kontak untuk ajakan Video 1 (situs atau nomor WhatsApp);
- lagu berlisensi bila ingin potongan adegan mengikuti ketukan;
- keputusan waktu rilis Video 2 (lihat bagian 4).

Batas mutu: hasilnya setara motion design yang rapi, tetapi belum setara studio animasi.
- Belum ada motion blur sungguhan.
- Gerak kamera masih sederhana.
- Tidak ada karakter atau tokoh animasi.
