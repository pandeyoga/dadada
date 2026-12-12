# Audit Skema Data Estora — 12 Desember 2026

Laporan gabungan dari empat audit independen (A1, A2, B, C). Rincian lengkap ada di laporan sumber (lihat §8). Semua rujukan kode relatif terhadap `backend/` kecuali disebut lain. Laporan ini tidak memuat nilai rahasia, kunci API, atau kata sandi/OTP bawaan.

## 1. Ringkasan untuk pemilik

- **Yang sehat (diuji pada database uji):** buku besar seimbang, piutang cocok dengan kuitansi dan GL (akun 2-1400 dan 2-1100 cocok sampai rupiah), uang selalu disimpan sebagai bilangan bulat, tidak ada `id` ganda, tidak ada data yang tertukar antar-org pada alur yang diuji, dan boot ulang server tidak merusak data.
- **Risiko terburuk, bahasa awam:**
  1. **Uang bisa tercatat dua kali:** jurnal GL ganda, denda dihitung dua kali sebagai pendapatan, pajak terakru/disetor ulang setelah skema bayar diubah, fee mitra terbayar dua kali.
  2. **Dokumen resmi bisa salah atau kembar:** dua kuitansi resmi bernomor sama (terbukti di uji), dan SPR/SPKT selalu mencetak luas tanah/bangunan "belum ditetapkan".
  3. **Rumah yang sudah AJB bisa dibatalkan lalu dijual lagi**, karena ada dua jalur pencatatan legal yang tidak saling tahu.
  4. **Laporan bulan yang sudah ditutup bisa berubah**, karena sistem memakai tiga aturan berbeda untuk menentukan "bulan" (UTC vs WIB).
  5. **Keamanan portal pembeli:** kode OTP master punya nilai bawaan di kode; bila variabel lingkungan tidak diisi, siapa pun yang tahu nilai itu bisa masuk portal pembeli mana pun.
- **Jumlah temuan setelah digabung:** sistem eksisting **71 temuan mentah → 50 temuan**: **7 Kritis, 17 Tinggi, 16 Sedang, 10 Rendah**. Ke-24 temuan Kritis/Tinggi **semuanya terverifikasi** di kode terkini (0 diturunkan). Prototipe aplikasi penghuni: **33 temuan** (5 Kritis, 12 Tinggi, 13 Sedang, 3 Rendah).
- **Akar masalah utama:** database tidak punya skema (aturan bentuk data hanya dicek saat request masuk), keunikan dan anti-dobel hanya dijaga kode aplikasi (bukan indeks database), dan satu status ditulis oleh banyak modul sementara jalur lama tetap hidup.
- **Keputusan paling mendesak:** (a) koreksi historis GL dibukukan sebagai jurnal koreksi di periode berjalan atau membuka periode tertutup; (b) cara menangani nomor dokumen kembar dan SPR/SPKT yang sudah dicetak; (c) apakah produksi akan punya lebih dari satu org; (d) untuk prototipe: siapa pemilik dana IPL, model rumah tangga/anggota, dan jalur bayar.

## 2. Cakupan dan metode

| Audit | Pendekatan | Cakupan | Catatan |
|---|---|---|---|
| **A1** Sales/CRM/kontrak/KPR/portal/WA/AI | Statis, 5 pendekatan: model vs jalur tulis, baca vs tulis, integritas referensial, multi-tenancy, spot-check frontend | Ekstraktor AST memetakan **3.598 operasi `db.<koleksi>` di 192 koleksi**; 1.078 operasi berfilter dihitung untuk `org_id` | 24 temuan |
| **A2** Keuangan/GL/AR/AP/pajak/konstruksi/pengadaan | Statis, 6 pendekatan (termasuk invarian akuntansi sebagai skema) + skrip baca-saja atas fungsi periode | Seluruh modul keuangan & konstruksi | 24 temuan |
| **B** Profil empiris | Seed nyata lewat lifespan server ke DB khusus audit (sudah di-drop), alur API in-process per peran, profiler, cek domain, validator bawaan aplikasi, eksperimen E1–E6 | **166 koleksi, 120 berisi data (1.323 dokumen, 3.911 path field), 2 tenant**; 288 pasangan referensi (1.880 nilai) | 22 temuan + 1 dugaan |
| **C** Prototipe aplikasi penghuni | Membaca spek/rencana, `frontend/src/prototype/services/**`, layar, dan modul backend sumber data; skrip Node atas salinan fixture | Seluruh state prototipe + kecocokan dengan backend | 33 temuan |

**Batasan yang perlu diingat:**
- **46 koleksi kosong** di DB uji (semua `ai_*` dan `wa_*`, `quotations`, `revenue_recognitions`, `labor_payrolls`, `grn_returns`, `portal_otps`, `accounting_periods`, dll.) hanya dinilai dari kode.
- Hasil "sehat" dari B berlaku untuk data seed yang kecil dan "jalur bahagia". Seed tidak berisi denda, replace AR setelah pajak dilaporkan, force delete, atau konkurensi, jadi hasil B **tidak membantah** temuan A2 (E-02 s/d E-04, E-16, E-17).
- Temuan konkurensi (E-02, E-17) mekanismenya pasti ada di kode; seberapa sering terjadi di produksi bergantung pada jumlah worker dan klik ganda (**dugaan frekuensi**).
- Tidak ada data produksi yang disentuh, dan test suite aplikasi tidak dijalankan.
- **Verifikasi ulang (langkah konsolidasi):** setiap temuan Kritis/Tinggi dicek sekali lagi dengan membaca `file:baris` di HEAD `0616ae1` (C diaudit pada `b595b36`; repo bergerak selama audit). Temuan Sedang/Rendah tidak dicek ulang dan mengikuti laporan sumber.

## 3. Temuan sistem eksisting

**Konvensi ID.** `E-xx` = temuan gabungan. Sumber: `A1-xx`; `A2-K/T/S/R#`; `B-K/T/S/R/D#`. Setiap ID sumber adalah judul bagian di laporan sumbernya. Kode akar masalah (`AM-#`) dijelaskan di §4.

### 3.1 Tabel gabungan

| ID | Judul | Sev | Modul | Akibat singkat | Penyebab singkat | Sumber | Verifikasi |
|---|---|---|---|---|---|---|---|
| E-01 | Nomor dokumen bisa kembar | Kritis | Keuangan/Legal | 2 kuitansi resmi bernomor sama; audit pajak ambigu | Aturan nomor tak divalidasi, tak ada indeks unik (AM-4) | B-K1, A2-S5, A1-18, A1-16 | Terverifikasi + terbukti (E1) |
| E-02 | Jurnal GL bisa terposting ganda | Kritis | GL | Beban/utang/kas dobel; GL ≠ subledger | Cek-lalu-insert, indeks tidak unik, dispatcher tanpa klaim (AM-4) | A2-K1 | Terverifikasi (frekuensi dugaan) |
| E-03 | Denda: pendapatan dobel, piutang 1-1300 menggelembung | Kritis | AR/GL | Laba dan piutang lebih saji | Array item AR milik bersama (AM-9) | A2-K2 | Terverifikasi |
| E-04 | Replace AR menghapus catatan pajak yang sudah dilaporkan/disetor | Kritis | Pajak | Akrual & setoran pajak dobel | Hapus-lalu-tulis-ulang data bersiklus hidup (AM-9, AM-4) | A2-K3 | Terverifikasi |
| E-05 | Tiga definisi "periode"; periode tertutup bisa berubah | Kritis | GL/Kas/Target | Laporan bulan tertutup berubah | Tanggal string bebas, UTC vs WIB (AM-6) | A2-K4, B-T4, A1-22 | Terverifikasi (statis + profil) |
| E-06 | Dua jalur legal; rumah ber-AJB bisa dibatalkan & kembali jadi stok | Kritis | Sales/Legal | Risiko jual ganda | Jalur lama tak dipensiunkan (AM-3) | A1-01 | Terverifikasi |
| E-07 | SPR/SPKT mencetak luas "belum ditetapkan" | Kritis | Dokumen legal | Dokumen yang diteken pembeli salah | Nama field API ≠ nama simpan (AM-1) | A1-02 | Terverifikasi |
| E-08 | Status unit/deal ditulis banyak modul; 3 konsep BAST | Tinggi | Sales/Finance | Unit "lunas" palsu; `handed_over` tertimpa | Banyak penulis, 3 dimensi di 1 field (AM-3, AM-9) | A1-05 (+A2-K2) | Terverifikasi |
| E-09 | Guard pembatalan membaca `status`, field-nya `state` | Tinggi | Legal | Pembatalan buntu setelah BAST dibatalkan | Nama field tak seragam (AM-1) | A1-06 | Terverifikasi |
| E-10 | Sweeper reservasi: status di luar enum, unit lepas setengah | Tinggi | Sales | Unit "tersedia" masih membawa nama pembeli lama | Literal status, rilis unit diduplikasi (AM-2, AM-3) | A1-03 | Terverifikasi |
| E-11 | Gate lifecycle lead salah eja `canceled` | Tinggi | CRM | Checklist hijau palsu | Literal disalin tangan (AM-2) | A1-04 | Terverifikasi |
| E-12 | Marketing fee: 2 kosakata pemicu → fee ganda | Tinggi | Mitra/Fee | Fee terbayar dua kali | Fitur paralel, dedup di app (AM-3, AM-4) | A1-10 | Terverifikasi |
| E-13 | Identitas portal pembeli: tanpa org, email peka huruf, snapshot | Tinggi | Portal | Gagal login; data tenant lain; rumah ke-2 tak tampak | Lookup tanpa `org_id`, salinan tanpa sinkron (AM-5, AM-9) | A1-09, B-T3 | Terverifikasi + terbukti (E5) |
| E-14 | Lead webhook/impor melewati dedup & normalisasi | Tinggi | CRM | Lead ganda, HTTP 500 di tengah impor, prospek lama hilang | Kunci dedup app ≠ kunci unik DB (AM-4, AM-8) | A1-08, B-T2 | Terverifikasi + terbukti (E6) |
| E-15 | Lead TikTok tercatat `whatsapp` | Tinggi | Marketing | Atribusi/CPL salah | Sumber tak dikanonikalisasi (AM-2) | A1-07 | Terverifikasi |
| E-16 | `force_delete` menghapus jurnal fisik, meninggalkan yatim | Tinggi | GL/AR/AP | Neraca periode tertutup berubah | Daftar koleksi manual & salah nama (AM-7, AM-1) | A2-T1, A1-16 | Terverifikasi |
| E-17 | Lost update pada akumulator/array (AR/AP/PO/pinjaman) | Tinggi | Keuangan | Subledger ≠ GL | Baca-hitung-`$set`, tanpa `$inc`/versi (AM-4) | A2-T2 | Terverifikasi (frekuensi dugaan) |
| E-18 | `receipts` mencampur uang masuk/keluar dan void | Tinggi | Keuangan/Portal | Kas masuk & total portal terlalu besar | Satu koleksi dua arah, tanpa default status (AM-9) | A2-T3 | Terverifikasi |
| E-19 | AR kontrak batal tetap di-aging & diingatkan via WA | Tinggi | AR/WA | Pembeli yang batal tetap ditagih | `cancelled` tak ada di enum, filter negatif (AM-2) | A2-T4 | Terverifikasi |
| E-20 | Arus kas & lancar/tidak lancar dari prefix kode akun | Tinggi | Laporan GL | Laporan ke bank/investor salah | Klasifikasi dari pola teks (AM-9) | A2-T5 | Terverifikasi |
| E-21 | Margin proyek selalu negatif | Tinggi | Anggaran/KPI | Semua proyek tampak rugi | Baca `amount`, ditulis `revenue` (AM-1) | A2-T6 | Terverifikasi |
| E-22 | Akun kas/bank pilihan diabaikan | Tinggi | Kas/Bank | Rekonsiliasi per rekening gagal | Akun kas bukan field wajib (AM-9) | A2-T7 | Terverifikasi |
| E-23 | Round-trip Excel Data Management mengubah data; `ad_spend` ganda | Tinggi | Data Mgmt/Iklan | Spend iklan 2×; template dokumen berubah diam-diam | Konversi sel generik "" → null (AM-8) | B-T1, B-S8 | Terverifikasi + terbukti (E2, E3) |
| E-24 | `org_id` tidak ditegakkan terpusat; proses latar hanya org default | Tinggi | Platform | Tenant ke-2 tanpa jam tahap/SLA; potensi baca lintas org | Konvensi per pemanggil, default `ORG_ID` (AM-5) | B-T5, A1-17, A2-R4, B-D1, B-R5 | Terverifikasi + terbukti (E4) |
| E-25 | `kyc_status="pending"` di luar enum; UI salah label | Sedang | Customer | KYC terverifikasi tampil "Pending" | AM-2 | A1-11 | Dari sumber |
| E-26 | Re-assign lead tidak memindahkan deal/percakapan | Sedang | CRM/RBAC | Sales baru dapat 403 | Salinan pemilik dipakai RBAC (AM-9) | A1-12 | Dari sumber |
| E-27 | Denormalisasi bolong; salinan basi dipakai untuk aksi | Sedang | Lintas | WA penawaran ke nomor lama; nama lama di dokumen | `DENORM_MAP` manual (AM-7, AM-9) | A1-13, B-S5, B-R2 | Statis + empiris |
| E-28 | `financing_apps` dua bentuk, tanpa unik per deal | Sedang | KPR | Dua progres KPR per deal | Jalur lama hidup (AM-3, AM-1) | A1-14 | Dari sumber |
| E-29 | Unit dibuat lewat dua jalur berbeda bentuk | Sedang | Master unit | Unit tanpa cluster/blok/luas | AM-3, AM-1 | A1-15 | Dari sumber |
| E-30 | Purge tidak mengenal puluhan koleksi (termasuk PII `ai_*`) & reset counter | Sedang | Data Mgmt | Sisa yatim, PII tertinggal, nomor bentrok | AM-7 | A1-16, A2-S6 | Statis ×2 |
| E-31 | Status booking fee bergeser makna | Sedang | Sales | Refund/hangus tampil "Belum dibayar" | AM-2 | A1-18 | Dari sumber |
| E-32 | `id` dan kode master tanpa indeks (unik) | Sedang | Platform | Scan penuh; kode master bisa kembar | AM-4 | B-S1, A1-18 | Empiris |
| E-33 | Tanggal input disimpan mentah/format campuran | Sedang | Lintas | Tagihan AP hilang dari proyeksi kas; SLA salah; metrik SLS-06 crash | AM-6 | B-S2, B-S3, B-S4, A2-S7 | Statis + empiris |
| E-34 | Komisi ganda per deal tanpa pengaman DB | Sedang | Komisi | Utang komisi lebih saji | AM-4 | B-S6 | Empiris |
| E-35 | Peta referensi validator salah/tak lengkap; enum "sah" diambil dari DB | Sedang | Data Mgmt | Yatim lolos, nilai salah dianggap sah | AM-7 | B-S7, A1-21, A2-S6 | Statis + empiris |
| E-36 | PDC tanpa deal: kredit 2-1450 tanpa subledger titipan | Sedang | Kas/AR | Rekonsiliasi 2-1450 selalu selisih | AM-9 | A2-S1 | Dari sumber |
| E-37 | Kunci idempotensi biaya bank bentrok setelah unmatch/re-match | Sedang | Bank | Biaya bank hilang dari GL | AM-4 | A2-S2 | Dari sumber |
| E-38 | Atribusi biaya proyek via daftar koleksi manual | Sedang | Anggaran | Biaya masuk "tak terpetakan" | AM-7, AM-9 | A2-S3 | Dari sumber |
| E-39 | Dua master pihak; vendor teks di AP; tanpa no. invoice vendor | Sedang | AP/Pajak | Bukti potong tanpa NPWP; tagihan vendor dobel | AM-9, AM-4 | A2-S4 | Dari sumber |
| E-40 | Agregasi di Python dengan batas `to_list` berbeda | Sedang | Laporan | Laporan terpotong diam-diam (dugaan) | Agregasi tak di DB | A2-S8 | Dari sumber |
| E-41 | Nilai enum/status fantom; normalisasi enum pasca-fakta | Rendah | Lintas | Hitungan meleset | AM-2 | A1-19, A2-R1, B-R1, B-R3 | Statis + log boot |
| E-42 | `notifications.type` teks bebas (±40 nilai vs 5 di enum) | Rendah | Notifikasi | Preferensi kategori tak bekerja | AM-2, AM-7 | A1-20 | Dari sumber |
| E-43 | Identitas koleksi AI tak seragam | Rendah | AI | Lookup mahal, makna id ganda | AM-1, AM-5 | A1-23 | Dari sumber |
| E-44 | Lain-lain sales (quotation expired; NIK ganda → 500) | Rendah | Sales | Hitungan 0; error 500 | AM-1 | A1-24 | Dari sumber |
| E-45 | Kelonggaran posting & pembulatan banker's | Rendah | GL | Selisih Rp1; akun nonaktif terisi | — | A2-R2, B-R4 | Dari sumber |
| E-46 | Sweeper retensi AP mati (bayar tanpa jurnal) | Rendah | AP | Laten | AM-3 | A2-R3 | Dari sumber |
| E-47 | Fund request cari jurnal lewat regex memo | Rendah | Kas | Jurnal salah terambil | AM-9 | A2-R5 | Dari sumber |
| E-48 | Koleksi tanpa `id` UUID; `finance_configs` campur penanda seed | Rendah | Platform | Baris tak teridentifikasi saat ekspor | AM-1 | B-R6 | Empiris |
| E-49 | Noise validator ("Kolom baru: org_id" ×199) | Rendah | Data Mgmt | Peringatan nyata tenggelam | — | B-R7 | Empiris |
| E-50 | Kualitas data seed (email "seed", HP kembar) | Rendah | Seed | Validator memberi warning | AM-8 | B-R8 | Empiris |

### 3.2 Dikonfirmasi oleh lebih dari satu pendekatan (keyakinan lebih tinggi)

| ID | Statis | Empiris / independen kedua |
|---|---|---|
| E-01 | A2-S5 (aturan nomor), A1-18 (tak ada indeks unik) | B-E1: dua kuitansi `KWT/2026/0001` setelah reset bulanan diaktifkan |
| E-05 | A2-K4 (3 definisi periode, skrip uji fungsi), A1-22 (`[:7]` di target) | B-T4: `journal_entries.date` berisi 50 stempel UTC + 4 tanggal polos |
| E-13 | A1-09 (lookup tanpa org, snapshot) | B-E5: email berhuruf besar → 404; HP sama di 2 org → diarahkan ke org lain |
| E-14 | A1-08 (webhook: DuplicateKeyError dianggap transient) | B-E6: impor dengan nomor kembar → HTTP 500, sisa batch hilang |
| E-16 | A2-T1 dan A1-16 menemukan **daftar koleksi fantom yang sama** secara terpisah | Dicek ulang: 6 nama koleksi itu tidak dipakai di mana pun selain `force_delete.py` |
| E-24 | A1-17 (410 dari 1.078 operasi berfilter tanpa `org_id`) | B-E4: lead tenant kedua tidak pernah dapat jam tahap |
| E-27, E-35 | A1-13, A1-21 | B: rename lead → `deals.lead_name` basi; validator false positive `commissions.scheme_id` ×2 |

**Perbedaan penilaian:** A1-17 menilai `org_id` "laten (satu org)". B menemukan seed sendiri membuat **dua tenant** (`org-sipro`, `org-nusa`) dan membuktikan dampak nyata di tenant kedua, sehingga E-24 dinaikkan ke **Tinggi** (menjadi Kritis bila produksi punya >1 org; lihat keputusan K-09).

### 3.3 Rincian temuan Kritis

#### E-01 · Kritis · Nomor dokumen bisa kembar
- **Bukti:** `numbering.py:116-140` (`save_rule` hanya memeriksa `reset` ada di daftar, tidak memeriksa apakah pola memuat token bulan/hari); `numbering.py:52-63` (`validate_pattern` tidak mewajibkan `{SEQ}`); pola bawaan `{PREFIX}/{YYYY}/{SEQ}` (`numbering_registry.py:46-49`). `indexes.py:20-135` hanya punya indeks unik untuk `entry_no`, faktur, BAST, klaim garansi, dan kontrak per deal, **tidak** untuk `receipts.receipt_no`, `contracts.number`, `booking_fee_invoices.no`, `cash_vouchers.no`, `cancellations.number`, `cash_transfers.no`, `subcon_retentions.retention_number`. Purge "transaksi" ikut me-reset `counters` (A1-16).
- **Akibat:** dua kuitansi resmi bernomor sama (terbukti E1); penelusuran per nomor, rekonsiliasi bank, dan audit pajak ambigu; validator bawaan tidak mendeteksinya. Untuk pola jurnal tanpa `{SEQ}`, indeks `entry_no` menolak sehingga **semua posting GL gagal**.
- **Penyebab:** konfigurasi penomoran tidak divalidasi terhadap syarat unik; keunikan diserahkan ke counter, bukan indeks DB.
- **Perbaikan:** tolak kombinasi pola/reset/scope yang bisa berulang (wajib `{SEQ}`; reset bulanan wajib `{MM}`); indeks unik parsial `(org_id, nomor)` untuk semua dokumen bernomor; purge tidak boleh me-reset counter tanpa ikut menghapus dokumennya; tampilkan preview bentrok sebelum aturan disimpan.
- **Migrasi data:** **Ya.** Cari nomor kembar per koleksi dan per org, putuskan penanganannya (K-03), baru buat indeks unik (pembuatan indeks gagal bila masih ada duplikat).

#### E-02 · Kritis · Jurnal GL bisa terposting ganda
- **Bukti:** `gl_engine.py:127-131` (`find_one` by `source_event`, lalu `insert_one` di :182, tanpa atomik); `seed_indexes.py:128` indeks `(org_id, source_event)` **tidak unik**; `engine.py:638-653` (`dispatch_pending` membaca `pending`, menjalankan handler, baru set `dispatched`, tanpa klaim atomik; dipanggil scheduler + ±28 tempat inline); `finance_ap.py:38-42` dan `finance_commission.py:69,92` (cek status lalu update by `id` tanpa syarat status); kunci `loan.pay:`/`mfee.pay:` memakai UUID baru per panggilan; tidak ada satu pun `start_session`/`with_transaction` di backend.
- **Akibat:** beban, utang, kas, atau pendapatan tercatat dua kali saat klik ganda, request paralel, atau retry setelah error parsial; GL menyimpang dari subledger tanpa petunjuk sebab.
- **Penyebab:** idempotensi diperlakukan sebagai logika aplikasi, bukan constraint DB; kunci idempotensi dari id teknis, bukan kunci bisnis.
- **Perbaikan:** indeks unik parsial `journal_entries(org_id, source_event)` + tangkap `DuplicateKeyError` sebagai "sudah ada"; dispatcher meng-klaim event dengan `find_one_and_update` ke `processing`; semua transisi status `update_one({id, status: asal})` dan emit hanya bila `modified_count == 1`; kunci bisnis (`ap.approve:<bill>`, `depr:<aset>:<periode>`); penyusutan meng-insert baris unik dulu baru posting.
- **Migrasi data:** **Ya.** Cari `source_event` kembar dan event bisnis ganda (dua `ap.approved` untuk satu tagihan), balik jurnal kelebihan dengan jurnal koreksi, baru buat indeks unik.

#### E-03 · Kritis · Denda keterlambatan menggandakan pendapatan
- **Bukti:** `late_fee_engine.py:50-51` (denda: Dr 1-1300 / Cr 4-1400) dan :308 (item `is_penalty` disisipkan ke `ar_invoices.items`, ikut `total`); pembayaran via `apply_receipt` dikredit seluruhnya ke 2-1400; `finance_engine.py:753` `recognize_revenue` memakai `inv.total` (termasuk denda) lalu Cr 4-1100; `finance_audit.py:32-44` merekonsiliasi 2-1100/2-1400/2-1450 tetapi **tidak 1-1300**; jalur replace AR membangun ulang `items` dari skema saja sehingga item denda/KPR shortfall hilang.
- **Akibat:** denda yang dibayar diakui dua kali (4-1400 dan 4-1100); 1-1300 menggelembung permanen; setelah replace, denda hilang dari subledger tetapi tetap di GL, dan rekonsiliasi tidak menangkapnya.
- **Penyebab:** satu array tertanam dipakai bersama banyak modul tanpa tipe item yang dihormati semua jalur.
- **Perbaikan:** denda di koleksi sendiri atau item `kind: "penalty"` yang dikecualikan dari pengakuan pendapatan dan dipertahankan saat replace; pembayaran dipecah (porsi denda ke 1-1300); tambah cek 1-1300 di `reconcile`.
- **Migrasi data:** **Ya.** Jurnal koreksi untuk 1-1300 dan 4-1100 historis; pulihkan item denda/KPR yang hilang akibat replace (dari jurnal 1-1300).

#### E-04 · Kritis · Replace AR menghapus catatan pajak yang sudah dilaporkan/disetor
- **Bukti:** `finance_engine.py:390` `tax_records.delete_many({org_id, deal_id})` tanpa filter status; :391-396 meng-insert ulang `status: "pending"` dengan `id` baru; idempotensi akrual/setor per id record (`gl_engine.py:465,485`); dipanggil dari perubahan skema bayar, konversi customer, kontrak, dan endpoint AR.
- **Akibat:** jurnal akrual/setoran lama menjadi yatim; record baru diakrualkan ulang sehingga utang dan beban pajak dobel; SPT masa yang sudah dilaporkan tak bisa direkonsiliasi (risiko kepatuhan).
- **Penyebab:** pola "hapus semua lalu tulis ulang" pada data yang punya siklus hidup dan sudah dirujuk jurnal.
- **Perbaikan:** hanya hapus record `pending` tanpa jurnal; selisih dibuat sebagai record koreksi; kunci alami unik `(org_id, deal_id, ar_item_id, tax_type)`; mesin status pajak (`pending → reported → paid`, balik hanya via koreksi); periode pajak dari tanggal faktur/item.
- **Migrasi data:** **Ya.** Cocokkan `tax_records` dengan jurnal `tax.accrue:`/`tax.setor:`; tandai jurnal yatim dan akrual ganda; buat jurnal koreksi dan tautkan ulang.

#### E-05 · Kritis · Tiga definisi "periode"; periode tertutup masih bisa berubah
- **Bukti:** `core_utils.py:57-74` (`period_of` mengonversi ke WIB, dipakai kunci GL) vs `cash_period_lock.py:47` (`str(date)[:7]`, UTC mentah) vs `gl_reports.py:33-34,80-88` (rentang string, "hari ini" UTC); `closing_engine.py:480,514` jurnal tutup buku bertanggal `YYYY-12-31T23:59:59+00:00` (= Januari WIB); `gl_engine.py:160-161` jurnal otomatis pakai stempel UTC, :173 tahun `entry_no` dari waktu buat; frontend `components/gl/AddJournalDialog.js:57` mengirim `toISOString()`; `target_store.py:55,97` memakai `[:7]`. B: 50 stempel +00:00 dan 4 tanggal polos di `journal_entries.date`.
- **Akibat:** transaksi pukul 00:00–07:00 WIB tanggal 1 lolos kunci GL tetapi masuk laporan bulan lalu yang sudah ditutup; kunci kas dan kunci GL tidak sepakat; format non-ISO lolos semua kunci; capaian target dan kuota AI bulanan bergeser 7 jam.
- **Penyebab:** `date` disimpan sebagai string bebas; tidak ada satu fungsi periode yang dipakai bersama posting, kunci, laporan, dan closing.
- **Perbaikan:** `date` = tanggal akuntansi `YYYY-MM-DD` (WIB/zona proyek, divalidasi) + `posted_at` UTC + field turunan `period` yang dipakai semua jalur; jurnal tutup buku `YYYY-12-31`; `entry_no` dari `date`; lint untuk `[:7]` pada field `*_at`.
- **Migrasi data:** **Ya.** Normalisasi semua `journal_entries.date` historis, isi `period`, laporkan nilai yang tidak bisa di-parse, lalu cek ulang saldo bulan-bulan yang sudah ditutup.

#### E-06 · Kritis · Dua jalur legal; rumah yang sudah AJB bisa dibatalkan dan kembali jadi stok
- **Bukti:** `routers/deals_router.py:506-556` (`sign_ppjb`/`sign_ajb` menulis `deals.legal_stage`, `deals.status="completed"`, `units.status="sold"` di :555, **tanpa** menyentuh `contracts.legal`); `cancellation_engine.py:146-176` (`blocks`) hanya memeriksa `contract.legal.ajb`; frontend `components/sales/DealLegalDialog.js:54,57` masih memanggil jalur lama.
- **Akibat:** AJB dari daftar deal tidak terlihat oleh kontrak; pengajuan pembatalan tidak terblokir, dan setelah disetujui unit kembali `available` (risiko jual ganda unit yang secara hukum sudah berpindah).
- **Penyebab:** jalur lama tidak dimatikan saat `contracts_engine` menjadi sumber kebenaran.
- **Perbaikan:** alihkan `POST /deals/{id}/ppjb|ajb` ke `contracts_engine.legal_advance` (atau 410 + hapus dialog); `blocks()` juga memblokir bila deal `legal_stage ∈ {ppjb, ajb}`, deal `completed`, atau unit `sold/handed_over`.
- **Migrasi data:** **Ya.** Salin `deals.ppjb/ajb` ke `contracts.legal`; daftar unit yang pernah kembali `available` setelah AJB/sold untuk ditinjau manual.

#### E-07 · Kritis · SPR/SPKT mencetak luas "belum ditetapkan"
- **Bukti:** `docgen.py:341` mengambil unit dari `db.units`, lalu :476-478 dan :531 membaca `building_area`/`land_area`; unit disimpan sebagai `luas_tanah`/`luas_bangunan` (`masterplan.py:208-209`); `routers/customer_hub_router.py:182` memproyeksikan nama yang sama salahnya.
- **Akibat:** semua SPR/SPKT yang ditandatangani pembeli menyebut luas "belum ditetapkan"; hub customer tidak menampilkan LT/LB.
- **Penyebab:** tidak ada model penyimpanan unit; nama API dan nama simpan hanya dijembatani di satu tempat.
- **Perbaikan:** satu helper `unit_areas(unit)` dipakai docgen, hub, portal, site plan; test snapshot dokumen.
- **Migrasi data:** Tidak untuk data; **tetapi** dokumen SPR/SPKT yang sudah terbit perlu ditinjau/diterbitkan ulang (K-01).

### 3.4 Rincian temuan Tinggi

#### E-08 · Status unit/deal ditulis banyak modul; tiga konsep BAST
- **Bukti:** `handover_engine.py:356` (`handed_over`); `contracts_engine.py:716` dan `routers/deals_router.py:555` (`sold` tanpa syarat, menimpa `handed_over`); `handover_engine.py:406` menebak status sebelumnya; `finance_engine.py:771-773` (dipanggil `POST /ar/{deal_id}/bast`) menyetel `payment_status="paid_off"` dan `deals.status="completed"` tanpa memeriksa pelunasan.
- **Akibat:** unit tampil lunas padahal piutang masih ada; unit yang sudah diserahterimakan kembali "sold"; arti "deal completed" bergantung endpoint mana yang dipanggil lebih dulu.
- **Penyebab:** satu field menampung tiga dimensi (jual, legal, fisik) tanpa fungsi transisi.
- **Perbaikan:** pisahkan `sale_status`/`handover_status`, `payment_status` dihitung dari AR; `unit_transition(expected_from)`; simpan `prev_status`; BAST finance memanggil `handover_engine.issue`.
- **Migrasi data:** **Ya.** Cari unit `paid_off` dengan AR terbuka, dan unit `sold` yang punya BAST `issued`.

#### E-09 · Guard pembatalan membaca `unit_handovers.status` (field-nya `state`)
- **Bukti:** `cancellation_engine.py:169-171` memfilter `"status": {"$ne": "cancelled"}`; penulis memakai `state` (`handover_engine.py:341,402-403`).
- **Akibat:** setelah BAST yang salah dibatalkan (sesuai instruksi aplikasi), pembatalan kontrak tetap ditolak "sudah BAST".
- **Penyebab:** nama field lifecycle tidak seragam (`status`/`state`/`stage`).
- **Perbaikan:** filter `"state": ISSUED`; test regresi "batal BAST → batal kontrak". **Migrasi:** tidak.

#### E-10 · Sweeper reservasi kedaluwarsa
- **Bukti:** `engine_sweepers.py:13-26`: query tanpa `org_id` (:16), `deals.status="expired"` (:20, tidak ada di enum `deal_status`), unit hanya di-set `status: "available"` (:22) tanpa membersihkan pengikat dan tanpa cek kepemilikan.
- **Akibat:** unit "tersedia" masih membawa `reserved_by_deal`, `lead_name`, `customer_id`, `payment_status` pembeli lama; lead tetap di stage booking; deal expired selamanya overdue SLA dan masih tampil di portal.
- **Penyebab:** literal status di luar registri; logika rilis unit diduplikasi di 3 tempat.
- **Perbaikan:** satu `release_unit(org, unit_id, deal_id)` + rollback stage lead; `expired` masuk enum (atau `cancelled` + alasan, K-04); loop per org.
- **Migrasi data:** **Ya.** Bersihkan pengikat basi pada unit `available`; kembalikan stage lead.

#### E-11 · Gate lifecycle lead salah eja
- **Bukti:** `lead_lifecycle.py:57` mengecualikan `"canceled"` (satu L; yang ditulis `cancelled`); :58-59 memeriksa `"sold"` dan `legal_stage == "bast"` yang tidak pernah ditulis ke deal.
- **Akibat:** lead dengan reservasi batal tetap lolos gate "deal aktif".
- **Perbaikan:** konstanta bersama `DEAL_STATUS_DEAD`. **Migrasi:** tidak (opsional: laporan lead yang terlanjur maju).

#### E-12 · Marketing fee: dua kosakata pemicu, fee ganda tidak terdeteksi
- **Bukti:** `marketing_fee.py:100-105` dedup berdasarkan `trigger` persis (kosakata `booking/ppjb/dp_lunas/akad/bast`); `partner_engine.py:211-229` dedup persis juga, dengan kosakata `booking_fee_verified/spr_signed/akad_kredit/...`; `reference_p41.py:13-16` mengakui dua kosakata tanpa tabel padanan.
- **Akibat:** fee manual "booking" dan otomatis "booking_fee_verified" (atau "akad" vs "akad_kredit") untuk deal dan agen yang sama sama-sama lolos, sehingga dibayar dua kali. Agen dari menu fee tidak punya `partner_kind`.
- **Perbaikan:** `trigger_event` kanonis + tabel alias; indeks unik parsial `(org_id, deal_id, agent_id, trigger_event)` untuk status terbuka/dibayar; satukan pembuatan agen ke `partners_router`.
- **Migrasi data:** **Ya.** Audit pasangan fee setara yang sudah dibayar; tindak lanjut sesuai K-12.

#### E-13 · Identitas portal pembeli
- **Bukti:** `routers/portal_router.py:41-46` (`_norm` me-lowercase email, padahal customer/lead menyimpan apa adanya); :49-69 lookup `portal_users`/`customers`/`leads`/`deals` **tanpa `org_id`**, fallback `ORG_ID` di :65; snapshot `customer_id` atau `lead_id` tidak pernah diperbarui setelah konversi atau ganti nomor. B-E5 membuktikan email → 404 dan HP bersama → akun di-provision ke org lain.
- **Akibat:** pembeli dengan email berhuruf besar tidak bisa login; pembeli di org kedua diarahkan ke data tenant lain; pembeli unit kedua tidak melihat rumah keduanya.
- **Perbaikan:** semua lookup portal ber-`org_id` (org dari subdomain/kode); email disimpan lowercase; `customer_convert` memperbarui `portal_users`; `buyer_deals` memakai `lead_ids`. Lihat juga catatan keamanan §3.5.
- **Migrasi data:** **Ya.** Lowercase email customers/leads (cek bentrok); perbaiki `portal_users.org_id`/`customer_id` yang salah.

#### E-14 · Lead dari webhook/impor melewati dedup dan normalisasi
- **Bukti:** `engine.py:145-178` dedup hanya `provider:phone` di `lead_capture_events`, lalu `insert_one` langsung; indeks unik `(org_id, phone)` (`indexes.py:37`) memicu `DuplicateKeyError` yang ditangkap `routers/webhooks_router.py:82-88` sebagai `KIND_TRANSIENT` dan dicoba ulang; impor `routers/leads_router.py:218-242` menyimpan telepon/email mentah tanpa dedup, try/except, jam tahap, atau atribusi mitra.
- **Akibat:** prospek lama yang mengisi form iklan baru tidak tercatat dan antrean gagal terisi kasus mustahil; impor dengan nomor kembar → HTTP 500 dan sisa batch hilang; "0812…" dan "+62812…" menjadi dua lead; WA/OTP gagal.
- **Perbaikan:** semua pintu masuk lead memanggil satu fungsi domain (normalisasi E.164, cari lead (org, phone), update `last_touch` bila ada, laporan parsial per baris); `DuplicateKeyError` = `KIND_DATA`.
- **Migrasi data:** **Ya.** Normalisasi telepon lead ke E.164, gabungkan duplikat, bersihkan antrean `lead_capture_failures`.

#### E-15 · Lead TikTok tercatat `whatsapp`
- **Bukti:** `routers/webhooks_router.py:61,68` (`model_dump()` selalu memberi kunci `source=None`, jadi `setdefault` tak berlaku); `engine.py:157-158` jatuh ke `"whatsapp"` karena `tiktok_lead` tidak ada di `SOURCE_SCORE` (`reference.py:100-106`); `models.py:158` `source` bebas.
- **Perbaikan:** `canonicalize("lead_source", source or provider)` + peta provider eksplisit.
- **Migrasi data:** **Ya.** Perbaiki `source` lead dengan `first_touch.provider="tiktok_lead"`.

#### E-16 · `force_delete` merusak buku besar
- **Bukti:** `force_delete.py:19-27` memuat 6 koleksi fantom (`kpr_disbursements`, `late_fees`, `refund_debts`, `pdc_cheques`, `kpr_stages`, `contract_documents`; 0 pemakaian lain) dan melewatkan `pdc_instruments`, `faktur_pajak`, `marketing_fees`, `cash_vouchers`, dll.; :87 menghapus fisik `journal_entries` milik deal, termasuk di periode tertutup; :90 menghapus `payments_out` by `ap_invoice_id`, padahal field aslinya `bill_id` (`finance_ap.py:93`); `delete_receipt` tidak menolak kuitansi `void`. `master_delete.py` menghapus `messages` by `lead_id` yang tidak ada.
- **Akibat:** neraca periode tertutup berubah; pembayaran AP, voucher kas, dan pesan menjadi yatim; alokasi yang sudah dibalik dibalik lagi.
- **Perbaikan:** jangan pernah hapus fisik jurnal (posting reversal bertanggal hari ini); daftar anak diturunkan dari katalog skema (AM-7); perbaiki `bill_id`; tolak hapus kuitansi `void`.
- **Migrasi data:** **Ya.** Cari yatim dari force delete lama (`payments_out`, `cash_vouchers`, `contract_liabilities`) dan buat catatan koreksi untuk periode tertutup yang terdampak.

#### E-17 · Lost update pada akumulator dan array
- **Bukti:** `finance_ap.py:81` (`paid = bill.paid + amount` lalu `$set`); `routers/procurement_router.py:376-377` (`billed_value`); `finance_engine.py:489-495` (`_recalc_invoice` menulis ulang `items/paid/outstanding`; ±8 modul menulis array yang sama); juga `subcon_advances.amortized`, `loans.schedule`, opname.
- **Akibat:** dua pembayaran paralel → satu `paid` hilang sementara dua jurnal tetap tertulis; PO bisa ditagih melebihi nilai (frekuensi **dugaan**).
- **Perbaikan:** `$inc` dengan guard, `arrayFilters`, atau field `version` + retry; jangka menengah pecah `ar_invoices.items` ke koleksi `ar_items`.
- **Migrasi data:** **Ya (cek).** Skrip pembanding `paid` vs Σ kuitansi/pembayaran per dokumen, perbaiki yang selisih.

#### E-18 · `receipts` mencampur uang masuk/keluar dan void
- **Bukti:** `booking_fee.py:287-317` menyimpan refund (`kind: "booking_fee_refund"`, jumlah positif) ke `receipts`; `void_receipt` men-set `status: "void"`, kuitansi baru tidak punya `status`; `metrics/sales.py:153-158` (SLS-05), `budget_reports.py`, `routers/portal_router.py:647`, `finance_reports.py` menjumlah tanpa filter; `metrics/sales.py:321` membaca `payments_out kind="refund"` yang tidak pernah ditulis.
- **Akibat:** refund menambah kas masuk; kuitansi void tetap dihitung di total portal pelanggan dan realisasi kas proyek; metrik refund selalu 0.
- **Perbaikan:** refund ke `payments_out` (K-08) atau field `direction`; default `status: "active"`; satu helper query `receipts_q()` wajib dipakai.
- **Migrasi data:** **Ya.** Backfill `status`/`direction`; pindahkan atau tandai refund lama.

#### E-19 · AR kontrak batal tetap di-aging dan diingatkan via WA
- **Bukti:** enum `ar_status` hanya `unpaid/partial/paid` (`reference_groups.py:443-446`); `cancellation_engine.py:293-305` menulis `cancelled` tetapi `amount` item dibiarkan; `wa_reminder_engine.py:201-209` memakai `status $ne paid` dan `sisa = amount − paid_amount`, sehingga item batal lolos; `finance_reporting.py:48-54` aging tanpa filter.
- **Akibat:** pembeli yang sudah batal tetap menerima tagihan WA otomatis; aging dan tunggakan membengkak.
- **Perbaikan:** `cancelled` ke enum; satu konstanta `AR_OPEN_STATUSES` dipakai filter positif. **Migrasi:** tidak untuk data; hentikan pengingat segera.

#### E-20 · Klasifikasi laporan dari prefix kode akun
- **Bukti:** `gl_reports.py:22-29` (prefix lancar/investasi/pendanaan) vs akun `1-1700`, `1-1800`, `2-1500`, `2-1700`, `2-2100` (`gl_engine.py:38,42,59,63,64`): utang bank masuk arus kas operasi, fee marketing masuk pendanaan, uang muka subkon masuk investasi.
- **Perbaikan:** atribut `current` dan `cashflow_class` di `accounts`, wajib untuk akun baru, plus test. **Migrasi:** **Ya (ringan)**, isi atribut akun yang ada.

#### E-21 · Margin proyek selalu negatif
- **Bukti:** `budget_reports.py:47` menjumlah `r.get("amount")`; penulis menyimpan `revenue` (`finance_engine.py:763`). Dipakai KPI PRJ-07 dan `RealizationPanel.js`.
- **Perbaikan:** baca `revenue`; masukkan bentuk dokumen ini ke kontrak field + test. **Migrasi:** tidak.

#### E-22 · Akun kas/bank pilihan diabaikan
- **Bukti:** `subcon_finance.py:91` dan `labor_engine.py:372-375` posting ke `GL_BANK` bawaan (upah juga bertanggal `period_end`, bukan tanggal bayar); pinjaman dan fee memakai akun kas bawaan; `bank_match` tidak meneruskan akun transaksi.
- **Perbaikan:** `cash_account_id` wajib dan tervalidasi di semua pembayaran; tanggal jurnal = tanggal bayar. **Migrasi:** **Ya**, reklasifikasi jurnal memakai `bank_matches`.

#### E-23 · Round-trip Excel Data Management mengubah data
- **Bukti:** `data_mgmt_excel.py:159-161` mengubah semua sel string: strip dan `""` → `None`; kunci natural `ad_spend` menormalkan kosong ke `""` (`ads_engine.py:75-76`) dan indeks unik `uq_ad_spend_natural` (`indexes.py:115-116`) menganggap null ≠ "". E2: ekspor-impor tanpa edit → 22 baris berubah (template dokumen SPR dipangkas spasi); E3: spend iklan 12 → 24 baris, Rp15,83 jt → Rp31,66 jt.
- **Perbaikan:** konversi sel per tipe field (dari katalog skema), bukan generik; kunci natural dinormalkan identik di semua jalur; test CI "ekspor-impor tanpa edit = 0 perubahan".
- **Migrasi data:** **Ya.** Dedupe `ad_spend` (null vs ""); cek dan pulihkan `document_templates`/`documents` yang terpangkas dari riwayat.

#### E-24 · `org_id` tidak ditegakkan terpusat
- **Bukti:** `engine_sweepers.py:40` memanggil `clock.reconcile()` tanpa org, default `ORG_ID` (`stage_clock.py:270`; juga `server.py:286,379`); `routers/deals_router.py:122,395` mencari deal by `id` saja (dipakai book/cancel/legal/force-delete); `engine.py:16` dan banyak helper ber-default `org_id=ORG_ID`; webhook meng-hardcode `ORG_ID`; `file_blobs`/`portal_otps` tanpa `org_id`; 410 dari 1.078 operasi berfilter di lingkup sales tanpa `org_id`.
- **Akibat:** tenant selain default tidak pernah mendapat jam tahap (laporan durasi/SLA kosong, terbukti E4); dengan org kedua, user org B bisa membaca/mengubah deal org A bila tahu `id`; lead webhook semua org masuk org default.
- **Perbaikan:** repository `scoped(db, org)` yang selalu menyuntik `org_id`; hapus default `ORG_ID` dari helper (jadikan argumen wajib); proses latar berulang per org; lint statis + test dua-tenant di CI.
- **Migrasi data:** **Ya.** Jalankan reconcile untuk semua org; backfill `org_id` pada `file_blobs`/`portal_otps`.

### 3.5 Catatan keamanan lintas lingkup

- **OTP master portal punya nilai bawaan di kode** (`routers/portal_router.py:129`; terverifikasi). Bila variabel lingkungan tidak diisi, nilai bawaan itu berlaku dan tidak ada pengaman berbasis lingkungan (dev/prod). Nilai bawaannya juga tercatat di catatan pengujian dalam repo, sehingga praktis diketahui siapa pun yang punya akses repo. **Tindakan:** hapus nilai bawaan, matikan OTP master di produksi, dan tinjau login portal sejak go-live. Nilainya sengaja tidak dikutip di laporan ini.
- Lookup portal tanpa `org_id` (E-13) dan deal by `id` tanpa `org_id` (E-24) adalah risiko akses lintas tenant.
- WA penawaran (berisi data pribadi dan harga) bisa terkirim ke nomor lama setelah nomor lead diubah (E-27).
- Purge meninggalkan PII di `ai_identity`/`ai_consents` (E-30).
- Prototipe: PIN pintu, kode tamu, dan rekening mitra disimpan polos; data CCTV interior, anak, dan kesehatan tanpa model persetujuan UU PDP (C-A14, C-B11).

## 4. Akar masalah lintas temuan

Proses yang memungkinkan semua ini: fitur dibangun per fase (Fase 25 sampai 99) dan modul "sumber kebenaran" baru ditambahkan **di samping** jalur lama, bukan menggantikannya. Pengamannya berupa dokumen dan regex (`memory/FIELD_MAP.md` + `scripts/verify_field_names.py` hanya mencakup 5 bentuk dokumen), validator bawaan yang menganggap nilai di DB sebagai "sah", dan test yang berjalan di seed satu tenant tanpa konkurensi. MongoDB tidak diberi validator skema maupun transaksi.

| Kode | Akar masalah | Temuan yang dijelaskan | Mengapa bisa terjadi | Perbaikan struktural (mencegah seluruh kelas) |
|---|---|---|---|---|
| **AM-1** | **Tidak ada skema penyimpanan.** Pydantic hanya memvalidasi request; dokumen ditulis sebagai dict bebas di puluhan modul | E-07, E-09, E-16, E-21, E-28, E-29, E-43, E-44, E-48 | MongoDB tanpa `$jsonSchema`; tiap engine membangun dict sendiri; gate field hanya 5 bentuk | Model penyimpanan per koleksi inti (`DealDoc`, `UnitDoc`, `JournalDoc`, ...) + fungsi `insert/update` bersama yang memvalidasi; `$jsonSchema` (`validationLevel: moderate`) di koleksi inti; nama field dibaca dari model, bukan string |
| **AM-2** | **Enum/status sebagai literal bebas**; kamus `reference*` tidak ditegakkan di jalur tulis; normalisasi pasca-fakta saat startup; filter negatif (`$ne`) | E-10, E-11, E-15, E-18, E-19, E-25, E-31, E-41, E-42 | `make_validator` hanya di model request; engine menulis literal; `canonicalize` mengembalikan nilai mentah; validator ambil enum dari `distinct()` DB | `ref.require(group, value)` di lapisan simpan; modul konstanta (`DEAL.CANCELLED`); konstanta filter positif (`AR_OPEN_STATUSES`); test CI yang memindai literal status terhadap kamus; label UI dari `ref.label_of` |
| **AM-3** | **Banyak penulis per status dan jalur lama tetap hidup** | E-06, E-08, E-10, E-12, E-14, E-28, E-29, E-46 | Tidak ada fungsi transisi tunggal per entitas; tidak ada kebijakan pensiun endpoint | Modul transisi per entitas (deal, unit, legal, fee) dengan guard `expected_from`; endpoint lama mendelegasi atau 410; test "pemilik penulis" (tulis `units.status` di luar modul transisi = gagal CI) |
| **AM-4** | **Keunikan dan idempotensi hanya di kode aplikasi** (cek-lalu-insert), bukan indeks DB/transaksi; kunci idempotensi dari id teknis | E-01, E-02, E-12, E-14, E-17, E-32, E-34, E-37, E-39 | Tanpa transaksi; indeks tersebar di 3 berkas (`indexes.py`, `seed_indexes.py`, `ai/indexes.py`); kunci dedup app ≠ kunci unik DB | Satu registri indeks: setiap kunci bisnis dan nomor dokumen punya indeks unik (parsial); tangkap `DuplicateKeyError` sebagai "sudah ada"; transisi compare-and-set; `$inc`/`arrayFilters`/`version`; pertimbangkan transaksi (replica set) untuk posting multi-dokumen |
| **AM-5** | **`org_id` tidak ditegakkan terpusat** | E-13, E-24, E-10, E-43 | Konvensi per pemanggil; helper ber-default `ORG_ID`; proses latar hanya org default | Repository `scoped(db, org)`; `org_id` argumen wajib; proses latar loop per org; lint + fixture dua tenant di CI (seed B sudah punya `org-nusa`) |
| **AM-6** | **Konvensi waktu tidak tunggal** (UTC vs WIB, perbandingan string, tanggal polos vs stempel) | E-05, E-33, E-45 (+C-A08) | Tidak ada tipe tanggal di model; `[:7]` dipakai di ±30 tempat vs `period_of` di 15 | Dua jenis saja: `*_at` = instan UTC satu format; `date/*_date` = tanggal kalender lokal `YYYY-MM-DD` + `period` turunan dihitung sekali saat tulis (zona `projects.timezone`); validator tanggal di request; lint `[:7]` |
| **AM-7** | **Registri manual yang menyimpang**: `REF_MAP`, `DENORM_MAP`, purge `GROUPS`, `force_delete`/`master_delete`, `gl_project_cash.DIRECT_COLLECTIONS`, `TYPE_CATEGORY` | E-16, E-27, E-30, E-35, E-38, E-42, E-49 | Tidak ada katalog skema mesin-baca; tiap modul memelihara daftarnya sendiri | Satu `schema_catalog` (koleksi, field, FK + kebijakan hapus, grup purge, PII, salinan denorm, ber-tenant); semua registri diturunkan darinya; test CI membandingkan katalog dengan ekstraksi `db.<koleksi>` (pendekatan AST A1) |
| **AM-8** | **Impor/ekspor/seed melewati normalisasi** | E-14, E-23, E-25, E-27, E-41, E-50 | Impor menulis dict langsung ke DB, bukan lewat fungsi domain; konversi Excel generik | Impor memanggil fungsi domain yang sama (mode batch, laporan parsial); konversi sel berbasis tipe dari katalog; test round-trip di CI; seed memakai fungsi domain |
| **AM-9** | **Satu wadah untuk banyak makna, dan makna implisit**: `receipts` dua arah, `ar_invoices.items` milik 8 modul, `units.status` 3 dimensi, akun dari prefix kode, GL tanpa dimensi, salinan nama dipakai untuk aksi/RBAC | E-03, E-04, E-08, E-13, E-18, E-20, E-22, E-26, E-27, E-36, E-38, E-39, E-47 | Penyederhanaan awal tidak dipecah saat fitur bertambah | Pisah per makna (`direction`, koleksi sendiri, item ber-`kind` dengan aturan kepemilikan, replace = merge per `kind`); atribut eksplisit (`cashflow_class`, `current`); dimensi wajib di baris GL (`project_id`, `deal_id`, `cash_account_id`); aksi selalu membaca master secara live |

## 5. Peta jalan perbaikan

Upaya: **S** ≤ 2 hari, **M** ≤ 2 minggu, **L** > 2 minggu. Kolom "Migrasi" menandai perlunya skrip perbaikan satu kali untuk data produksi yang sudah ada. Skrip migrasi sebaiknya dijalankan **dry-run dulu** (laporan) dan disetujui finance sebelum menulis.

### P0 — data rusak, uang, hukum, keamanan (kerjakan dulu)

| # | Tindakan | Temuan | Upaya | Migrasi data? |
|---|---|---|---|---|
| P0-1 | Hapus nilai bawaan OTP master, matikan di produksi; semua lookup portal ber-`org_id`; email lowercase | §3.5, E-13 | S | **Ya**: perbaiki `portal_users` salah org/`customer_id`; lowercase email |
| P0-2 | Blokir pembatalan untuk deal/unit AJB/sold; alihkan endpoint legal lama ke `contracts_engine`; perbaiki filter `state` di guard; konstanta `cancelled` di lifecycle | E-06, E-09, E-11 | S–M | **Ya**: salin `deals.ppjb/ajb` ke kontrak; tinjau unit yang terlanjur kembali stok |
| P0-3 | Perbaiki nama field luas di docgen/hub | E-07 | S | Tidak (data); **terbit ulang** SPR/SPKT sesuai K-01 |
| P0-4 | Indeks unik `journal_entries(org_id, source_event)`, klaim atomik dispatcher, transisi compare-and-set (AP, komisi, klaim subkon) | E-02 | M | **Ya**: cari & balik jurnal ganda **sebelum** indeks dibuat |
| P0-5 | Hentikan `tax_records.delete_many` tanpa filter; mesin status pajak | E-04 | S | **Ya**: rekonsiliasi `tax_records` ↔ jurnal pajak, jurnal koreksi |
| P0-6 | Pisahkan denda dari pengakuan pendapatan; pembayaran denda ke 1-1300; pertahankan item denda saat replace; cek 1-1300 di `reconcile` | E-03 | M | **Ya**: jurnal koreksi 1-1300/4-1100; pulihkan item denda yang hilang |
| P0-7 | Validasi aturan penomoran; indeks unik semua nomor dokumen; purge tidak me-reset counter | E-01 | S–M | **Ya**: selesaikan nomor kembar dulu (K-03) |
| P0-8 | Dedup marketing fee berdasarkan peristiwa kanonis + indeks unik parsial | E-12 | M | **Ya**: audit fee setara yang sudah dibayar (K-12) |
| P0-9 | `force_delete`: reversal, bukan hapus fisik jurnal; perbaiki `bill_id`; tolak kuitansi void | E-16 | M | **Ya**: cari yatim dari force delete lama |
| P0-10 | Hentikan pengingat WA untuk AR batal; `cancelled` ke enum; filter positif. Filter `receipts` (void/refund) di semua pembaca | E-19, E-18 | S | **Ya**: backfill `receipts.status`/`direction` |
| P0-11 | BAST finance tidak boleh menyetel `paid_off`/`sold` tanpa cek pelunasan | E-08 (bagian) | S | **Ya**: daftar unit `paid_off` dengan AR terbuka |
| P0-12 | Periode cepat: jurnal tutup buku `YYYY-12-31`; tolak tanggal jurnal manual non-ISO; kunci kas memakai `period_of` | E-05 (bagian) | S | Tidak (bagian penuh di P1-1) |

### P1 — integritas data operasional (sprint berikutnya)

| # | Tindakan | Temuan | Upaya | Migrasi data? |
|---|---|---|---|---|
| P1-1 | Satu konvensi tanggal/periode (`date` + `period` + `posted_at`), validator tanggal di semua request | E-05, E-33 | L | **Ya**: normalisasi `date`/`due_date`/`scheduled_at` historis |
| P1-2 | Operator atomik / `version` pada AR, AP, PO, pinjaman, uang muka subkon, opname | E-17 | M | **Ya (cek)**: bandingkan `paid` vs Σ pembayaran |
| P1-3 | `release_unit` tunggal + `unit_transition(expected_from)`; status expired sesuai K-04 | E-10, E-08 | M | **Ya**: bersihkan pengikat basi; perbaiki stage lead |
| P1-4 | Satu fungsi domain untuk semua pintu masuk lead (E.164, upsert, laporan parsial); kanonikalisasi sumber | E-14, E-15 | M | **Ya**: normalisasi telepon, gabung duplikat, perbaiki sumber TikTok |
| P1-5 | Atribut `current`/`cashflow_class` di akun; laporan membaca atribut | E-20 | S–M | **Ya (ringan)**: isi atribut akun yang ada |
| P1-6 | Margin proyek membaca `revenue` | E-21 | S | Tidak |
| P1-7 | `cash_account_id` wajib di semua pembayaran; tanggal jurnal = tanggal bayar | E-22 | M | **Ya**: reklasifikasi via `bank_matches` |
| P1-8 | Konversi Excel berbasis tipe + test round-trip | E-23 | S–M | **Ya**: dedupe `ad_spend`; pulihkan template terpangkas |
| P1-9 | Repository `scoped(db, org)`; hapus default `ORG_ID`; proses latar per org | E-24 | M–L | **Ya**: reconcile per org; backfill `org_id` blob/OTP |
| P1-10 | Indeks unik komisi per deal (aktif) | E-34 | S | **Ya**: tinjau komisi kembar |
| P1-11 | Lengkapi denorm, aksi baca master secara live | E-27 | M | **Ya**: `resync_all` + cek drift |
| P1-12 | Propagasi re-assign lead ke deal/percakapan/tugas; `closed_by` untuk komisi | E-26 | S–M | Tergantung K-06 |
| P1-13 | Pensiunkan jalur lama: `financing_router.create`, `projects_router.generate_units`, `marketing_fee.create_agent` | E-28, E-29, E-12 | M | **Ya**: gabung aplikasi KPR ganda; normalisasi `payment_status` unit |
| P1-14 | Perbaikan enum kecil: KYC, booking fee status, label UI dari kamus | E-25, E-31 | S | **Ya**: `pending → draft` (atau sesuai K-05) |
| P1-15 | PDC → `customer_deposits`; kunci biaya bank per match | E-36, E-37 | S–M | **Ya**: buat deposit untuk PDC lama tanpa deal |

### P2 — penguatan struktural (mencegah kambuh)

| # | Tindakan | Akar | Upaya | Migrasi data? |
|---|---|---|---|---|
| P2-1 | Model penyimpanan + `$jsonSchema` di koleksi inti | AM-1 | L | Ya: laporan dokumen yang melanggar sebelum validator dinyalakan |
| P2-2 | `ref.require` di jalur tulis + pemindai literal status di CI | AM-2 | M | Ya: normalisasi nilai di luar kamus |
| P2-3 | Modul transisi per entitas + test pemilik penulis | AM-3 | M–L | Tidak |
| P2-4 | Registri indeks tunggal; unik `(org_id, id)` dan kode master | AM-4, E-32 | M | Ya: cek duplikat dulu |
| P2-5 | Katalog skema; turunkan `REF_MAP`/`DENORM_MAP`/purge/force-delete/atribusi proyek | AM-7, E-30, E-35, E-38, E-42 | M | Tidak (kecuali bersih-bersih yatim) |
| P2-6 | Impor/seed lewat fungsi domain | AM-8 | M | Tidak |
| P2-7 | Dimensi `project_id`/`deal_id` di baris GL; master pihak tunggal (`party_id`) | AM-9, E-38, E-39 | L | Ya: backfill dimensi dari dokumen sumber |
| P2-8 | Agregasi di DB; `money_round` half-up; akun nonaktif ditolak; sisa Rendah | E-40, E-41, E-43–E-50 | S masing-masing | Sebagian kecil |

## 6. Prototipe aplikasi penghuni ("Rumah Dalam Genggaman")

Penilaian keparahan berlaku **saat fitur dibangun sungguhan**; untuk demo, banyak hal memang disengaja. Rincian di `C-prototipe-penghuni.md`.

### 6.1 Ringkasan temuan (33)

| Sev | Temuan (ID C) |
|---|---|
| **Kritis (5)** | C-A01 status "lunas" dan nominal ditentukan klien · C-A02 BAST hanya bendera di klien; data warga tidak berjangkar pada BAST · C-A03 tidak ada kunci kepemilikan (org/kawasan/unit/rumah tangga) · C-B01 penghuni bukan pembeli (keluarga, penyewa, ART) tidak bisa dimodelkan di `portal_users`; jalan pintas `customer_id` membocorkan AR/KYC pemilik · C-B02 IPL, PPOB, pasar, fasilitas, poin di luar GL/AR; belum ada gateway dan akun |
| **Tinggi (12)** | C-A04 rujukan lewat nama · C-A06 IPL dua representasi & dua kosakata status, id `ipl-YYYY-MM` bentrok antarunit · C-A13 bentuk store menjadi kontrak API (57 baca langsung di 30 berkas) · C-A14 PIN pintu, kode tamu, rekening disimpan polos · C-B03 kuitansi semua pemilik uang dicampur · C-B04 metode/status bayar tak selaras kamus · C-B05 kode blok dipakai sebagai id unit · C-B06 tiket vs komplain vs klaim garansi tak selaras ("diverifikasi" bermakna terbalik) · C-B07 perjalanan pembeli dan dokumen di-hardcode (SHM vs SHGB) · C-B09 portal mitra menduplikasi `agents`/`marketing_fees` · C-B10 tanpa multi-tenancy/lingkup kawasan · C-B11 data pribadi & persetujuan (UU PDP) belum dimodelkan |
| **Sedang (13)** | C-A05 rujukan antar-fixture tak cocok · C-A07 nilai turunan disimpan · C-A08 tanggal/zona campur · C-A09 uang sebagai teks · C-A10 enum tak selaras · C-A12 last-writer-wins, transisi tak atomik · C-A16 pesanan pasar tanpa reservasi stok · C-B08 notifikasi warga vs staf · C-B12 telepon `0…` vs E.164 · C-B13 camelCase & label sebagai nilai · C-B14 satpam/teknisi sebagai teks · C-B15 nama `vendors` bentrok · C-B17 komunitas tanpa aturan kelayakan |
| **Rendah (3)** | C-A11 pembangkitan id di klien · C-A15 data mati/salah domain · C-B16 pengingat IPL WA tanpa templat/opt-in |

**Kaitan dengan sistem eksisting (jangan membangun di atas fondasi yang sedang diperbaiki):** C-B01 bergantung pada perbaikan identitas portal (E-13); C-B09 akan menambah kosakata fee **ketiga** di atas masalah E-12; C-B03 akan memperparah E-18 bila IPL masuk `receipts`; C-A08 mengikuti konvensi waktu AM-6; C-B12 mengikuti normalisasi E.164 (E-14); C-A12 mengikuti transisi compare-and-set (AM-4); nomor tagihan/kuitansi warga wajib berindeks unik sejak awal (E-01). **Prasyarat** sebelum MVP: P0-1, P0-7, P0-10, P1-9 dan konvensi AM-6.

### 6.2 Pemetaan entitas prototipe → koleksi backend

| Entitas prototipe | Sumber backend | Tindakan |
|---|---|---|
| Sesi pembeli/warga | `portal_users` + JWT portal | **Perluas** (`roles`, scope warga) |
| Sesi satpam/pengelola | `users` + peran kustom | Pakai ulang (+ `security_shifts`) |
| Sesi mitra | `agents.portal` | Pakai ulang/perluas |
| Proyek, unit, katalog mitra | `projects`/`clusters`/`blocks`/`units`/`unit_types` | Pakai ulang (`unit_id`, bukan kode blok) |
| Keluarga, tetangga | — | **Baru**: `households`, `household_members` |
| Perjalanan pembeli | `deals`, `financing_apps`, konstruksi, tahap legal `contracts`, `unit_handovers` | **Read-model** (dihitung) |
| Cicilan, kuitansi cicilan | `ar_invoices.items`, `booking_fee_invoices`, `receipts` | Pakai ulang |
| KPR, dokumen, progres | `contracts` + `kpr_engine`, `documents`, `doc_submissions`, `permits`, `/portal/progress` | Pakai ulang |
| Tagihan IPL/air, kas kawasan | — | **Baru**: `resident_bills`, `ipl_tariffs`, `estate_receipts`, `estate_cash_entries` |
| Pembayaran | — (tidak ada gateway) | **Baru**: `payment_intents`, `payment_webhook_events` |
| Tiket | `complaints` (diperluas) / `warranty_claims` | Perluas |
| Garansi | `unit_handovers.warranties` + `warranty_claims` | Pakai ulang |
| Tamu, gerbang, SOS, patroli | — | **Baru**: `guest_passes`, `gate_events`, `sos_events`, `patrol_logs` |
| Pengumuman, notifikasi warga | `broadcasts`/`notifications` milik staf (bukan untuk ini) | **Baru**: `estate_announcements`, `resident_notifications` |
| Komunitas, fasilitas, renovasi | — (`events` sudah dipakai bus event) | **Baru (P1)**: `estate_events`, `polls`, `facilities`, `renovation_permits` |
| Pasar, jasa, PPOB, IoT | — (`vendors` = pemasok procurement) | **Baru (P2)**: `estate_merchants`, `market_orders`, `ppob_transactions`, `iot_devices`, `door_access_codes` (tanpa PIN) |
| Mitra/referral | `agents`, `leads.partner_id`, `marketing_fees` | Pakai ulang (tanpa kosakata baru) |

### 6.3 Skema target MVP (rekomendasi C)

**Konvensi untuk semua koleksi baru:** `id` UUID dari server; nomor manusia lewat `sequences`; wajib `org_id` + `project_id` (+ `cluster_id` opsional), dan untuk data rumah tangga `unit_id` + `household_id`; aktor `{type, id}` (nama hanya snapshot); uang integer rupiah dengan field `direction`; waktu sesuai AM-6; telepon E.164; enum berupa kode di kamus `reference*`; transisi compare-and-set + `version`; nilai turunan dihitung; log PII punya `purge_after` (TTL).

| Koleksi baru (MVP) | Isi utama | Kunci unik / indeks |
|---|---|---|
| `households` | Rumah tangga per unit, lahir dari BAST; `handover_id`, `owner_customer_id`, `status`, `occupancy`, `bill_to`, `emergency_contacts[]` | Unik parsial `(org_id, unit_id)` bila aktif/ditangguhkan |
| `household_members` | Anggota: `relation`, `role`, `permissions[]`, `invite{}`, `valid_until`, `consents[]`; `customer_id` **hanya** untuk pemilik | Unik parsial `(org_id, household_id, phone_e164)` bila diundang/aktif |
| `resident_bills` | Tagihan IPL/air/denda/fasilitas: `kind`, `period`, `lines[]`, `total`, `paid_amount`, `status` (unpaid/partial/paid/void), `due_date` | Unik parsial `(org_id, unit_id, kind, period)` untuk IPL/air bila bukan void |
| `ipl_tariffs`, `ipl_bill_batches` | Tarif per proyek/cluster/tipe; penerbitan massal | Batch unik `(org_id, project_id, kind, period)` |
| `payment_intents` | Niat bayar gateway; `amount` **dihitung server**; status hanya berubah lewat webhook bertanda tangan atau verifikasi finance | Unik `(provider, provider_ref)`; unik parsial `(org_id, target_type, target_key)` bila pending |
| `payment_webhook_events` | Idempotensi & audit webhook | Unik `event_id` per provider |
| `estate_receipts` | Kuitansi IPL (KWT-IPL), alokasi ke tagihan | Unik `(org_id, number)` |
| `estate_cash_entries` (+ saldo pembuka) | Buku kas kawasan; laporan kas = turunan | `(org_id, project_id, entry_date)` |
| `resident_notifications` | Per penerima, `tier`, `entity{type,id}`, `read_at` | `(org_id, recipient, read_at, created_at)` + TTL |
| `guest_passes`, `gate_events` | Undangan tamu (kode disimpan HMAC), log gerbang per rumah tangga | Unik parsial `(org_id, project_id, code_hmac)` bila aktif; TTL `purge_after` |
| `sos_events` | SOS dengan transisi atomik | Unik parsial `(org_id, household_id)` bila sent/accepted |
| `security_posts`, `security_shifts`, `estate_announcements` | Pos/jadwal jaga, pengumuman kawasan | `(org_id, project_id, starts_at/published_at)` |

**Koleksi yang diperluas:** `portal_users` (`roles`, `agent_id`, `consents`); `unit_handovers` (emit `handover.issued/cancelled` untuk membuat/menangguhkan rumah tangga); `complaints` (`kind`, `responsible`, `household_id`, `rating`); `warranty_claims` (sumber `aplikasi_warga`, `rating`); `agents` (`pending_review`, unik telepon/NIK alih-alih nama); kamus `payment_method` (+`qris`, `ewallet`); `receipts` tetap khusus uang developer; peran `satpam`/`pengelola_kawasan`/`teknisi_kawasan`; kunci setelan `estate.*`.

**Desain akuntansi (wajib divalidasi akuntan & konsultan pajak):** cicilan/booking fee via gateway lewat jalur AR/titipan yang ada dengan akun **kliring gateway**; IPL tergantung K-P1 (pendapatan jasa pengelolaan, dana titipan, atau ledger terpisah); pasar = utang ke penjual + pendapatan komisi; PPOB = utang biller + pendapatan biaya admin; **dompet bersaldo tidak disarankan** (butuh izin uang elektronik BI).

**Urutan bangun yang disarankan:** keputusan K-P1 s/d K-P4 → `portal_users` + `households` + `household_members` + scope warga → read-model perjalanan pembeli → event BAST → `resident_bills` + tarif + unggah bukti atau `payment_intents` → kas kawasan → tamu/gerbang/SOS/shift → notifikasi warga → perluasan komplain/garansi → P1 (komunitas, fasilitas, renovasi, patroli, portal mitra) → P2 (pasar, PPOB, IoT, poin).

## 7. Keputusan yang dibutuhkan dari pemilik

### 7.1 Sistem eksisting

| # | Pertanyaan | Pilihan (saran ditandai ★) |
|---|---|---|
| K-01 | SPR/SPKT yang sudah dicetak dengan luas "belum ditetapkan": apa tindakannya? | ★ Terbitkan ulang yang belum ditandatangani + addendum untuk yang sudah · terbitkan ulang semua · biarkan |
| K-02 | Deal yang di-AJB lewat jalur lama: dipindahkan ke kontrak? Endpoint lama dialihkan atau dimatikan? | ★ Migrasi ke kontrak + alihkan endpoint · matikan endpoint (410) dan hapus tombol |
| K-03 | Nomor dokumen kembar yang sudah terbit (kuitansi, kontrak, voucher): bagaimana? | ★ Nomor baru untuk dokumen yang lebih akhir + catatan audit · pertahankan dengan sufiks (/A) · biarkan (tidak bisa diberi indeks unik) |
| K-04 | Reservasi kedaluwarsa: status baru `expired` atau `cancelled` + alasan? | `expired` masuk kamus (label + SLA 0) · ★ `cancelled` + `cancel_reason="expired"` (lebih sedikit nilai) |
| K-05 | Status KYC awal: `draft` atau tambah `pending`? | ★ `draft` · tambah `pending` ke kamus |
| K-06 | Setelah lead dipindah sales, kredit target/komisi milik siapa? | Sales lama · sales baru · ★ dibagi sesuai aturan tertulis (`closed_by` terpisah) |
| K-07 | `force_delete` tetap ada? | ★ Hanya untuk data tanpa transaksi; selebihnya batal/reversal · tetap ada dengan reversal otomatis |
| K-08 | Refund booking fee dicatat di mana? | ★ Pindah ke `payments_out` (uang keluar) · tetap di `receipts` dengan field `direction` |
| K-09 | Apakah produksi punya atau akan punya lebih dari satu org (developer)? | Ya → E-24 naik ke Kritis, P1-9 menjadi P0 · Tidak dalam 12 bulan → tetap P1 |
| K-10 | Zona waktu bisnis: WIB untuk semua, atau per proyek? | WIB tetap · ★ per proyek (`projects.timezone`, bawaan WIB) |
| K-11 | Koreksi historis GL (jurnal ganda, denda, pajak, force delete): dibukukan bagaimana? | ★ Jurnal koreksi di periode berjalan + catatan · buka kembali periode tertutup dan koreksi di tempat |
| K-12 | Fee mitra/komisi ganda yang sudah dibayar | Tagih balik · ★ potong dari fee berikutnya · hapus buku (dicatat beban) |

### 7.2 Prototipe aplikasi penghuni (urut prioritas, dari C §5)

| # | Pertanyaan | Pilihan |
|---|---|---|
| K-P1 | Siapa pemilik dana IPL dan kas kawasan? (**menghambat MVP**) | Developer sebagai pengelola (di GL Estora) · badan pengelola terpisah (org/ledger sendiri) · RT/paguyuban (Estora hanya mencatat) |
| K-P2 | Model identitas dan hak? (**menghambat MVP**) | Siapa boleh masuk aplikasi; pembayar IPL pemilik atau penyewa; hak suara per unit atau per orang; masa berlaku penyewa/ART; satu nomor untuk banyak peran (warga + mitra + staf)? |
| K-P3 | Jalur bayar MVP? | Gateway VA/QRIS (penyedia mana?) · unggah bukti dulu (pola `payment_intake`). Bolehkah berkas settlement gateway menjadi bukti wajib kuitansi developer? |
| K-P4 | Batas "kawasan"? | Proyek · cluster (untuk gerbang, satpam, tarif, kas, pengumuman) |
| K-P5 | Kapan IPL mulai? | Dari tanggal BAST (prorata?) · bulan berikutnya. Unit terjual belum BAST? Denda IPL pakai `late_fee_engine` atau tidak? |
| K-P6 | Perutean tiket? | `complaints` diperluas (`responsible`: developer/pengelola) · koleksi tiket kawasan terpisah |
| K-P7 | Retensi & visibilitas data keamanan? | Lama simpan log gerbang/tamu/pintu; CCTV kawasan terlihat warga atau hanya satpam; larangan CCTV interior untuk penyewa/ART; teks persetujuan UU PDP |
| K-P8 | Fitur uang non-inti (pasar, PPOB, poin, dompet)? | Saran: P2, tanpa dompet bersaldo. Siapa *merchant of record*? |
| K-P9 | Mitra mandiri? | Boleh daftar sendiri (`pending_review`)? Kunci unik telepon/NIK? Poin tetap ada atau cukup fee? |
| K-P10 | BAST batal dan jual kembali? | Rumah tangga ditangguhkan atau diarsipkan; perpindahan ke pemilik baru |

## 8. Lampiran: laporan rinci

Disimpan di repo pada `docs/audit/skema-2026-12/`:

| Berkas | Isi |
|---|---|
| `docs/audit/skema-2026-12/A1-sales-crm.md` | Audit statis sales/CRM/kontrak/KPR/portal/WA/AI: 24 temuan (A1-01 s/d A1-24), akar masalah R1–R9 versi A1, daftar perbaikan |
| `docs/audit/skema-2026-12/A2-keuangan-konstruksi.md` | Audit statis keuangan/GL/AR/AP/pajak/konstruksi/pengadaan: 24 temuan (K1–K4, T1–T7, S1–S8, R1–R5), tabel uji fungsi periode |
| `docs/audit/skema-2026-12/B-profil-empiris.md` | Profil empiris DB seed: 22 temuan + 1 dugaan, eksperimen E1–E6, perbandingan dengan validator bawaan; daftar alat profiling (§7) |
| `docs/audit/skema-2026-12/C-prototipe-penghuni.md` | Prototipe aplikasi penghuni: 33 temuan, peta entitas, skema target lengkap (MVP/P1/P2), desain akuntansi per arus uang, Lampiran A pemeriksaan fixture |

Peta sumber → temuan gabungan: setiap baris tabel §3.1 mencantumkan ID sumber. Ke-71 temuan sumber sistem eksisting (A1: 24, A2: 24, B: 23) semuanya terpetakan ke E-01 s/d E-50.
