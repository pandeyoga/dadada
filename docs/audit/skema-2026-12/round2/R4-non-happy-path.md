# R4: Audit jalur non-happy (putaran 2)

Uji kegagalan empiris pada lapisan data Estora.

- **Tanggal:** 12 Desember 2026
- **Kode:** HEAD `0ad7275` (repo hanya dibaca, tidak diubah)
- **Lingkungan:** MongoDB 8.0 standalone lokal, DB khusus `estora_nonhappy_audit` (sudah dihapus di akhir)
- **Masukan:** `docs/audit/2026-12-12-audit-skema-data.md` (temuan E-01..E-50) dan `docs/audit/skema-2026-12/B-profil-empiris.md`

## 0. Ringkasan untuk pemilik

Ada **43 sub-eksperimen di 7 area** yang dijalankan (44 direncanakan; 7e tidak terlaksana). Semuanya memanggil endpoint asli aplikasi di dalam proses yang sama (FastAPI + httpx `ASGITransport`), dengan seed bawaan aplikasi.

**Hasilnya:**
- **39 mode kegagalan (R4-01..R4-39) terbukti dan diberi skor**, ditambah 2 temuan lintas bidang (R4-40 dan R4-41). Lihat tabel FMEA di §3.
- Ada **3 dugaan yang terbantah atau menyempit** dan **10 kontrol positif** yang terbukti bekerja. Lihat §2.

**Pesan utama.** Aplikasi ini aman saat semuanya berjalan berurutan dan normal. Banyak pengaman "sudah ada" bekerja kalau aksi diulang *sesudah* aksi pertama selesai. Contohnya replay webhook, impor bank ulang, klik denda ketiga, dan batas lead ketiga.

Pengaman yang sama **tidak bekerja** pada tiga keadaan:
1. Aksi yang sama datang **bersamaan**: klik ganda, retry jaringan, dua tab, atau dispatcher inline bersamaan dengan tick scheduler.
2. Proses **gagal di tengah jalan**.
3. Data dikoreksi **mundur**: hapus, replace, atau impor basi.

**Akar teknisnya hanya tiga, dan semuanya berulang:**
1. **Cek-lalu-tulis** di kode Python tanpa constraint di DB. Tidak ada indeks unik pada kunci bisnis, dan tidak ada transisi status bersyarat.
2. **Tidak ada transaksi.** Produksi memakai `mongo:7` standalone, dan transaksi MongoDB *tidak bisa* dipakai di standalone. Ini terbukti di lingkungan uji. Akibatnya alur multi-dokumen yang gagal di tengah meninggalkan setengah data.
3. **Tidak ada kunci idempotensi dari klien.** Header `Idempotency-Key` diabaikan. Pola `offline_intake` yang sudah benar hanya dipakai di modul lapangan dan BAST, tidak di endpoint uang.

**Deteksi lemah.** Rekonsiliasi bawaan (`GET /api/finance/reconcile`) hanya menangkap 4 dari sekitar 10 jenis kerusakan yang kami buat. Kerusakan ini **tidak** ditangkap:
- Selisih AR terbayar vs kuitansi di 4 deal, total |selisih| **Rp795 jt**.
- Selisih bayar AP, komisi, dan marketing fee vs uang keluar.
- **7 kunci `source_event` dengan 10 jurnal kelebihan senilai Rp277.993.824.**

### 5 mode kegagalan dengan RPN tertinggi

| # | ID | Mode kegagalan | S·O·D | RPN | Temuan R1 |
|---|---|---|---|---|---|
| 1 | R4-06 | Klik ganda/retry "Simpan kuitansi" membuat 2 kuitansi resmi; AR dan GL ikut dobel | 8·6·7 | **336** | E-02, E-17 (baru: tidak ada Idempotency-Key) |
| 2 | R4-20 | Replace jadwal AR sesudah PPN disetor: catatan pajak terhapus, PPN diakru dan disetor 2× (Rp102 jt × 2) | 9·4·9 | **324** | E-04 terbukti |
| 3 | R4-02 / R4-03 | Approve/bayar komisi dan marketing fee paralel: uang keluar 2× (Rp70,8 jt untuk komisi Rp35,4 jt; Rp41,65 jt untuk fee Rp20,825 jt). Rekonsiliasi tetap hijau | 8·5·8 | **320** | E-02, E-12, E-34 |
| 4 | R4-15 | Impor mutasi bank membuang transfer sah kedua yang identik (tanggal, nominal, keterangan sama). Rp5 jt hilang tanpa jejak | 7·5·9 | **315** | baru |
| 5 | R4-07 | Dispatcher/`post_journal` cek-lalu-insert: jurnal GL ganda untuk `source_event` yang sama (5 paralel → 5 jurnal) | 8·5·7 | **280** | E-02 terbukti |

R4-21 (sweeper kedaluwarsa menahan titipan BF yang sudah dibayar tanpa tindak lanjut) juga punya RPN 280.

### Status temuan putaran 1 (E-xx)

**Terbukti empiris** (sebelumnya sebagian besar "dari sumber"):

| Temuan | Bukti |
|---|---|
| E-02 | 1g, 1h, 1i, 1j, 1l, 1m, 4c |
| E-03 | 4c, sisi pendapatan ganda |
| E-04 | 3f |
| E-05 | 5a. Putaran 1 B-T4 belum berhasil mereproduksi batas jam |
| E-06 | 6b |
| E-09 | 6c |
| E-10 | 4a, ditambah temuan baru titipan BF yatim |
| E-12/E-34 | Varian konkurensi: 1i, 1j |
| E-14 | 2a, 7f |
| E-16 | 6d |
| E-17 | 1a, 1b, 1h, 1j, 1n, 3a |
| E-45 | 5d |

**Terbantah atau menyempit:**
- **E-01 aspek konkurensi terbantah.** Counter `$inc` atomik menghasilkan 100/100 nomor unik di bawah beban paralel. Bagian E-01 yang lain tetap berlaku: konfigurasi pola/reset dan ketiadaan indeks unik.
- **"Satu unit dijual dua kali lewat reservasi paralel" terbantah.** `reserve` atomik, hasilnya [200, 409].
- **E-23 menyempit.** Round-trip Data Management tanpa edit memberi label "update" pada 255 baris, tetapi **0 perubahan field nyata**. Klaim `ad_spend` ganda tidak diuji ulang di jalur ini.

---

## 1. Metode dan batasan

### 1.1 Lingkungan

- **Database.**
  - Hanya `estora_nonhappy_audit`. Setiap skrip memanggil `guard_db()` yang menolak nama DB lain.
  - DB diisi oleh lifespan aplikasi sendiri (`ensure_indexes` → `seed_if_empty` → migrasi). Hasilnya 163 koleksi.
  - Di akhir, **DB ini di-drop**. DB lain (`estora_ai_test`, `estora_ai_gate_*`, `estora_shots`) tidak disentuh.
- **Aplikasi.**
  - `server.app` dijalankan in-process lewat httpx `ASGITransport`.
  - Login memakai akun demo dari seed. Kata sandi dibaca dari modul seed dan tidak pernah dicetak.
  - Scheduler APScheduler **dihentikan** sesudah lifespan, supaya tidak ada tick yang mengacaukan hasil. Sweeper dan dispatcher dipanggil langsung saat dibutuhkan.
- **Konkurensi.** Dipicu dengan `asyncio.gather` di **satu proses**. Ini menyerupai produksi (`uvicorn --workers 1`, `deploy/Dockerfile.backend:24-25`): perlombaan terjadi di titik `await` Motor, bukan antar-proses. Kalau worker atau replika ditambah, peluang perlombaan **naik**.
- **Injeksi kegagalan.**
  - Kegagalan parsial (eksperimen 3) dibuat dengan *monkeypatch* fungsi internal di dalam proses agar melempar exception satu kali.
  - Perlombaan sweeper vs booking (4b') dibuat deterministik dengan latensi 100 ms di `booking_fee.cancel`.
- **Lokasi.** Skrip ada di `.../audit-skema/round2/nonhappy-tools/` dan keluaran JSON di `.../nonhappy-tools/out/`. Daftarnya di §6.

### 1.2 Batasan yang perlu diketahui

- **Unit kloning.** Stok unit seed habis, jadi `nh_common.free_unit` mengkloning unit seed menjadi kode `R4-NNN` di DB audit. Kloning ini berbagi kunci blok/nomor, sehingga memunculkan **17 error "Duplikat kunci"** pada round-trip Data Management. Error itu **artefak uji, bukan temuan**.
- **Simulasi WA.** Pengiriman WA berjalan dalam mode simulasi (`provider` simulasi). Jumlah "pesan tertulis" setara dengan pesan yang akan terkirim ke Meta di produksi.
- **Tidak dijalankan:**
  - 7e (commit paralel CSV iklan): CSV buatan kami gagal validasi.
  - 7a(c) (POST manual `ad_spend`): payload kami ditolak 400.
  - Keduanya **bukan** bukti untuk atau melawan E-23 `ad_spend`.
- **Data kumulatif.** Semua eksperimen berbagi satu DB. Angka rekonsiliasi akhir (§5.8) adalah akumulasi semua kerusakan yang sengaja kami buat.
- **Skala skor.**
  - **S (Severity):**
    - 10 = legal atau uang keluar ganda yang sulit ditarik
    - 8–9 = salah saji keuangan/pajak material
    - 6–7 = data operasional rusak yang perlu perbaikan manual
    - 4–5 = gangguan atau duplikasi non-uang
    - 1–3 = kosmetik
  - **O (Occurrence):**
    - 9–10 = hampir pasti tiap minggu
    - 7–8 = sering (klik ganda, retry)
    - 5–6 = kadang (jendela perlombaan sempit tapi sering dilewati)
    - 3–4 = jarang (butuh gangguan infrastruktur atau kebetulan waktu)
    - 1–2 = sangat jarang
  - **D (Detection):**
    - 9–10 = tak terlihat sampai audit eksternal
    - 7–8 = hanya ketahuan bila orang mencocokkan manual
    - 4–6 = rekonsiliasi app menandai agregat tanpa menunjuk sebab
    - 1–3 = diblokir atau langsung terlihat oleh pengguna

  Skor O mengasumsikan deploy saat ini (1 worker). Untuk 2 worker atau lebih, lihat R4-41.

---

## 2. Yang terbantah dan kontrol positif

Bagian ini sengaja ditaruh di depan supaya laporan tidak hanya berisi "semua rusak".

| ID | Hipotesis/klaim | Hasil | Vonis |
|---|---|---|---|
| R4-D1 | E-01: nomor dokumen kembar karena perlombaan | 100 panggilan paralel `next_number` untuk kuitansi dan jurnal: semua unik. Tidak ada `receipt_no` kembar di DB sesudah semua burst. `sequences.next_seq` memakai `find_one_and_update` + `$inc` (atomik) | **Terbantah** untuk aspek konkurensi. Celah konfigurasi/reset E-01 dan ketiadaan indeks unik tetap berlaku |
| R4-D2 | Dua pembeli me-reserve unit yang sama | [200, 409], 1 deal aktif. `sales_reserve.reserve` memakai `find_one_and_update` dengan filter `status: "available"` | **Terbantah** (atomik, benar) |
| R4-D3 | E-23: round-trip Excel mengubah data | 255 baris berlabel "update", **0 field berubah** (diff per field nyata) | **Menyempit**: hanya noise label/audit. `ad_spend` tidak diuji ulang |

**Kontrol positif yang terbukti bekerja:**

| Kontrol | Hasil |
|---|---|
| Batal deal sesudah ada pembayaran termin | Ditolak dengan arahan ke pembatalan kontrak formal (6a) |
| BAST dua kali bersamaan dengan `client_ref` sama | [409, 200], 1 dokumen. Pola `offline_intake` benar (6c) |
| Impor mutasi bank ulang (file sama) | Semua `unchanged` (2c) |
| Replay webhook lead Meta dan WA inbound secara berurutan | Didedup (2a, 2b) |
| Impor Data Management | Tidak menimpa status unit yang sudah `booked` (7b) |
| Normalisasi HP | 0812-…, +62 …, 62 …, (0812)…, NBSP, zero-width space, dan spasi di belakang semuanya menjadi `+62812…` dan didedup 409 (5e) |
| Bayar melebihi sisa tanpa centang titipan | 400 (5c) |
| Denda: klik ketiga berurutan | 400 "sudah ditagihkan seluruhnya" (4c) |
| Batas lead aktif: permintaan ketiga berurutan | 409 (1k) |
| Validasi nominal | 0, negatif, dan pecahan ditolak (5c) |
| Excel batch | Harga "abc" ditolak; duplikat kunci dalam berkas ditolak untuk baris kedua (7c) |
| Jurnal manual tanggal polos di periode tertutup | 400 (5a) |

---

## 3. Tabel FMEA

RPN = S × O × D. Tabel diurutkan menurut ID. Peringkat ada di §0.

| ID | Area | Mode kegagalan | Penyebab | Efek | S | O | D | RPN | Sev. | E-xx |
|---|---|---|---|---|---|---|---|---|---|---|
| R4-01 | AP | Bayar tagihan AP 2× paralel | `pay_ap_bill` baca-hitung-tulis, tanpa idempotensi | 2 `payments_out` (Rp40 jt untuk tagihan Rp20 jt). 4 jurnal, kas Cr Rp80 jt. 2-1100 bersaldo debit | 8 | 5 | 5 | 200 | Kritis | E-02, E-17 |
| R4-02 | Komisi | Approve dan bayar komisi 2× paralel | Cek status di Python, `update` by id saja | Beban 6-1100 dan kas Rp70,8 jt untuk komisi Rp35,4 jt. 2-1600 tetap seimbang sehingga rekonsiliasi hijau | 8 | 5 | 8 | 320 | Kritis | E-02, E-34 |
| R4-03 | Mkt fee | Bayar marketing fee 2× paralel | `pay_fee` baca-hitung-tulis; kunci jurnal `mfee.pay:<uuid baru>` | 2 `payments_out` Rp41,65 jt untuk fee Rp20,825 jt; `paid_amount` Rp20,825 jt | 8 | 5 | 8 | 320 | Kritis | E-02, E-12 |
| R4-04 | AR | Kuitansi berbeda untuk deal yang sama, bersamaan | `_recalc_invoice` menimpa `items/paid` hasil baca lama | 5×Rp10 jt: kas dan GL +Rp50 jt, AR terbayar +Rp20 jt (*lost update* Rp30 jt) | 8 | 4 | 8 | 256 | Tinggi | E-17 |
| R4-05 | AR | Dua pelunasan penuh bersamaan | Guard "melebihi sisa" membaca sisa sebelum yang lain menulis | Kas Rp1,43 M untuk sisa Rp715 jt; kelebihan tidak jadi titipan; 2 event `payment.paid_off` | 8 | 3 | 8 | 192 | Tinggi | E-17 |
| R4-06 | AR | Klik ganda/retry POST kuitansi | Tidak ada Idempotency-Key; header diabaikan | 2 kuitansi resmi (KWT/2026/0131, 0132); AR dan GL dobel | 8 | 6 | 7 | **336** | Kritis | E-02 (baru) |
| R4-07 | GL | Satu event diproses 2× / `post_journal` paralel | Dispatcher tanpa klaim atomik; cek `source_event` lalu insert; indeks tidak unik | 2 jurnal per event (1l); 5 paralel → 5 jurnal (1m) | 8 | 5 | 7 | 280 | Kritis | E-02 |
| R4-08 | BF | Bayar booking fee 2× paralel | `booking_fee.pay` tanpa guard atomik | 2 kuitansi; titipan Rp10 jt untuk BF Rp5 jt | 7 | 5 | 6 | 210 | Tinggi | E-17 |
| R4-09 | Sales | Klik ganda "Booking" | `book_deal` cek status di Python, update by id | 2 event `deal.booked`, 2 tugas, 2 aktivitas. AR dan komisi selamat karena dedup aplikasi | 4 | 6 | 8 | 192 | Sedang | E-08 |
| R4-10 | Konversi | Konversi pembeli paralel (manual + handler otomatis) | Kontrak dilindungi indeks unik, tetapi pajak dan jadwal tidak | HTTP [500, 200, 500]; **6 `tax_records`** (dobel); 4 event `ar.schedule_created`; counter kontrak terbakar 3 | 7 | 3 | 8 | 168 | Tinggi | E-04, E-01 |
| R4-11 | Sales | Satu lead, 2 unit paralel | Batas `max_active_per_lead` dihitung sebelum insert | 2 deal aktif dengan batas 1 | 4 | 3 | 8 | 96 | Rendah | — |
| R4-12 | Lead | Redelivery Meta bersamaan | `DuplicateKeyError` (uq_leads_phone) diklasifikasi *transient* | HTTP 202 + 2 entri "Gagal Masuk" palsu; lead tetap 1 | 3 | 6 | 3 | 54 | Rendah | E-14 |
| R4-13 | Lead | Orang sama, kampanye baru | Dedup mengembalikan `duplicate=true` tanpa mencatat sentuhan baru | Atribusi kampanye kedua hilang; CPL/ROAS salah | 5 | 6 | 9 | 270 | Sedang | E-14, E-15 |
| R4-14 | WA | Redelivery WA inbound bersamaan (wamid sama) | Pesan unik per wamid, tetapi percakapan dibuat dengan *find-or-insert* tanpa indeks unik | 1 pesan, **2 percakapan** (1 yatim), 2 `wa_webhook_events` gagal | 4 | 5 | 7 | 140 | Sedang | — |
| R4-15 | Bank | Dua transfer sah identik dalam satu mutasi | Fingerprint = tanggal+nominal+keterangan, tanpa nomor urut baris | Transfer kedua dianggap `unchanged`; Rp5 jt tidak tercatat. Impor paralel → 500 | 7 | 5 | 9 | 315 | Tinggi | E-37 (sejenis) |
| R4-16 | AR | Gagal sesudah `_recalc_invoice`, sebelum kuitansi | Urutan tulis salah + tanpa transaksi | AR terbayar naik Rp25 jt tanpa kuitansi; retry menambah lagi. AR lebih saji Rp25 jt | 8 | 3 | 8 | 192 | Tinggi | E-17 |
| R4-17 | Konversi | Gagal sesudah kontrak dibuat | Idempotensi "sudah jadi pembeli → return" melewati langkah sisa | Lead macet di "booking", tanpa `lead.converted`, tanpa tugas KYC/biaya | 6 | 3 | 7 | 126 | Sedang | — |
| R4-18 | Batal | Gagal saat refund BF dalam pembatalan | Rantai pembatalan tanpa transaksi/kompensasi | Deal batal, unit lepas, titipan Rp5 jt tertahan; retry batal → 400 | 7 | 3 | 6 | 126 | Tinggi | — |
| R4-19 | Event | Handler B gagal → retry menjalankan ulang handler A | Retry per event, bukan per handler | Handler A jalan 3× (notifikasi 3×) | 5 | 5 | 8 | 200 | Sedang | E-02 |
| R4-20 | Pajak | Replace jadwal AR sesudah PPN disetor | `create_ar_for_deal(replace=True)` → `tax_records.delete_many` | PPN Rp102 jt diakru dan disetor 2×; 2 jurnal menunjuk catatan terhapus | 9 | 4 | 9 | **324** | Kritis | E-04 |
| R4-21 | Sweeper | Reservasi kedaluwarsa dengan BF sudah dibayar | Sweeper set `expired` (di luar enum) dan unit `available` tanpa membersihkan pengikat; `bf.cancel` return bila paid | Titipan Rp5 jt tertahan tanpa notifikasi/tugas; lead tetap "booking"; unit membawa nama pembeli lama | 7 | 5 | 8 | 280 | Tinggi | E-10 |
| R4-22 | Sweeper | Booking bersamaan dengan sweeper kedaluwarsa | Hold ditegakkan hanya oleh sweeper; keduanya update by id | Deal punya AR dan komisi, tetapi status `expired` dan unit `available` (`booked_by_deal` masih terisi) → **risiko jual ganda** | 9 | 3 | 8 | 216 | Tinggi | E-10, E-08 |
| R4-23 | Denda | Klik ganda "Tagih denda" | Cek-lalu-tulis; `source_event` per (deal, item, periode) dicek non-atomik | 4-1400 Cr Rp25 jt, AR hanya 1 item denda Rp12,5 jt | 6 | 5 | 8 | 240 | Tinggi | E-03, E-02 |
| R4-24 | WA | Run pengingat WA bersamaan (tombol "Jalankan" + jadwal, atau 2 worker) | Kirim dulu, catat kemudian; indeks unik hanya menahan catatan | 45 kandidat → 90 pesan; laporan run berkata "dilewati" | 6 | 4 | 5 | 120 | Sedang | — |
| R4-25 | Lead | Tick retry capture bersamaan | Tanpa klaim baris | Baris diproses 2×; dampak kecil | 2 | 4 | 5 | 40 | Rendah | — |
| R4-26 | GL | Posting jam 00:00–06:59 WIB tanggal 1 | Stempel UTC dibandingkan sebagai string; guard periode memakai WIB | Jurnal "Desember" muncul di laba-rugi November yang **sudah ditutup** | 7 | 3 | 9 | 189 | Tinggi | E-05 |
| R4-27 | Nominal | Nominal ekstrem | Tidak ada batas atas; int64 overflow | Titipan ~Rp1 kuadriliun diterima; 2^63 → 500 dan nomor terbakar | 5 | 2 | 6 | 60 | Sedang | — |
| R4-28 | Mkt fee | `amount: 0` pada bayar fee | `int(amount) if amount else remaining` (0 dianggap falsy) | Membayar penuh Rp3 jt | 6 | 3 | 7 | 126 | Sedang | — |
| R4-29 | AP | Retensi 150% | Tidak ada validasi retensi ≤ 100% | Net −Rp5 jt di-approve; jurnal gagal diam-diam (event `failed`) | 6 | 2 | 5 | 60 | Sedang | E-46 |
| R4-30 | Pajak | Pembulatan | `round()` Python = banker's rounding | Selisih ±Rp1 PPN/PPh vs half-up | 3 | 6 | 9 | 162 | Rendah | E-45 |
| R4-31 | AR | Skema 99%; jatuh tempo bulanan dekat tengah malam | Skema dinormalisasi diam-diam; tanggal dasar UTC | 30+69% → 300 jt/700 jt; jatuh tempo 6 Feb WIB (bukan ±5 Mar) | 5 | 3 | 8 | 120 | Sedang | E-33 |
| R4-32 | Lead | Digit full-width | Normalisasi tanpa NFKC | `+62０８１２…` tersimpan, tidak didedup | 2 | 2 | 8 | 32 | Rendah | — |
| R4-33 | Legal | Jalur lama PPJB/AJB lalu pembatalan kontrak | Dua jalur legal; pembatalan tidak tahu AJB jalur lama | Rumah ber-AJB kembali jadi `available`; deal `cancelled` tetapi `legal_stage=ajb` | 10 | 3 | 7 | 210 | Kritis | E-06 |
| R4-34 | Legal | BAST dibatalkan lalu ajukan pembatalan kontrak | Guard membaca `status`, field-nya `state` | Pembatalan buntu (400) | 5 | 3 | 2 | 30 | Sedang | E-09 |
| R4-35 | GL | Hapus kuitansi di periode tertutup | `force_delete` menghapus jurnal fisik | 2-1400 Desember (tertutup) berubah Rp40 jt; 0 jurnal pembalik | 9 | 3 | 5 | 135 | Tinggi | E-16 |
| R4-36 | Impor | Re-impor ekspor basi | Impor = "tulis semua kolom", tanpa versi | Revisi harga admin (Rp500 jt → Rp577 jt) kembali ke Rp500 jt tanpa peringatan | 7 | 4 | 9 | 252 | Tinggi | E-23 (varian) |
| R4-37 | Impor | Harga negatif di Excel batch | Validator tanpa batas bawah | Unit A-R4N3 harga −5 tertulis | 5 | 2 | 7 | 70 | Sedang | E-35 |
| R4-38 | Impor | JSON unit masterplan dengan duplikat di batch | Dry-run tidak cek duplikat intra-batch; `insert_many` berurutan | Dry-run "valid 4" → commit 500; 2 tertulis, sisanya hilang | 5 | 3 | 4 | 60 | Sedang | E-14 (pola) |
| R4-39 | Impor | Impor lead JSON dengan duplikat | Sama dengan R4-38 | 500; A dan B tertulis, C hilang | 4 | 4 | 4 | 64 | Sedang | E-14 |
| R4-40 | Deteksi | Rekonsiliasi tidak mencakup subledger utama | Cek hanya 2-1100/1200/1400/1450/1600 + TB | Kerusakan R4-02/03/04/05/06/07/16/23 lolos | — | — | — | (menaikkan D) | Tinggi | E-03 |
| R4-41 | Platform | Mongo standalone; scheduler tanpa *leader lock* | Compose `mongo:7` tanpa replica set; `start_scheduler()` di tiap proses | Transaksi mustahil; bila worker > 1 semua job ganda (O R4-07/23/24 naik ke 8–9) | — | — | — | (pengali O) | Tinggi | E-02, E-24 |

---

## 4. Akar masalah bersama (teknis → desain → proses)

Hampir semua R4 jatuh ke lima pola. Detail per eksperimen di §5 merujuk ke pola ini (AK-1..AK-5).

| Kode | Teknis | Desain | Proses |
|---|---|---|---|
| **AK-1: Cek-lalu-tulis tanpa constraint** | `find_one` → logika Python → `update_one({"id": x}, {"$set": ...})` atau `insert_one`. Di antaranya ada banyak `await`, dan coroutine lain bisa menyela di setiap `await`. Contoh: `gl_engine.post_journal` (127-182), `finance_ap.approve/pay` (33-111), `finance_commission` (23-110), `marketing_fee.pay_fee` (184-218), `booking_fee.pay` (102-152), `deals_router.book_deal` (404-430), `late_fee_engine.apply` (269-330) | Keunikan dan transisi status dianggap aturan aplikasi, bukan invarian data. Indeks `(org_id, source_event)` sengaja tidak unik | Tidak ada uji konkurensi di suite. Pengujian berurutan selalu hijau, sehingga docstring seperti "tidak pernah dobel" (router denda) dipercaya tanpa bukti paralel |
| **AK-2: Akumulator ditulis ulang** | `paid = bill.paid + amount` lalu `$set`; `_recalc_invoice` menulis ulang seluruh `items` dari salinan lama | Subledger menyimpan *saldo turunan* yang bisa basi, bukan *ledger entri* yang bisa dijumlah ulang | Tidak ada invarian "Σ kuitansi = AR terbayar" di rekonsiliasi |
| **AK-3: Alur multi-dokumen tanpa atomisitas** | `apply_receipt`, `customer_convert.convert`, `deal_cancel.cancel` menulis 3–8 koleksi berurutan; gagal di tengah meninggalkan setengah | Tidak ada transaksi (standalone), tidak ada saga/kompensasi, tidak ada *outbox*. Idempotensi kasar ("kontrak ada → selesai") malah mengunci keadaan setengah jadi | Deploy dan runbook tidak menyebut replica set; tidak ada pemantauan "alur setengah jadi" |
| **AK-4: Tidak ada idempotensi permintaan** | Header `Idempotency-Key` diabaikan; tidak ada `client_ref` di endpoint uang | Pola `offline_intake` (indeks unik `(org_id, kind, client_ref)`) hanya untuk lapangan, BAST, dan retensi subkon | Asumsi "frontend men-disable tombol" dipakai sebagai kontrol. Itu tidak menahan retry jaringan, dua tab, atau dua pengguna |
| **AK-5: Waktu dan versi tidak eksplisit** | Stempel UTC dibandingkan sebagai string untuk laporan, sementara guard periode memakai WIB; impor tanpa versi dokumen | Tidak ada field `business_date`/`period` yang tegas; tidak ada `version` pada master yang bisa diedit massal | Tutup buku tidak "membekukan" data (mutasi mundur dan hapus fisik masih bisa) |

---

## 5. Detail per eksperimen

Format setiap butir: **Hipotesis → Setup → Aksi → Hasil → Vonis**, lalu kemungkinan, deteksi, dampak, akar masalah, kontrol ideal, dan perbaikan konkret.

### 5.1 Konkurensi dan klik ganda (eksperimen 1)

#### R4-06: Retry/klik ganda kuitansi (Kritis, RPN 336). Terbukti

- **Hipotesis:** POST kuitansi yang dikirim ulang (retry jaringan atau klik ganda) membuat kuitansi kedua.
- **Setup:** deal cash bertahap aktif, sisa AR besar. Header `Idempotency-Key: same-key` dikirim pada kedua permintaan.
- **Aksi:** dua `POST /api/finance/receipts` identik (Rp7.777.777, `proof_file_ids` sama) dikirim bersamaan.
- **Hasil:** keduanya 200, terbit KWT/2026/0131 dan KWT/2026/0132. AR terbayar dan kredit 2-1400 masing-masing bertambah 2 × Rp7.777.777. Header diabaikan.
- **Vonis:** **Terbukti.**
- **Kemungkinan:** tinggi.
  - Kasir mengunggah bukti (file besar) lewat jaringan lambat lalu menekan ulang.
  - Proxy/Caddy me-*retry* koneksi yang terputus.
  - Dua admin memproses bukti transfer yang sama dari dua tab.
  - Tombol yang di-*disable* saat `busy` hanya menahan klik kedua di tab yang sama.
- **Deteksi:** rendah. Rekonsiliasi GL vs subledger tetap seimbang karena keduanya sama-sama dobel. Hanya pembeli yang melihat dua kuitansi, atau audit bukti transfer.
- **Dampak:**
  - Kuitansi resmi ganda, yaitu dokumen legal yang bisa dipakai pembeli sebagai bukti lunas.
  - AR lebih saji, pengingat WA berhenti terlalu cepat, dan komisi bisa terpicu dini.
- **Akar masalah:** AK-4, lalu AK-1.
- **Kontrol ideal:**
  - **Kunci idempotensi.** Klien mengirim `Idempotency-Key` per niat. Server menyimpan *(kunci, hash payload, respons)* dengan indeks unik dan mengembalikan respons yang sama untuk retry. Kunci yang sama dengan payload berbeda → 422. Kunci yang masih diproses → 409.
    - Rujukan: Stripe, https://docs.stripe.com/api/idempotent_requests dan https://stripe.com/blog/idempotency
    - Rujukan: IETF `draft-ietf-httpapi-idempotency-key-header`, https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
  - **Kunci bisnis kedua:** `(org_id, deal_id, proof_file_id)` unik untuk kuitansi dari bukti transfer. Satu bukti = satu kuitansi.
- **Perbaikan konkret:**
  1. Generalisasi `offline_intake.begin/commit` menjadi dependency FastAPI `idempotent(kind)`. Dependency ini membaca header `Idempotency-Key`, atau `client_ref` di body, lalu memakai indeks unik `uq_offline_intake_ref` yang sudah ada. Pasang di:
     - `POST /finance/receipts`
     - `/booking-fee/*/pay`
     - `/finance/ap/*/pay`
     - `/finance/commissions/*/{approve,pay}`
     - `/marketing-fee/*/pay`
     - `/collections/*/late-fee`
     - `/deals/*/book`
     - `/customers/convert`
  2. Indeks unik parsial `receipts (org_id, proof_file_ids.0)` dengan `partialFilterExpression: {status: {$ne: "void"}}`.
  3. Frontend membuat UUID per buka-dialog (bukan per klik) dan mengirimnya di header.

#### R4-04 dan R4-05: Lost update AR dan guard kelebihan bayar ditembus (Tinggi). Terbukti, E-17

**R4-04**
- **Hipotesis:** kuitansi berbeda untuk deal yang sama yang tiba bersamaan saling menimpa saldo AR.
- **Setup:** satu deal aktif.
- **Aksi:** 5 kuitansi Rp10 jt dikirim paralel.
- **Hasil:**
  - 5 × 200, nomor unik (KWT/2026/0120–0124).
  - Kas dan kredit 2-1400 +Rp50 jt, tetapi `ar_invoices.paid` dan Σ`items.paid` hanya +Rp20 jt. **Rp30 jt hilang dari subledger.**

**R4-05**
- **Hipotesis:** dua pelunasan penuh bersamaan sama-sama lolos guard "melebihi sisa".
- **Aksi:** 2 kuitansi masing-masing sebesar sisa (Rp715 jt) dikirim paralel.
- **Hasil:**
  - Keduanya 200. Kas Rp1,43 M; AR `paid` Rp720 jt (status `paid`).
  - Saldo titipan 0: kelebihan Rp715 jt **tidak** dicatat sebagai titipan.
  - Kewajiban kontrak 2-1400 Rp1,435 M; 2 event `payment.paid_off`.

**Bersama**
- **Vonis:** terbukti.
- **Kemungkinan:**
  - Sedang–rendah untuk kuitansi berbeda bersamaan (pencocokan mutasi bank otomatis + input kasir, atau dua kasir).
  - Untuk pelunasan ganda, skenario realistisnya adalah klik ganda pada "Lunasi" (lihat R4-06).
- **Deteksi:** rekonsiliasi app **tidak** memeriksa AR vs kuitansi. Pemeriksaan independen kami menemukan 4 deal selisih, Σ|selisih| Rp795 jt (§5.8).
- **Dampak:** AR, aging, dan pengingat WA salah. Kelebihan bayar tidak jadi kewajiban refund, sehingga ada uang pembeli yang tidak tercatat sebagai utang.
- **Akar masalah:** AK-2 (`_recalc_invoice`, `finance_engine.py:489-501`, menulis ulang `items` dari salinan yang dibaca sebelum `await`), lalu AK-1.
- **Kontrol ideal:**
  - Pembaruan atomik di server (`$inc`), atau konkurensi optimistis dengan field `version` dan `update_one({id, version: v}, {$set:…, $inc:{version:1}})`, ulangi bila `modified_count == 0`.
    - https://www.mongodb.com/docs/manual/core/write-operations-atomicity/
    - https://www.mongodb.com/docs/manual/reference/operator/update/inc/
    - https://martinfowler.com/eaaCatalog/optimisticOfflineLock.html
  - Lebih baik lagi: AR terbayar **diturunkan** dari ledger alokasi (`receipt_allocations`), bukan disimpan sebagai saldo.
- **Perbaikan konkret:**
  1. `apply_receipt` mengalokasikan per item dengan `update_one({"id": inv_id, "version": v, "items.<i>.paid": old}, {"$inc": {"items.<i>.paid": alloc, "paid": alloc, "version": 1}})` dan mengulang bila gagal.
  2. Cek "melebihi sisa" dilakukan di filter update yang sama (`paid: {$lte: total - alloc}`), bukan sebelum update.
  3. Kelebihan dihitung **setelah** alokasi atomik dan dibukukan ke titipan.

#### R4-01, R4-02, R4-03, R4-08: Pembayaran/approve keluar dan masuk ganda (Kritis/Tinggi). Terbukti, E-02, E-17, E-12, E-34

| Uji | Aksi paralel | Hasil |
|---|---|---|
| 1g, AP approve (net Rp20 jt) | 2× approve | 2 × 200. 2 event `ap.approved`. 3 jurnal Cr 2-1100 = **Rp60 jt** (satu `source_event` terposting 2×, ditambah event kedua) |
| 1h, AP bayar | 2× bayar sebesar net | 2 × 200. 2 `payments_out` (**Rp40 jt keluar**). Bill `paid` Rp20 jt (lost update). 4 jurnal; kas 1-1201 Cr **Rp80 jt**; 2-1100 bersaldo **debit** Rp20 jt |
| 1i, komisi Rp35,4 jt | 2× approve, lalu 2× bayar | 2 event approved, 2 event paid. Beban 6-1100 Dr dan kas Cr **Rp70,8 jt**. 2-1600 bersih 0, sehingga rekonsiliasi 2-1600 **hijau** |
| 1j, marketing fee net Rp20,825 jt | 2× bayar | 2 × 200. 2 `payments_out` **Rp41,65 jt**. `paid_amount` Rp20,825 jt, status `paid`. 2 jurnal (`mfee.pay:<uuid>` berbeda) |
| 1n, booking fee Rp5 jt | 2× bayar | 2 × 200. 2 kuitansi; titipan **Rp10 jt**; invoice `paid` Rp5 jt |

- **Hipotesis:** transisi status (approve/pay) dan akumulator tanpa syarat atomik bisa dijalankan 2×.
- **Vonis:** terbukti untuk kelima jalur.
- **Kemungkinan:** sedang. Finance sering memproses batch pembayaran di jaringan kantor. Klik ganda, retry, atau dua staf finance memproses tagihan yang sama dari antrean bersama.
- **Deteksi:**
  - AP: rekonsiliasi 2-1100 merah (selisih +Rp175 jt agregat) tetapi tidak menunjuk tagihan.
  - Komisi dan fee: **tidak terdeteksi**, karena beban dan kas sama-sama dobel dan utang tetap nol.
  - BF: 2-1450 merah, agregat.
- **Dampak:**
  - Bila `payments_out` dipakai sebagai instruksi transfer atau dasar voucher kas, uang benar-benar keluar 2×.
  - Kalau tidak keluar 2×, buku kas lebih kecil dari bank dan beban lebih saji.
  - Bukti potong PPh untuk komisi atau fee bisa ganda.
- **Akar masalah:**
  - AK-1: `approve_*` cek `status == "pending"` di Python lalu `update_one({"id": …})` tanpa syarat status.
  - AK-2: `paid + amount`.
  - Kunci idempotensi jurnal dari UUID baru per panggilan (`mfee.pay:`), bukan kunci bisnis.
- **Kontrol ideal:**
  - **Compare-and-set** untuk setiap transisi status. Event/jurnal hanya dibuat bila transisi benar-benar terjadi.
  - Tambah idempotency key (R4-06) dan indeks unik pada kunci bisnis pembayaran.
  - Rujukan: https://www.mongodb.com/docs/manual/core/index-unique/ dan https://www.mongodb.com/docs/manual/core/index-partial/
- **Perbaikan konkret:**

  ```python
  # finance_ap.approve_ap_bill / finance_commission.approve/pay / booking_fee.pay
  res = await db.ap_invoices.update_one(
      {"id": bill_id, "org_id": org, "status": "pending_approval"},
      {"$set": {"status": "approved", "approved_by": actor, "approved_at": now}})
  if res.modified_count != 1:
      raise HTTPException(409, "Tagihan sudah diproses oleh permintaan lain.")
  await emit("ap.approved", ...)   # hanya pemenang yang emit
  ```

  - Pembayaran parsial: `update_one({"id": b, "paid": {"$lte": net - amt}}, {"$inc": {"paid": amt}})` lalu insert `payments_out` dengan `idempotency_key` unik.
  - Untuk jurnal, kunci bisnis deterministik: `mfee.pay:<fee_id>:<payment_id>`, dengan `payment_id` dari kunci idempotensi.

#### R4-07: Jurnal GL ganda per `source_event` (Kritis, RPN 280). Terbukti, E-02

- **Hipotesis:** `dispatch_pending` dan `post_journal` tidak aman bila dijalankan bersamaan.
- **1l:**
  - **Setup:** satu event `ap.approved` pending.
  - **Aksi:** `dispatch_pending()` dipanggil 2× bersamaan.
  - **Hasil:** 2 jurnal dengan `source_event` sama.
- **1m:**
  - **Aksi:** 5 `post_journal` paralel dengan `source_event` sama.
  - **Hasil:** **5 jurnal**. Kontrol berurutan: 1.
- **Vonis:** terbukti.
- **Kemungkinan:** sedang, **bahkan dengan 1 worker**.
  - `dispatch_pending` dipanggil tick 8 detik **dan** ±28 titik inline sesudah request (`grep dispatch_pending(` di luar tes, di luar definisinya).
  - Request yang memanggil dispatch inline bisa bertepatan dengan tick. Di 2 worker atau lebih, setiap tick bertabrakan (R4-41).
- **Deteksi:** hanya akun yang direkonsiliasi. Pemeriksaan independen menemukan **7 kunci, 10 jurnal kelebihan, Rp277.993.824**.
- **Akar masalah:**
  - AK-1: `gl_engine.py:127-131` `find_one` lalu `insert_one` di :182; indeks `(org_id, source_event)` tidak unik.
  - `engine.py:638-653` membaca `pending` → menjalankan handler → baru set `dispatched`, tanpa klaim.
- **Kontrol ideal:**
  - **Konsumen idempoten** dan **outbox transaksional**: event diklaim atomik (`pending → processing` + `lease_until`). Efek samping punya kunci unik di DB, sehingga eksekusi kedua gagal sebagai "sudah ada".
    - https://microservices.io/patterns/communication-style/idempotent-consumer.html
    - https://microservices.io/patterns/data/transactional-outbox.html
- **Perbaikan konkret:**
  1. Migrasi: cari `source_event` kembar, balik kelebihan dengan jurnal koreksi (jangan hapus), lalu buat `create_index([("org_id",1),("source_event",1)], unique=True, partialFilterExpression={"source_event": {"$type": "string"}})`.
  2. Di `post_journal`, tangkap `DuplicateKeyError` dan kembalikan jurnal yang ada.
  3. Di `dispatch_pending`, klaim tiap event:

     ```python
     ev = await db.events.find_one_and_update(
         {"status": "pending", "$or": [{"lease_until": None}, {"lease_until": {"$lt": now}}]},
         {"$set": {"status": "processing", "lease_until": now + 60s, "worker": wid}},
         sort=[("created_at", 1)], return_document=AFTER)
     ```

#### R4-09, R4-10, R4-11: Booking, konversi, dan batas lead paralel (Sedang/Tinggi/Rendah). Terbukti

**R4-09, 1e (klik ganda Booking)**
- **Hasil:** 2 × 200; 2 `deal.booked`, 2 tugas, 2 aktivitas. AR 1 dan komisi 1, karena dedup aplikasi menahan saat handler berjalan berurutan. `tax_records` 3 (normal).
- **Akar:** `book_deal` (`deals_router.py:404-430`) cek status di Python lalu update by id. Event sudah di-emit oleh kedua request.

**R4-10, 1f dan 3c (konversi paralel 3×)**
- **Hasil:**
  - HTTP [500, 200, 500]. Akar 500: `DuplicateKeyError` pada `uq_contract_deal`. Indeks unik **bekerja** tetapi tidak ditangani, jadi pengguna melihat 500.
  - Kontrak 1 dan customer 1, tetapi **`tax_records` 6** (pajak dobel) dan 4 event `ar.schedule_created`.
  - Counter kontrak terbakar 3 untuk 1 kontrak (counter 27 vs 23 kontrak), sehingga ada celah nomor (relevan untuk audit nomor seri).
- **Kemungkinan:** rendah–sedang. `deal.booked` memicu `_h_convert_customer` otomatis sementara staf menekan "Jadikan Pembeli".

**R4-11, 1k-b (satu lead, 2 unit paralel)**
- **Hasil:** 2 × 200, sehingga 2 deal aktif walau `max_active_per_lead=1`. Permintaan ketiga berurutan → 409 (guard bekerja secara berurutan).

**Bersama**
- **Kontrol ideal:** constraint DB untuk invarian, compare-and-set untuk transisi. Untuk batas "≤ N aktif", gunakan dokumen penghitung per lead: `update_one({lead_id, active: {$lt: N}}, {$inc: {active: 1}})`.
- **Perbaikan:**
  - `book_deal`: `update_one({"id": d, "status": "reserved"}, {"$set": {"status": "booked"}})`, emit hanya bila `modified_count == 1`.
  - `convert`: tangkap `DuplicateKeyError` dan kembalikan 200 "sudah dikonversi". Buat `tax_records` dengan indeks unik `(org_id, deal_id, kind, schedule_version)`.
  - Batas lead: penghitung atomik di `leads.active_deals`.

### 5.2 Retry dan redelivery (eksperimen 2)

Konteks Meta:
- Webhook Graph API dan WhatsApp Cloud API dikirim *at-least-once*. Notifikasi yang tidak dijawab 200 dengan cepat akan dicoba ulang, dan duplikasi bisa terjadi.
- Penerima wajib dedup berdasarkan id (`leadgen_id`, `wamid`).
- Rujukan:
  - https://developers.facebook.com/docs/graph-api/webhooks/getting-started/
  - https://developers.facebook.com/docs/whatsapp/cloud-api/guides/set-up-webhooks
- Endpoint `/wa` memakai tugas dengan timeout 4 detik. Kalau balasan ke Meta melambat, redelivery *bersamaan* dengan pemrosesan pertama itu realistis.

#### R4-12 dan R4-13: Webhook lead Meta (Rendah/Sedang). Terbukti, E-14

- **Hipotesis:** redelivery bersamaan menghasilkan lead ganda.
- **Hasil:**
  - Replay berurutan: didedup (`duplicate=true`), 1 lead. Bagus.
  - Redelivery bersamaan ×3:
    - HTTP [200, **202, 202**]: 1 lead, 1 capture event, 1 percakapan. Hipotesis lead ganda **terbantah** karena indeks `uq_leads_phone` menahan.
    - Tetapi dua `E11000` diklasifikasi **transient** dan masuk antrean "Gagal Masuk" sebagai 2 entri palsu (R4-12).
  - Orang yang sama dari **kampanye baru** dengan format lokal `081…`: `duplicate=True`, dan sentuhan kampanye baru tidak tercatat (R4-13).
- **Dampak:**
  - R4-12: antrean kegagalan berisik dan memakan waktu tim.
  - R4-13: atribusi multi-sentuh hilang, sehingga CPL/ROAS dan keputusan anggaran iklan bias ke kampanye pertama.
- **Akar masalah:**
  - `webhooks_router._capture` memperlakukan `DuplicateKeyError` sebagai `KIND_TRANSIENT`.
  - Desain dedup "kembalikan yang ada", bukan "catat sentuhan baru, tautkan ke lead yang ada".
- **Kontrol ideal:** *idempotent consumer*.
  - Dedup kunci pengiriman (`leadgen_id`) terpisah dari dedup identitas orang (HP).
  - Pengiriman duplikat → 200 tanpa efek.
  - Orang yang sama dengan kampanye berbeda → `lead_touches` baru.
- **Perbaikan:**
  - Di `_capture`, `except DuplicateKeyError` → muat lead yang ada, tulis `lead_capture_events` (sudah unik per `dedup_key`) dan `lead_touches {lead_id, campaign_id, ad_id, at}`, lalu kembalikan 200 `duplicate=true`.
  - Kategori `transient` hanya untuk error jaringan/timeout.

#### R4-14: WA inbound, wamid sama, bersamaan (Sedang). Terbukti

- **Hasil:**
  - Berurutan: didedup.
  - Bersamaan ×3: 1 pesan (indeks `uq_messages_wamid` bekerja), tetapi **2 percakapan** untuk satu kontak (satu yatim, unread 0), 2 kegagalan diantrekan, 2 `wa_webhook_events` gagal. HTTP semua 200.
- **Dampak:** percakapan ganda di inbox omni. Agen membalas dari thread yang salah, dan riwayat terpecah.
- **Akar masalah:** `wa_inbound._handle_message` (129-178) melakukan *find-or-insert* percakapan tanpa indeks unik `(org_id, channel, phone)`. Pesan unik, induknya tidak.
- **Perbaikan:**
  - Upsert atomik: `find_one_and_update({"org_id", "channel": "wa", "phone": p}, {"$setOnInsert": {...}}, upsert=True)` + indeks unik `(org_id, channel, phone)` (migrasi: gabungkan percakapan ganda).
  - `DuplicateKeyError` pada pesan → "sudah diproses", bukan gagal.

#### R4-15: Impor mutasi bank membuang transaksi sah (Tinggi, RPN 315). Terbukti, baru

- **Hipotesis:** fingerprint dedup bisa salah menganggap dua transaksi sah sebagai satu.
- **Setup:** file mutasi berisi **dua transfer sah identik**: tanggal, nominal Rp5 jt, dan keterangan sama, tanpa nomor referensi. Ini wajar untuk setoran tunai booking fee bernominal standar.
- **Hasil:**
  - Impor pertama: `new 2, unchanged 1`, tetapi di DB hanya **1** baris untuk tanggal itu. **Rp5 jt tidak tercatat**, tanpa peringatan.
  - Re-impor file sama: semua `unchanged` (kontrol positif).
  - Impor paralel file baru: [200, **500**] (`DuplicateKeyError` tidak ditangani), tanpa baris ganda.
- **Kemungkinan:** sedang. Bank Indonesia sering mencetak keterangan generik ("SETOR TUNAI", "TRSF E-BANKING CR"), dan booking fee/cicilan sering bernominal bulat yang sama.
- **Deteksi:** sangat rendah. Saldo akhir mutasi tidak dicocokkan dengan Σ baris.
- **Akar masalah:** `bank_import.py:123-129`: fingerprint = hash(tanggal, nominal, keterangan). Desainnya memakai dedup *konten*, bukan dedup *posisi*.
- **Kontrol ideal:**
  - Kunci dedup = (rekening, tanggal, nominal, keterangan, **nomor kemunculan ke-n dalam hari itu**), atau ID transaksi bank bila ada.
  - Tambah **cek saldo berjalan**: saldo awal + Σ mutasi = saldo akhir di file. Ini praktik standar rekonsiliasi bank.
- **Perbaikan:**
  - Hitung `occurrence = jumlah baris identik sebelumnya di file yang sama` dan masukkan ke fingerprint.
  - Simpan `statement_opening/closing_balance` per impor dan tolak bila Σ tidak cocok.
  - Tangkap `DuplicateKeyError` → `unchanged`.

### 5.3 Kegagalan parsial di tengah alur (eksperimen 3)

Prinsipnya: tanpa transaksi, setiap alur yang menulis lebih dari satu dokumen harus **urut-aman** (tulis dokumen "bukti" dulu, turunan belakangan) dan **bisa dilanjutkan** (idempotensi per langkah, bukan per alur).

#### R4-16: `apply_receipt` gagal sesudah AR diperbarui (Tinggi). Terbukti, E-17

- **Setup:** `fe.seq.next_number` di-*patch* agar gagal sekali. Panggilan ini terjadi **sesudah** `_recalc_invoice` (`finance_engine.py` ±557) dan sebelum `receipts.insert`.
- **Hasil:**
  - Panggilan pertama 500. AR `paid` naik dari Rp5 jt ke **Rp30 jt dengan 0 kuitansi**.
  - Kasir mengulang → 200 → AR `paid` Rp55 jt, 1 kuitansi Rp25 jt, 2-1400 Rp25 jt.
  - **AR lebih saji Rp25 jt** permanen; unit `payment_status` "partial".
- **Kemungkinan:** rendah (butuh timeout DB, restart deploy, atau error di tengah), tetapi deploy `update.sh` me-restart container saat jam kerja.
- **Kontrol ideal:**
  - Transaksi multi-dokumen MongoDB, yang **butuh replica set**: https://www.mongodb.com/docs/manual/core/transactions/ dan https://www.mongodb.com/docs/manual/core/transactions-production-consideration/
  - Sebelum itu tersedia: urutan aman + outbox.
- **Perbaikan:**
  1. Urutan: ambil nomor → insert `receipts` (status `posting`) → alokasi atomik AR (R4-04) → emit → set `posted`.
  2. Sweeper memperbaiki `receipts` yang macet di `posting`.
  3. Jangka menengah: replica set satu-node (`--replSet rs0` + `rs.initiate()`), lalu `async with await client.start_session() as s: async with s.start_transaction(): ...` untuk kuitansi, pembatalan, dan konversi. Panduan: https://www.mongodb.com/docs/manual/tutorial/convert-standalone-to-replica-set/

#### R4-17: Konversi gagal sesudah kontrak (Sedang). Terbukti

- **Setup:** `customer_convert._inherit_documents` di-*patch* gagal.
- **Hasil:**
  - 500, dengan kontrak dan customer sudah ada; lead stage "booking".
  - Retry → 200 `created:false` "Deal ini sudah menjadi pembeli — tidak ada yang dibuat ulang."
  - **Lead macet di "booking" selamanya.** 0 event `lead.converted`, 0 tugas KYC/biaya.
- **Akar masalah:** idempotensi tingkat alur (`convert` return dini bila kontrak ada, ±218-365) mengubah kegagalan sementara menjadi keadaan permanen. AK-3.
- **Kontrol ideal:** idempotensi **per langkah** (saga dengan status langkah) sehingga retry melanjutkan dari langkah yang belum selesai.
- **Perbaikan:**
  - Simpan `conversion_steps: {contract: done, customer: done, documents: pending, lead_stage: pending, tasks: pending}` di deal.
  - `convert` menjalankan langkah yang belum `done`. Setiap langkah idempoten (upsert berkunci).

#### R4-18: Pembatalan gagal saat refund BF (Tinggi). Terbukti

- **Setup:** `bf.refund` di-*patch* gagal.
- **Hasil:**
  - 500. Deal `cancelled`, unit `available` (pengikat bersih), **titipan Rp5 jt tetap**, invoice BF `paid`.
  - Retry batal → 400 "Deal berstatus 'cancelled' tidak bisa dibatalkan".
  - Pemulihan ada lewat `POST /api/booking-fee/deals/{id}/refund` → 200, titipan 0. Tetapi harus ada yang **sadar**: tidak ada tugas, notifikasi, atau penanda.
- **Akar masalah:** urutan `deal_cancel.cancel` (deal → unit → AR void → kontrak → kupon → refund) menaruh langkah uang **paling akhir** tanpa kompensasi. AK-3.
- **Perbaikan:**
  - Simpan `cancel_steps` seperti R4-17. Status deal `cancelling` sampai semua langkah selesai.
  - `cancel` bisa dipanggil ulang pada `cancelling`.
  - Pengecekan harian membuat tugas finance untuk titipan > 0 pada deal batal/kedaluwarsa (lihat juga R4-21).

#### R4-19: Retry event menjalankan ulang handler yang sudah sukses (Sedang). Terbukti

- **Setup:** dua handler tambahan pada satu event; B gagal 2×.
- **Hasil:** handler A jalan **3×** (notifikasi 6, seharusnya 2); status akhir `dispatched` sesudah retry 2.
- **Rantai nyata yang terdampak:**
  - `deal.booked` → [`_h_deal_booked`, `_h_convert_customer`, `_h_jobdesk`, `on_event`, `on_deal_booked`]
  - `payment.received` → [`_h_jobdesk`, `_gl_payment_received`]
  - Bila GL gagal (contoh nyata di DB uji: `ap.approved` gagal 3× dengan "Nilai debit/kredit tidak boleh negatif", lihat R4-29), tugas/notifikasi dari handler sebelumnya terulang.
- **Kontrol ideal:** catat status **per handler** (`events.handlers.<name> = done`) atau pisahkan event menjadi satu baris per (event, handler). Rujukan: outbox/idempotent consumer.
- **Perbaikan:** di `dispatch_pending`, lewati handler yang sudah `done` dan set `done` per handler sesudah sukses.

#### R4-20: Replace jadwal AR sesudah PPN disetor (Kritis, RPN 324). Terbukti, E-04

- **Setup:** deal dengan PPN Rp102 jt.
- **Aksi:** tandai PPN sudah disetor (jurnal akrual + setor), lalu `POST /finance/ar/{deal}/schedule` (replace), lalu bayar lagi.
- **Hasil:**
  - Catatan PPN lama **terhapus** (`old_ppn_record_still_exists: 0`); 3 catatan baru `pending`.
  - 2 jurnal menunjuk catatan yang sudah tidak ada.
  - Sesudah disetor ulang, ada 4 jurnal: akrual Rp102 jt ×2 dan setor Rp102 jt ×2.
- **Kemungkinan:** sedang–rendah. Restrukturisasi jadwal (ganti skema, diskon, KPR gagal → bertahap) wajar terjadi **sesudah** PPN atas uang muka disetor.
- **Deteksi:** hampir nol. Rekonsiliasi tidak menyentuh akun pajak.
- **Dampak:** PPN disetor ganda (kas keluar) atau SPT tidak cocok dengan buku. Faktur pajak sudah terbit, sehingga koreksi butuh faktur pengganti. *Mekanisme pajak perlu diverifikasi konsultan pajak.*
- **Akar masalah:** `create_ar_for_deal(replace=True)` (`finance_engine.py` ±390) memakai pola **hapus-lalu-tulis-ulang** pada data bersiklus hidup (pending → dilaporkan → disetor). AK-3 + AK-5.
- **Kontrol ideal:** dokumen pajak yang sudah dilaporkan atau disetor bersifat **immutable**. Perubahan dasar pengenaan menghasilkan **catatan selisih** (delta positif/negatif) dan, bila perlu, faktur pengganti. Prinsipnya sama dengan jurnal pembalik di akuntansi.
- **Perbaikan:**
  - `replace` hanya menghapus `tax_records` berstatus `pending` tanpa jurnal.
  - Untuk yang `reported/paid`, hitung `delta = baru − lama` dan buat catatan `adjustment` yang menautkan `supersedes`.
  - Indeks unik `(org_id, deal_id, kind, schedule_version)`.

### 5.4 Scheduler dan sweeper (eksperimen 4)

Konteks:
- APScheduler `max_instances=1, coalesce=True` hanya berlaku **di dalam satu scheduler**.
- `start_scheduler()` dipanggil di lifespan setiap proses (`engine.py:665-729`, `AsyncIOScheduler(timezone="UTC")`) tanpa kunci pemimpin. Lihat FAQ APScheduler tentang berbagi job antar-proses: https://apscheduler.readthedocs.io/en/3.x/faq.html
- Deploy sekarang: `--workers 1` (aman dari duplikasi tick, **tidak** aman dari dispatch inline atau tombol "Jalankan sekarang").

#### R4-21: Reservasi kedaluwarsa dengan BF sudah dibayar (Tinggi, RPN 280). Terbukti, E-10 + temuan baru

- **Aksi:** dua `reservation_expiry_sweeper()` bersamaan pada reservasi yang BF-nya sudah dibayar dan hold-nya lewat.
- **Hasil:**
  - Hanya satu yang mengekspirasi ([0, 1]), tanpa event ganda. Bagian ini aman.
  - Masalahnya:
    - `deals.status = "expired"`, yang **tidak ada di enum**.
    - Unit `available` tetapi masih membawa `reserved_by_deal`, `lead_name`, `lead_id`, `deal_id` pembeli lama.
    - **Titipan BF Rp5 jt tertahan** dengan 0 notifikasi dan 0 tugas.
    - Lead tetap "booking".
- **Dampak:** uang pembeli diam tanpa keputusan refund/hangus. Ada risiko sengketa konsumen. Unit "tersedia" menampilkan nama orang lain.
- **Akar masalah:** `engine_sweepers.py:13-26` hanya set dua field. `booking_fee.cancel` (162-168) return diam-diam bila sudah `paid`.
- **Kontrol ideal:**
  - Satu fungsi `release_unit()` dipakai semua jalur.
  - Kedaluwarsa reservasi berbayar **tidak otomatis**: bisa diperpanjang otomatis, atau membuat tugas "putuskan refund/hangus BF" ke finance dan sales.
- **Perbaikan:**
  - Sweeper melewati deal dengan BF `paid`, atau set `status: "cancelled", reason: "expired"` (enum) dan membuat tugas dan notifikasi.
  - `release_unit` membersihkan semua pengikat dengan filter `{"id": unit, "reserved_by_deal": deal_id}`.

#### R4-22: Booking vs sweeper kedaluwarsa (Tinggi). Terbukti deterministik

- **Acak (4 percobaan):** 4/4 aman. Tetapi booking **sesudah hold lewat dan sebelum sweeper jalan** → 200, karena hold hanya ditegakkan oleh sweeper.
- **Deterministik (latensi 100 ms di `booking_fee.cancel`):**
  - `book` → 200; AR dan komisi dibuat; `deal.booked` di-emit.
  - Lalu sweeper menimpa: deal **`expired`**, unit **`available`** dengan `booked_by_deal` masih terisi.
  - Unit bisa dijual lagi padahal pembeli punya jadwal AR dan komisi.
- **Kemungkinan:** rendah (jendela sempit, sweeper tiap 300 detik), tetapi dampaknya **jual ganda**.
- **Akar masalah:** AK-1. Sweeper membaca daftar lalu menulis by id; `book_deal` menulis by id. Keduanya tidak bersyarat pada status asal.
- **Kontrol ideal:** compare-and-set di kedua sisi, plus hold ditegakkan saat booking (`hold_until > now`).
- **Perbaikan:**
  - Sweeper: `update_one({"id": d, "status": "reserved", "hold_until": {"$lt": now}}, …)`; lanjutkan rilis unit hanya bila `modified_count == 1`.
  - `book_deal`: `update_one({"id": d, "status": "reserved", "hold_until": {"$gte": now}}, …)`, atau izinkan booking sesudah hold lewat hanya bila unit masih terikat ke deal itu.

#### R4-23: Klik ganda tagih denda (Tinggi). Terbukti, E-03 + E-02

- **Hasil:**
  - Denda Rp12,5 jt, 2 klik paralel → 2 × 200, **2 jurnal**: 4-1400 Cr **Rp25 jt**.
  - AR hanya 1 item denda Rp12,5 jt. Klik ketiga berurutan → 400 (benar).
  - Klaim docstring router "tidak pernah dobel" **terbantah untuk kasus paralel**.
- **Akar masalah:** `late_fee_engine.apply` (269-330) cek-lalu-tulis. `source_event` per (deal, item, periode `ts[:7]` UTC) dicek non-atomik; jurnal tidak unik (R4-07).
- **Perbaikan:**
  - Indeks unik jurnal (R4-07).
  - Insert dulu baris `late_fee_charges` dengan kunci unik `(org_id, deal_id, item_id, period)`, baru posting jurnal dan menambah item AR.
  - Periode dihitung WIB (R4-26).

#### R4-24: Run pengingat WA bersamaan (Sedang; Tinggi bila 2+ worker). Terbukti

- **Aksi:** `wa_reminder_engine.run()` 2× bersamaan. Di produksi setara dengan `POST /api/reminders/run` bersamaan dengan job harian 08:00 WIB, klik ganda tombol, atau 2 worker.
- **Hasil:**
  - 45 kandidat → **90 pesan ditulis** (setiap pembeli dapat 2 pesan); 45 catatan reminder.
  - Ringkasan run kedua "43 dilewati" walau pesannya **sudah terkirim**, jadi laporan menyesatkan.
- **Dampak:** pembeli diganggu, biaya template Meta dobel, dan risiko rating kualitas nomor WA turun.
- **Akar masalah:** `run` (417-495) **kirim dulu, catat kemudian** (`_record` 376-401). Indeks unik `wa_reminders.dedup_key` hanya menolak catatan.
- **Kontrol ideal:** *claim-before-send*. Insert baris `wa_reminders` (unik) berstatus `sending` **sebelum** kirim; hanya pemenang insert yang mengirim, lalu set `sent/failed`. Ini pola outbox.
- **Perbaikan:** tukar urutan di `run`. Untuk tombol manual, tambah kunci run per org (`find_one_and_update` dokumen `locks` dengan `lease_until`).

#### R4-25: Tick retry capture bersamaan (Rendah). Terbukti

- **Hasil:** kedua tick mencoba 4 baris yang sama. 2 `resolved`, 2 menjadi `open/data`. Tidak ada kerugian selain kerja ganda.
- **Perbaikan:** klaim per baris dengan `find_one_and_update` + lease.

### 5.5 Batas: tanggal, nominal, pembulatan, HP (eksperimen 5)

#### R4-26: Batas periode UTC vs WIB (Tinggi). Terbukti, E-05

- **Setup:** November 2026 ditutup lewat API (dengan override).
- **Hasil:**

| Kasus | Disimpan | Guard periode (WIB) | Masuk laporan |
|---|---|---|---|
| Jurnal otomatis 00:30 WIB 1 Des | `2026-11-30T17:30:00+00:00` | 2026-12 → diterima | **Laba-rugi November (tertutup)** |
| Jurnal manual via API dengan stempel `2026-11-30T17:00:00.000Z` (tengah malam WIB 1 Des) | sama | 2026-12 → 200 | **November** |
| Jurnal manual tanggal polos 30 Nov | — | 400 (benar) | — |
| Jurnal otomatis 23:30 WIB 30 Nov saat Nov tertutup | digeser ke "sekarang" + catatan memo | — | Desember |
| Kuitansi pada 00:30 WIB 1 Jan 2027 | nomor **KWT/2026/0174** | — | tahun nomor salah |

- **Laporan November yang sudah ditutup berubah** (`closed_nov_income_statement_changed: true`; jurnal Rp1.111.111 + Rp2.222.222).
- **Catatan jujur:**
  - Dialog jurnal manual GL (`frontend/src/components/gl/AddJournalDialog.js:57`) memakai `<input type="date">` + `new Date("YYYY-MM-DD").toISOString()`. Spesifikasi ECMAScript mem-parse tanggal-saja sebagai UTC, jadi dialog itu mengirim `…T00:00:00.000Z` dan **tidak** terkena kasus baris 2. Baris 2 mewakili klien API lain atau form yang mengirim tengah malam lokal. Rujukan: https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Date/parse
  - Yang terkena di produksi adalah **posting otomatis** dari aksi pengguna antara 00:00–06:59 WIB tanggal 1. Job terjadwal yang memposting (denda 09:30 WIB) berada di luar jendela.
  - Observasi tambahan, dari kode dan tidak diuji: `PaymentProofDialog.js:17` `today()` memakai tanggal UTC. Bukti bayar yang diunggah pembeli antara 00:00–06:59 WIB mendapat tanggal default **kemarin**.
- **Akar masalah:** AK-5.
  - Stempel waktu UTC dipakai sebagai "tanggal buku".
  - `gl_reports._date_query` membandingkan string.
  - `numbering._now()` UTC.
  - Guard periode memakai WIB, jadi ada tiga definisi berbeda.
- **Kontrol ideal:**
  - Pisahkan **waktu kejadian** (UTC, untuk audit) dari **tanggal buku** (`posting_date` = tanggal kalender di zona perusahaan, `period` = `YYYY-MM`).
  - Semua laporan, penomoran, dan guard memakai `period`. Periode tertutup menolak `period` itu di **satu** tempat (`post_journal`).
- **Perbaikan:**
  - Tambah `posting_date` dan `period` (WIB) di `post_journal` dan `numbering`.
  - Laporan memfilter `period`.
  - Migrasi mengisi `period` dari stempel lama dengan konversi WIB.
  - Untuk jurnal di bulan tertutup yang sudah terlanjur, **jangan diubah**; buat jurnal koreksi di periode terbuka.

#### R4-27, R4-28, R4-29: Nominal (Sedang). Terbukti

| Masukan | Hasil | Catatan |
|---|---|---|
| 0, −1 | 400 | Benar |
| 1,5 | 400 (pydantic int) | Benar |
| "1000" (string) | 200 | Koersi pydantic. Dapat diterima |
| 10^15 + `allow_overpay` | **200**, titipan ~Rp1 kuadriliun | R4-27: tanpa batas atas. Rekonsiliasi 2-1450 lalu tampil 999.999.18x.xxx.xxx |
| 2^63 | **500**, nomor kuitansi terbakar | R4-27: overflow int64 BSON |
| Sisa+1 tanpa centang titipan | 400 | Benar |
| Klaim AP negatif | 400 | Benar |
| Retensi AP 150% | Net **−Rp5 jt**, approve 200, **tanpa jurnal**; event `ap.approved` gagal 3× ("Nilai debit/kredit tidak boleh negatif") | R4-29. Kegagalan hanya terlihat di `events_failed` |
| Bayar marketing fee `amount: 0` | **Membayar penuh Rp3 jt**, status `paid` | R4-28: `marketing_fee.py` `amt = int(amount) if amount else remaining` (0 falsy) |

- **Kontrol ideal:** validasi domain di skema (`conint(gt=0, le=MAX_TXN)` dengan batas wajar per jenis, misalnya ≤ 2× harga unit untuk kuitansi); `None` ≠ `0`; retensi `0 ≤ r ≤ 100`; validasi sebelum mengambil nomor dokumen.
- **Perbaikan:**
  - `amt = remaining if amount is None else int(amount)`, dan tolak `amount <= 0`.
  - Pydantic `Field(gt=0, le=10**13)`.
  - Validasi `net > 0` pada pembuatan klaim AP.

#### R4-30 dan R4-31: Pembulatan, skema, dan jatuh tempo (Rendah/Sedang). Terbukti, E-45, E-33

- **Pembulatan.** `round()` Python memakai *round-half-even*: https://docs.python.org/3/library/functions.html#round

  | Harga | PPN app | PPN half-up | PPh app | PPh half-up |
  |---|---|---|---|---|
  | 1.234.567.950 | 135.802.474 | 135.802.475 | — | — |
  | 1.250.000.020 | — | — | 31.250.000 | 31.250.001 |

  Selisih ±Rp1 per transaksi. Kecil, tetapi bisa membuat faktur/SPT tidak cocok persis dengan e-Faktur/Coretax. **Aturan pembulatan resmi perlu dikonfirmasi konsultan pajak.** Gunakan `Decimal.quantize(..., rounding=ROUND_HALF_UP)` atau `ROUND_DOWN` sesuai ketentuan: https://docs.python.org/3/library/decimal.html
- **Dasar PPN.** Aplikasi menghitung PPN **di atas** harga (11% efektif = 12% × DPP 11/12 sejak 2025, PMK 131/2024; *verifikasi konsultan pajak*). Bila harga jual dipasarkan **termasuk** PPN, PPN seharusnya 11/111 dari harga: selisih sekitar Rp13,4 jt pada harga Rp1,23 M. Ini keputusan kebijakan yang perlu dikonfirmasi.
- **BPHTB.** Dihitung 5% × (NPOP − NPOPTKP Rp80 jt). NPOPTKP ditetapkan per daerah (UU 1/2022 HKPD), sehingga harus berupa konfigurasi per proyek/kabupaten. *Verifikasi.*
- **Skema 99%.** 30% + 69% **diam-diam diregangkan** menjadi 100% (Rp300 jt / Rp700 jt). Seharusnya ditolak, atau sisa 1% ditampilkan eksplisit.
- **Jatuh tempo bulanan.** Booking pada 00:30 WIB 1 Feb 2027 → jatuh tempo pertama `2027-02-05T17:30Z` (6 Feb WIB). Yang diharapkan sekitar 5 Maret. Tanggal dasar dihitung dari UTC (31 Jan), jadi "tanggal 5 berikutnya" jatuh di bulan yang sama.
- **Perbaikan:**
  - Validasi `abs(sum(pct) - 100) < 1e-9`, kalau tidak 400.
  - `_due_date` memakai tanggal WIB.
  - Pembulatan terpusat di satu helper `money.round_tax()`.

#### R4-32: Normalisasi HP (Rendah). Sebagian besar positif

- Delapan varian umum dinormalisasi dan didedup (kontrol positif).
- Digit full-width (`０８１２…`) tersimpan apa adanya sebagai `+62０８１２…`, tidak didedup, dan tidak bisa dihubungi.
- **Perbaikan:** `unicodedata.normalize("NFKC", s)` sebelum menyaring digit. Rujukan: https://unicode.org/reports/tr15/

### 5.6 Rantai pembalikan (eksperimen 6)

Prinsip akuntansi: entri yang sudah terposting **tidak dihapus**. Kesalahan dikoreksi dengan **jurnal pembalik/koreksi di periode terbuka**, dengan jejak audit. Rujukan:
- IAS 8 / PSAK 25 untuk koreksi kesalahan: https://www.ifrs.org/issued-standards/list-of-standards/ias-8-accounting-policies-changes-in-accounting-estimates-and-errors/
- Kewajiban menyimpan pembukuan 10 tahun (UU KUP Pasal 28). *Verifikasi konsultan.*

#### R4-33: Rumah ber-AJB kembali jadi stok (Kritis). Terbukti, E-06

- **Aksi:**
  1. Jalur lama `POST /deals/{id}/ppjb` dan `/ajb` → 200, unit `sold`.
  2. `contract.legal` tidak tahu AJB itu.
  3. Ajukan pembatalan kontrak → 200.
  4. Diputuskan oleh `finlead` (finance manager). Superadmin tidak bisa memutus pengajuannya sendiri karena pemisahan tugas bekerja (positif).
- **Hasil:** unit **`available`** (`sold_at` dan `sold_by_deal` null); deal `cancelled` dengan `legal_stage: ajb`, `ajb_number: AJB/2026/0001` masih menempel.
- **Dampak:** rumah yang **sudah berpindah hak** secara akta bisa dijual lagi. Ini risiko hukum terbesar di daftar.
- **Akar masalah:** dua jalur legal hidup berdampingan. Guard pembatalan membaca model baru (`contract.legal`) saja. AK-3 + desain status tersebar (E-08).
- **Kontrol ideal:** satu sumber kebenaran untuk status legal. Pembatalan menolak bila **salah satu** sumber menunjukkan AJB/BAST.
- **Perbaikan:**
  - Guard di `cancellation_engine.blocks` memeriksa `deals.legal_stage in ("ajb", "bast")` dan `units.status == "sold"`.
  - Pensiunkan atau alihkan endpoint `/deals/{id}/ppjb|ajb` ke `contract.legal`.
  - Migrasi: daftar deal dengan `legal_stage=ajb` tetapi unit tidak `sold`.

#### R4-34: BAST dibatalkan tetapi pembatalan kontrak tetap terblokir (Sedang). Terbukti, E-09

- **Kontrol positif:** BAST ganda paralel dengan `client_ref` sama → [409, 200], 1 dokumen.
- **Hasil:**
  - BAST dibatalkan (`state: cancelled`).
  - Pengajuan pembatalan kontrak → 400 "Rumah sudah diserahterimakan (BAST/2026/0001). Batalkan BAST lebih dahulu…", padahal BAST sudah dibatalkan.
- **Akar masalah:** `cancellation_engine.blocks` (146-176) membaca `unit_handovers.status`, sementara field-nya `state`.
- **Perbaikan:** baca `state` dan abaikan `cancelled`. Tambah uji regresi.

#### R4-35: Hapus kuitansi di periode tertutup (Tinggi). Terbukti, E-16

- **Aksi:** kuitansi Rp40 jt, Desember ditutup (override), lalu `DELETE` kuitansi.
- **Hasil:**
  - 200. Jurnal kuitansi **dihapus fisik** (1 → 0), **0 jurnal pembalik**.
  - Saldo 2-1400 Desember yang sudah ditutup berubah **Rp40 jt**.
  - Rekonsiliasi menandai 2-1400 −Rp40 jt (terdeteksi agregat).
  - Desember dibuka kembali sesudah uji.
- **Akar masalah:** `force_delete.delete_receipt` (133-194) memakai `delete_many` pada `journal_entries` dan tidak memeriksa periode.
- **Kontrol ideal:** *void + reversal*. Kuitansi diberi status `void` (nomor tetap terpakai). Jurnal pembalik dibuat dengan tanggal di periode terbuka dan menunjuk `reverses: <entry_no>`. Periode tertutup menolak semua mutasi pada `period` itu.
- **Perbaikan:**
  - Ganti `delete_receipt` dengan `void_receipt` → `gl.reverse_journal(entry_id, date=today_wib)`.
  - `force_delete` hanya boleh untuk data uji/draf tanpa jurnal.

### 5.7 Impor dan ekspor (eksperimen 7)

#### R4-36: Ekspor basi menimpa revisi harga (Tinggi, RPN 252). Terbukti

- **Setup:** unit A-R4D1 dengan kunci unik (bukan kloning), harga Rp500 jt diekspor.
- **Aksi:** admin merevisi harga menjadi Rp577 jt, lalu file ekspor lama diimpor ulang.
- **Hasil:** 200. Harga kembali ke **Rp500 jt** tanpa peringatan. Status `booked` unit lain tetap terjaga (guard status bekerja).
- **Kemungkinan:** sedang. Tim sering menyimpan "master Excel" dan mengunggah ulang berkala.
- **Akar masalah:** `data_mgmt_import.h_units` (169-214) menimpa semua kolom. Tidak ada `version`/`updated_at` pembanding. AK-5.
- **Kontrol ideal:** optimistic concurrency pada impor.
  - Ekspor menyertakan kolom `_version` (atau `updated_at`).
  - Impor menolak atau menandai konflik bila versi di DB lebih baru, dan hanya menulis kolom yang **berubah dari nilai ekspor**.
- **Perbaikan:**
  - Tambah `version` pada `units` (`$inc` tiap update).
  - Di `h_units`, `update_one({"id": u, "version": row["_version"]}, …)`; bila `modified_count == 0`, laporkan "konflik: data diubah sesudah ekspor".

#### R4-37: Excel batch (Sedang). Terbukti sebagian

- Duplikat kunci di berkas (R4D1 500 jt dan 600 jt): baris kedua ditolak, baris pertama ditulis. Dapat diterima, walau lebih aman menolak keduanya karena niatnya ambigu.
- Harga "abc" ditolak.
- **Harga −5 ditulis** (A-R4N3).
- **Perbaikan:** validator `price > 0` (dan rentang wajar) di semua jalur tulis unit.

#### R4-38 dan R4-39: Impor JSON parsial (Sedang). Terbukti, E-14

- **Masterplan, 7d:** dry-run **valid 4 / invalid 0**, lalu commit **500**. R4J1 dan R4J2 tertulis, R4J3 hilang.
  - Akar: dry-run tidak cek duplikat intra-batch.
  - `masterplan.import_units` (331-370) memakai `insert_many` berurutan.
- **Lead JSON, 7f:** duplikat → 500; A dan B tertulis, C hilang. E-14 terverifikasi ulang di HEAD.
- **Kontrol ideal:** impor = **validasi penuh lalu tulis atomik** (transaksi), atau `insert_many(ordered=False)` + laporan per baris + dry-run yang memakai validasi identik dengan commit.
- **Perbaikan:**
  - Dry-run mendeteksi duplikat intra-batch dan bentrok dengan DB (kunci unik yang sama).
  - Commit menangkap `BulkWriteError` dan mengembalikan 200 dengan daftar baris gagal.

### 5.8 Deteksi: apa yang dilihat sistem sesudah semua kerusakan (R4-40)

**Rekonsiliasi bawaan** `GET /api/finance/reconcile`: `ok=false`, 4 cek gagal.

| Cek | Selisih | Status |
|---|---|---|
| 2-1100 | +Rp175 jt | merah |
| 2-1200 | −Rp5 jt | merah |
| 2-1400 | −Rp40 jt (dari hapus kuitansi) | merah |
| 2-1450 | +Rp5 jt | merah |
| 2-1600 | — | hijau |
| TB | seimbang | hijau |

`events_failed` = 1.

**Tidak terdeteksi oleh app** (ditemukan oleh skrip independen `final_detect.py`):

| Pemeriksaan | Temuan |
|---|---|
| AR terbayar vs Σ kuitansi | 4 deal, Σ\|selisih\| **Rp795 jt**. C-04: kuitansi Rp1,435 M vs AR Rp720 jt. C-03: Rp55 jt vs Rp25 jt. C-06 dan R4-001: Rp30 jt vs Rp55 jt |
| AP `paid` vs `payments_out` | CV R4 Vendor: Rp20 jt vs Rp40 jt |
| Marketing fee `paid_amount` vs `payments_out` | MF/2026/0001: Rp20,825 jt vs Rp41,65 jt |
| Jurnal `source_event` kembar | 7 kunci, 10 jurnal kelebihan, **Rp277.993.824** |
| Nomor dokumen kembar | Tidak ada di kuitansi, kontrak, voucher kas, invoice BF, dan pembatalan (konsisten dengan R4-D1) |
| Celah nomor kontrak | Counter 27 vs 23 kontrak |
| Dukungan transaksi | **Tidak**: "Transaction numbers are only allowed on a replica set member or mongos" (sama dengan compose produksi) |

**Kontrol ideal:** rekonsiliasi harian yang mencakup **setiap subledger vs GL** dan **setiap dokumen sumber vs subledger**.
- Cek tambahan:
  - AR terbayar vs Σ alokasi kuitansi
  - AP `paid` vs Σ `payments_out`
  - Komisi dan fee vs `payments_out`
  - 1-1300 (E-03)
  - Akun pajak vs `tax_records`
  - `source_event` kembar
  - Titipan pada deal batal/kedaluwarsa
  - Alur macet (`posting`, `cancelling`)
- Hasilnya menjadi tugas finance otomatis, bukan hanya angka merah agregat.

**Perbaikan:** perluas `finance_audit.reconcile` dengan cek-cek di atas (query agregasi; semuanya sudah ditulis di `final_detect.py` sebagai prototipe) dan jadwalkan harian dengan notifikasi ke finance lead.

### 5.9 Platform (R4-41)

- **Transaksi.** `deploy/docker-compose.yml` menjalankan `mongo:7` dengan `mongod` polos. Transaksi multi-dokumen **tidak tersedia**; terbukti di mongod standalone uji.
  - *Retryable writes* juga hanya berlaku di replica set/sharded: https://www.mongodb.com/docs/manual/core/retryable-writes/
  - Replica set satu-node cukup untuk transaksi dan bisa dipakai di VPS tunggal.
  - Langkah: `command: ["mongod", "--replSet", "rs0", ...]` + `rs.initiate()` sekali di `install_vps.sh`/`update.sh` + `MONGO_URL=mongodb://mongo:27017/?replicaSet=rs0`.
- **Skala.** `--workers 1` saat ini menutupi duplikasi tick, tetapi tidak menutupi R4-07 (dispatch inline) dan R4-24 (tombol manual).
  - Kalau suatu hari worker atau replika ditambah, **setiap job terjadwal berjalan N kali**, karena `start_scheduler()` tanpa *leader election*.
  - Perbaikan: jalankan scheduler hanya di satu proses (env `SCHEDULER_ROLE=leader`), atau kunci pemimpin di Mongo (`locks` dengan `lease_until` diperbarui tiap 30 detik).
  - Tetap wajibkan klaim per event/per job (R4-07, R4-24, R4-25), karena kunci pemimpin bisa tumpang tindih saat failover.

---

## 6. Urutan perbaikan yang disarankan

1. **Minggu ini (tanpa migrasi besar):**
   - Compare-and-set pada semua transisi status uang: AP, komisi, fee, BF, booking, sweeper.
   - Klaim atomik event di `dispatch_pending`.
   - *Claim-before-send* pengingat WA.
   - Perbaiki `amount: 0` (R4-28).
   - Validasi retensi/skema/harga.
   - Guard pembatalan memeriksa `legal_stage` dan `state` (R4-33, R4-34).
2. **Dengan migrasi data:**
   - Balik jurnal `source_event` kembar (jangan hapus), lalu indeks unik `journal_entries(org_id, source_event)`.
   - Indeks unik `conversations(org_id, channel, phone)`, `tax_records(org_id, deal_id, kind, schedule_version)`, dan dokumen bernomor (E-01).
3. **Idempotency-Key** untuk semua POST uang, memakai ulang `offline_intake`.
4. **Replica set satu-node + transaksi** untuk kuitansi, pembatalan, konversi, dan impor. Sambil menunggu, urutan aman + status langkah (`posting`, `cancelling`, `conversion_steps`).
5. **Tanggal buku eksplisit** (`posting_date`/`period` WIB) dan **void + jurnal pembalik** menggantikan hapus fisik.
6. **Rekonsiliasi diperluas** (§5.8) dan **uji konkurensi** di suite: `asyncio.gather` pada setiap endpoint uang, ditambah uji injeksi kegagalan per langkah.

## 7. Cara mengulang

Semua skrip ada di `/tmp/claude-0/-home-user-dadada/4c43c2dd-1aa7-553c-9e9f-59508645de56/scratchpad/audit-skema/round2/nonhappy-tools/`. Jalankan dari direktori itu dengan mongod lokal aktif.

| Skrip | Isi |
|---|---|
| `nh_env.py` | Lingkungan dan guard DB. `app_ctx()` menjalankan lifespan, menghentikan scheduler, dan menyediakan login tanpa mencetak kata sandi |
| `boot.py fresh` | Drop dan seed ulang `estora_nonhappy_audit` |
| `nh_common.py` | Pembuat lead, reservasi, deal; `burst()`; `free_unit()` (kloning, lihat batasan) |
| `exp1_concurrency.py [nama…]` | 1a–1n |
| `exp2_redelivery.py` | Redelivery |
| `exp3_partial.py` | Kegagalan parsial |
| `exp4_sweepers.py` | Sweeper |
| `exp4b_sweeper_race.py` | Perlombaan sweeper vs booking, deterministik |
| `exp5_boundaries.py` | Batas |
| `exp6_reversal.py`, `exp6b_decision.py` | Rantai pembalikan |
| `exp7_import.py`, `exp7b_roundtrip_diff.py` | Impor/ekspor |
| `final_detect.py` | Rekonsiliasi app + cek independen + probe transaksi |

Keluaran ada di `out/*.json`.
