# R5 — Desain ideal aplikasi penghuni sebelum dibangun (audit skema putaran 2)

Tanggal: 12 Desember 2026 · Repo: `/home/user/dadada` @ `0ad7275` · Sifat: baca-saja (tidak ada berkas repo yang diubah, tidak ada perintah git yang mengubah state)

**Masukan:** `docs/audit/skema-2026-12/C-prototipe-penghuni.md` (33 temuan C-xx, skema target MVP/P1/P2), §6–§7 `docs/audit/2026-12-12-audit-skema-data.md` (akar masalah AM-1…AM-9, keputusan K-P1…K-P10), spek `docs/superpowers/specs/2026-11-25-aplikasi-penghuni-prototype-design.md`, kode prototipe `frontend/src/prototype/`, serta modul backend yang akan menjadi jangkar (portal, BAST, keuangan, OTP).

**Singkatan jalur:** `P/` = `frontend/src/prototype/`, `B/` = `backend/`, `SPEC` = berkas spek di atas, `C-xx` = temuan audit C, `E-xx`/`AM-x` = temuan/akar masalah laporan gabungan.

**Sudut pandang laporan ini:** bukan "apakah prototipe jalan", tetapi **bagaimana fitur ini seharusnya dirancang** menurut standar dan regulasi, termasuk jalur tidak bahagia, supaya kesalahan sistem eksisting tidak terulang: tanpa skema penyimpanan (AM-1), banyak penulis per status (AM-3), tanpa idempotensi (AM-4), `org_id` tidak terpusat (AM-5), dan uang di luar buku besar (C-B02).

> **Bukan nasihat hukum.** Butir regulasi ditulis sebagai bahan keputusan desain. Yang ditandai "perlu dikonfirmasi ke konsultan hukum/pajak" belum boleh dijadikan dasar operasional. Yang tidak terbukti dari kode atau sumber primer ditandai **dugaan**.

---

## 0. Ringkasan eksekutif

### 0.1 Lima risiko desain teratas

1. **Uang kawasan tidak punya "pemilik" dan "buku" yang tepat (R5-01, R5-02).** Pemilik dana IPL berganti sepanjang umur kawasan (developer → badan pengelola/paguyuban, lalu PSU diserahkan ke pemda). GL Estora hanya mengenal satu entitas per `org_id`. Buku kas tunggal yang diusulkan C tidak bisa mencatat piutang, lebih bayar, kliring gateway, refund, dan PPN. Perlu `estate_operators` + `ledger_books` + buku besar kawasan *double-entry* yang terpisah dari GL developer.
2. **"Niat bayar" disamakan dengan "uang masuk" (R5-03).** Uang yang tiba untuk tagihan yang sudah lunas, kedaluwarsa, atau dibatalkan **ditolak** di prototipe, dan perilaku ini dikunci oleh ujinya (`P/__tests__/payments.test.js:61-68`). `apply_receipt` backend juga menolak lebih bayar secara bawaan (`B/finance_engine.py:514-547`). Dengan gateway sungguhan, uang sudah berpindah. Menolak berarti webhook gagal, dicoba ulang tanpa akhir, dan uang warga tidak tercatat.
3. **Pengambilalihan akun untuk aplikasi yang membuka gerbang (R5-04, R5-10, R5-13).** OTP portal dibangkitkan dengan `random.randint` (`B/notifications.py:44-45`), disimpan polos, dan `attempts` tidak pernah dinaikkan (`B/routers/portal_router.py:98-136`). Tidak ada pembatas laju di kode maupun konfigurasi deploy. Ditambah OTP master (§3.5 laporan gabungan), geofence dari klien sebagai syarat buka gerbang (`P/services/api/security.js:112`), dan tidak adanya pencabutan sesi per perangkat.
4. **Kepemilikan diturunkan dari deal (R5-05, R5-06).** "Rumah saya" = deal yang tidak batal (`B/portal_scope.py:42-67`). Jual-kembali, waris, dan lelang tidak punya deal. BAST, jangkar rumah tangga, belum atomik: `issue()` idempoten lewat cek-lalu-insert tanpa indeks unik (`B/handover_engine.py:310-313`), dan `cancel()` memperbarui tanpa prasyarat status (`:402-405`).
5. **Data keamanan dan privasi tanpa dasar hukum yang bisa dibuktikan (R5-11, R5-12, R5-19).** CCTV kawasan untuk semua warga bertentangan dengan arah UU PDP Pasal 17. Data anak wajib persetujuan wali yang terverifikasi menurut PP 33/2026 (berlaku 16 Januari 2027, kemungkinan sebelum MVP live). Prototipe bahkan mewajibkan nomor WA ≥ 10 digit untuk setiap anggota (`P/services/api/resident.js:65`).

### 0.2 Batasan regulasi yang mengubah model data

| Batasan | Sumber | Perubahan model |
|---|---|---|
| Uang elektronik = nilai uang yang **disetor lebih dulu** dan disimpan elektronik. *Closed loop* hanya untuk membayar penerbitnya sendiri. Penerbit *closed loop* dengan *float* < Rp1 miliar dikecualikan dari izin PJP, tetapi tetap wajib manajemen risiko dan perlindungan konsumen | PBI 23/6/PBI/2021 Pasal 156, 158 (penjelasan), 162 | **Tidak ada top-up/dompet.** Lebih bayar = `household_credit_entries` (titipan, tidak bisa dipindahkan, hanya untuk tagihan rumah tangga itu di buku yang sama, bisa direfund) |
| Meneruskan dana ke penyedia barang/jasa (*disbursement*) adalah aktivitas PJP | PBI 23/6/PBI/2021 Pasal 4 ayat (3) huruf e, Pasal 11 | Pasar/jasa (P2) memakai *split settlement*/sub-merchant milik PJP berizin. Estora tidak menampung dana penjual |
| QRIS: MDR ditetapkan BI per kategori merchant; "tidak ada biaya tambahan bagi konsumen" | Halaman QRIS BI; PADG 21/18/PADG/2019 jo. perubahannya | `fee_bearer` QRIS = merchant. Biaya MDR menjadi beban operator kawasan, bukan baris tagihan warga |
| PSU yang selesai dibangun wajib diserahkan ke pemkab/pemkot; penyerahan bisa oleh pengembang **atau perwakilan warga** | UU 1/2011 Pasal 47 (jo. Cipta Kerja); Permendagri 15/2026 (cuplikan) | Operator kawasan **berjangka** (`operator_terms`), ruang lingkup layanan berubah, serah terima saldo dan piutang antar-operator |
| Rusun: pengelolaan oleh badan hukum; PPPSRS dibentuk dengan fasilitasi pelaku pembangunan; iuran ditetapkan PPPSRS | UU 20/2011; PP 13/2021; Permen PUPR 14/2021; Permen PKP 4/2025 | `estates.kind = landed | vertical`. Untuk vertikal, operator = PPPSRS/badan pengelola dan dasar tarif = keputusan rapat. Jangan memaksakan model tapak |
| PPN: iuran rutin anggota PPPSRS "bukan penyerahan jasa", tetapi jasa pelaku pembangunan/pengelola terutang PPN | ND-4/PJ/PJ.02/2025 (rusun; analogi tapak = **dugaan**) | `estate_operators.tax_profile` (PKP/non-PKP), baris tagihan ber-`tax_category`, DPP nilai lain (PMK 131/2024, PMK 11/2025), pemisahan biaya *pass-through* |
| CCTV di tempat umum wajib papan informasi dan tidak boleh untuk mengidentifikasi seseorang (kecuali pencegahan pidana/penegakan hukum) | UU 27/2022 Pasal 17 | `area_cameras.visibility` bawaan `staff_only`, `camera_access_logs` wajib, tidak ada grid CCTV kawasan untuk warga |
| Data anak wajib persetujuan orang tua/wali; PP 33/2026 menambah kewajiban identifikasi anak, verifikasi persetujuan, bukti persetujuan, dan prosedur saat anak menjadi dewasa | UU 27/2022 Pasal 25; PP 33/2026 (Pasal 34, 36, 38 menurut Katadata) | `persons.is_minor`, `guardian_person_ids`, `consent_records` (*append-only*, bukti), anak tanpa akun dan tanpa telepon secara bawaan |
| Persetujuan tertulis/terekam; DPIA untuk pemantauan sistematis/data spesifik/skala besar; notifikasi kegagalan 3×24 jam; prosesor butuh perintah tertulis | UU 27/2022 Pasal 22, 34, 46, 51, 53 | `consent_records`, `processing_activities`, `vendor_processors`, `breach_incidents`, `data_subject_requests`, TTL retensi per koleksi |

### 0.3 Keputusan pemilik teratas (rincian §7)

| # | Keputusan | Rekomendasi |
|---|---|---|
| D-01 | Siapa operator dan pemilik dana IPL (K-P1) | **Buku kawasan terpisah apa pun operatornya.** Developer boleh menjadi operator sementara sampai PSU diserahkan/paguyuban terbentuk, tetapi dana IPL tidak masuk GL developer. Rekening penampungan atas nama operator |
| D-02 | Identitas: per org atau global (K-P2) | Login global per nomor E.164 (`app_accounts`), otorisasi per org lewat keanggotaan, aktivasi **hanya lewat undangan**. MVP boleh per org bila tanpa pencarian lintas org |
| D-03 | Siapa boleh masuk aplikasi | Pemilik dan pasangan/anggota dewasa; penyewa utama. Anak dan ART tanpa akun secara bawaan |
| D-04 | Jalur bayar MVP (K-P3) | PJP berizin dengan VA berjumlah tetap per niat bayar + QRIS dinamis (API SNAP), ditambah unggah bukti sebagai cadangan. Dana diselesaikan (*settle*) ke rekening operator |
| D-06 | Lebih bayar | Otomatis menjadi kredit rumah tangga, dipakai untuk tagihan tertua, bisa direfund. **Tidak** bisa dipakai di pasar/PPOB |
| D-09 | CCTV dan retensi (K-P7) | Tidak ada CCTV di MVP. Kelak hanya satpam/pengelola, dengan log akses. Retensi tertulis per koleksi (usulan di §7) |

### 0.4 Temuan R5 (21)

| Sev | ID | Ringkas | Kaitan |
|---|---|---|---|
| **Kritis** | R5-01 | Operator kawasan dan buku uang tidak dimodelkan; GL satu entitas per org | C-B02, C-B10, K-P1 |
| **Kritis** | R5-02 | Buku kas tunggal (`estate_cash_entries` versi C) tidak mampu mencatat piutang, titipan, kliring, refund, PPN | C-A07, C-B02 |
| **Kritis** | R5-03 | Niat bayar ≠ uang masuk; uang terlambat/ganda ditolak di prototipe dan ujinya; `apply_receipt` menolak lebih bayar | C-A01, C-B04 |
| **Kritis** | R5-04 | OTP portal lemah (bukan CSPRNG, polos, percobaan tak dibatasi, tanpa pembatas laju) untuk aplikasi yang membuka gerbang | §3.5, E-13, C-A14 |
| **Kritis** | R5-05 | Kepemilikan unit diturunkan dari deal; jual-kembali/waris/lelang tak bisa dimodelkan | C-A02, C-B01 |
| **Tinggi** | R5-06 | BAST (jangkar rumah tangga) tidak atomik: tanpa indeks unik aktif, `cancel` tanpa prasyarat, tanggal UTC | C-A02, AM-3, AM-4 |
| **Tinggi** | R5-07 | Batas BI untuk dompet/poin/pasar belum diterjemahkan ke model | C-B02, K-P8 |
| **Tinggi** | R5-08 | MDR QRIS tidak boleh dibebankan ke warga; `fee_bearer` belum dikunci | C-B04 |
| **Tinggi** | R5-09 | Pajak tagihan kawasan bergantung pada status operator; tagihan tanpa kategori pajak per baris | C-A09, C-B02 |
| **Tinggi** | R5-10 | Geofence klien dipakai sebagai kontrol buka gerbang | C-A14 |
| **Tinggi** | R5-11 | CCTV kawasan untuk warga, CCTV rumah vs penyewa/ART, tanpa log akses | C-B11 |
| **Tinggi** | R5-12 | Data anak dan persetujuan wali (PP 33/2026); prototipe memaksa nomor WA untuk anak | C-B11 |
| **Tinggi** | R5-13 | Hak akses dari token 12 jam tanpa registri sesi/perangkat; HP hilang tidak bisa diputus selektif | C-B01 |
| **Tinggi** | R5-14 | Gerbang luring dan konflik sinkron tidak dirancang; kode tamu dicocokkan polos | C-A12, C-A14 |
| **Tinggi** | R5-17 | Posting uang multi-dokumen tanpa transaksi/outbox | AM-4, C-A01 |
| **Tinggi** | R5-21 | Proses: uji mengunci perilaku demo, klaim "backend tinggal disambungkan" tanpa kontrak, keputusan bisnis diambil *builder* | C-A13 |
| **Sedang** | R5-15 | `projects.timezone` tidak ada (koreksi asumsi C-A08); tanggal BAST/"hari ini" dalam UTC; keterlambatan harus dari `paid_at` | C-A08, AM-6 |
| **Sedang** | R5-16 | Dedup anggota per nama **atau** nomor menggabungkan dua orang bernama sama dan menolak anggota tanpa nomor | C-B01, C-B12 |
| **Sedang** | R5-18 | Identitas lintas org (dua developer, pengelola pihak ketiga) | E-13, C-B10 |
| **Sedang** | R5-19 | Kewajiban PDP organisasional (DPIA, DPO, notifikasi, prosesor, bukti persetujuan) tanpa padanan data | C-B11 |
| **Sedang** | R5-20 | Pasar/jasa/PPOB: PMSE, PMK 37/2025, refund/sengketa | C-A16, C-B15 |

---

## 1. Riset regulasi dan standar

### 1.1 Pembayaran, uang elektronik, dan standar BI

**Kerangka.** PBI 22/23/PBI/2020 tentang Sistem Pembayaran (berlaku 1 Juli 2021) adalah payung. Aturan pelaksananya: PBI 23/6/PBI/2021 tentang Penyedia Jasa Pembayaran (PJP) dan PBI 23/7/PBI/2021 tentang Penyelenggara Infrastruktur Sistem Pembayaran.

**Yang relevan dari PBI 23/6/PBI/2021** (teks diekstrak dari PDF resmi BI):

- **Pasal 2 ayat (1):** aktivitas PJP meliputi a) penyediaan informasi sumber dana, b) *payment initiation* dan/atau *acquiring services*, c) penatausahaan sumber dana, dan d) layanan remitansi.
- **Pasal 4 ayat (3):** *payment initiation/acquiring* mencakup antara lain "mengakuisisi Penyedia Barang dan/atau Jasa", "menalangi pembayaran", dan "meneruskan dana (*disbursement*) kepada Penyedia Barang dan/atau Jasa".
- **Pasal 11:** "Setiap pihak yang bertindak sebagai PJP harus memperoleh izin dari Bank Indonesia."
- **Pasal 156:** uang elektronik = instrumen yang a) "diterbitkan atas dasar Sumber Dana berupa nilai uang rupiah yang disetor terlebih dahulu" dan b) disimpan elektronik di server atau chip.
- **Pasal 158 + penjelasan:** *closed loop* adalah uang elektronik yang "hanya dapat digunakan sebagai instrumen pembayaran kepada Penyedia Barang dan/atau Jasa yang merupakan PJP yang menyelenggarakan aktivitas penatausahaan Sumber Dana tersebut". Bila bisa dipakai membayar pihak lain, statusnya *open loop*.
- **Pasal 160:** batas saldo Rp2 juta (*unregistered*) dan Rp10 juta (*registered*); batas transaksi masuk Rp20 juta per bulan.
- **Pasal 162 ayat (1):** penerbit *closed loop* "dengan jumlah dana float kurang dari Rp1.000.000.000,00 … dikecualikan dari keharusan memperoleh izin sebagai PJP". Ayat (2): *float* dijumlahkan dari semua produk *closed loop* pihak itu. Ayat (4): tetap wajib manajemen risiko dan perlindungan konsumen. Ayat (5): BI berwenang memeriksa.

**Implikasi bagi Estora/pengelola (perlu dikonfirmasi ke konsultan hukum):**

| Fitur di prototipe/spek | Tafsir terhadap aturan | Desain yang disarankan |
|---|---|---|
| "Dompet digital" sebagai **metode bayar** (`P/services/api/payments.js:18`) | Warga membayar lewat e-wallet milik PJP berizin; Estora/operator hanya merchant | Boleh, lewat PJP/aggregator berizin. Simpan `channel=ewallet`, `provider`, `provider_txn_id` |
| Saldo/top-up warga untuk IPL **dan** pasar/PPOB | Nilai disetor lebih dulu, dipakai ke pihak lain → *open loop* → wajib izin PJP | **Jangan dibangun** |
| Deposit IPL (bayar di muka beberapa bulan) | Bisa dimodelkan sebagai **uang muka tagihan**, bukan uang elektronik: tidak bisa dipindahkan, hanya untuk tagihan operator itu, dan tercatat sebagai kewajiban di buku operator. Bila disajikan sebagai "saldo yang bisa dipakai bebas", risikonya bergeser ke *closed loop* (pengecualian < Rp1 miliar *float* tetap mewajibkan manajemen risiko dan perlindungan konsumen) | `household_credit_entries` dengan `reason ∈ {overpayment, prepayment, refund_reversal}`, `book_id` wajib, tanpa operasi transfer antar-rumah tangga, refund ke rekening asal |
| Poin referral "Poin 500" (`P/services/fixtures/buyer.js:40`), poin mitra (`P/services/fixtures/partner.js:8`) | Poin yang diberikan sebagai hadiah (bukan dibeli) **tidak** memenuhi unsur "disetor terlebih dahulu" (**dugaan**). Bila bisa ditukar uang, poin menjadi imbalan/komisi yang terutang pajak | Jangan menampilkan poin yang bisa diuangkan. Bila ada, gunakan buku poin *append-only* dan pencairan lewat mesin fee mitra yang ada (`marketing_fees`, C-B09) |
| Pasar warga: Estora menerima uang pembeli lalu meneruskan ke penjual | Menyentuh "meneruskan dana (*disbursement*) kepada Penyedia Barang dan/atau Jasa" (Pasal 4 ayat (3) huruf e), aktivitas PJP yang wajib izin (Pasal 11). Kecuali bila operator bertindak sebagai *merchant of record* yang membeli-menjual sendiri (**dugaan**) | P2. Pakai fitur *split payment*/sub-merchant PJP berizin sehingga dana penjual diselesaikan langsung oleh PJP. Estora hanya mencatat komisi |
| PPOB (pulsa, token PLN) | Umumnya operator menjadi agen/penjual dari agregator biller. Uang warga dibayar ke operator lewat PJP, lalu operator membeli dari deposit agregator (**dugaan**, perlu konfirmasi skema agregator) | P2. `ppob_transactions` dengan `face_value`, `admin_fee`, `biller_ref`. PPN token listrik hanya atas komisi/selisih harga (PMK 6/PMK.03/2021) |

**QRIS.** Dasarnya PADG 21/18/PADG/2019 tentang Implementasi Standar Nasional QR Code untuk Pembayaran, beserta Perubahan Kedua (PADG 24/1/PADG/2022) dan Perubahan Ketiga (PADG 3/2025). Halaman QRIS BI mencantumkan MDR berikut:

- Usaha mikro (UMI): 0 % sampai Rp500.000; 0,3 % di atasnya.
- Usaha kecil, menengah, dan besar (UKE/UME/UBE): 0,7 %.
- Pendidikan: 0,6 %. SPBU: 0,4 %. BLU/PSO dan G2P/P2G: 0 %.

Halaman yang sama menyatakan "Tidak ada biaya tambahan bagi konsumen saat menggunakan QRIS". Media juga melaporkan BI menegaskan MDR tidak boleh dibebankan ke konsumen. **Implikasi:** `payment_intents.fee_bearer` harus `merchant` untuk QRIS. Biaya MDR dibukukan sebagai beban operator dan tidak boleh muncul sebagai baris "biaya admin QRIS" di tagihan warga. Untuk VA, kebijakan biaya mengikuti kontrak PJP; tetap simpan `fee_amount` dan `fee_bearer` per niat bayar (lihat R5-08).

**SNAP (Standar Nasional Open API Pembayaran).** Diatur PADG 23/15/PADG/2021, merujuk PBI 22/23/2020, 23/6/2021, dan 23/11/2021. Tata kelolanya dialihkan ke ASPI sejak 1 September 2023. **Implikasi:**

- Pilih PJP/bank yang menyediakan API SNAP.
- Verifikasi tanda tangan setiap panggilan balik dan tolak stempel waktu yang terlalu jauh.
- Simpan pengenal eksternal permintaan untuk dedup. Menurut spesifikasi SNAP, header `X-EXTERNAL-ID` unik per hari (**dugaan**, cek versi spesifikasi yang berlaku).
- VA model *inquiry* (bank menanyakan nominal saat warga membayar) mengharuskan server menjawab **sisa tagihan saat itu**, bukan nominal yang dibekukan di klien.

**Praktik penyedia (bukan regulasi).** Dokumentasi Xendit menyatakan *callback* bisa datang ganda dan dicoba ulang otomatis sampai ±24 jam (percobaan ke-1 setelah 15 menit, ke-6 setelah 24 jam). Penerima disarankan mengabaikan peristiwa yang sudah diproses dan memeriksa status ke API sebelum menyerahkan barang/jasa. Ini menjadi dasar desain `payment_provider_events` dan tugas rekonsiliasi (§3).

### 1.2 Pengelolaan kawasan, IPL, dan PSU: tapak vs vertikal

| Aspek | Rumah tapak (kasus Estora: FLPP, `SPEC:277`) | Rumah susun |
|---|---|---|
| Dasar hukum utama | UU 1/2011 tentang PKP, Pasal 47: PSU yang selesai dibangun wajib diserahkan ke pemkab/pemkot (diubah sebagian oleh Perppu 2/2022 → UU 6/2023 Cipta Kerja); PP 14/2016 jo. PP 12/2021 | UU 20/2011 tentang Rumah Susun; PP 13/2021; Permen PUPR 14/2021 (PPPSRS); Permen PKP 4/2025 (pengelolaan rusun milik & PPPSRS; hubungannya dengan Permen PUPR 14/2021 perlu dikonfirmasi) |
| Penyerahan PSU | Pedoman penyerahan diatur Kemendagri, bukan PUPR: dahulu Permendagri 9/2009, kini terbit **Permendagri 15/2026**. Menurut cuplikan, PSU "diserahkan oleh Pengembang Perumahan atau perwakilan Warga Perumahan kepada bupati/wali kota", ada masa pemeliharaan oleh pengembang, dan prinsip keterbukaan informasi serta partisipasi. Teks lengkap tidak bisa diunduh di sesi ini, jadi perlu dikonfirmasi | Bagian/benda/tanah bersama dikelola PPPSRS melalui badan pengelola berbadan hukum |
| Siapa memungut iuran | **Tidak ada undang-undang yang memberi developer hak memungut IPL.** Dasarnya kontrak (klausul PPJB/AJB/tata tertib kawasan yang disetujui pembeli) atau swadaya warga lewat RT/RW. Iuran RT/RW ditetapkan musyawarah (Permendagri 18/2018 tentang Lembaga Kemasyarakatan Desa, menurut Hukumonline; nomor pasal perlu dicek) | Iuran ditetapkan berdasarkan AD/ART dan rapat umum PPPSRS. Pelaku pembangunan memfasilitasi dan membiayai pembentukan PPPSRS pertama (Permen PUPR 14/2021 Pasal 17 ayat (3)); kewenangannya terbatas pada masa transisi |
| Akuntabilitas | Tidak ada aturan nasional yang khusus untuk kawasan tapak (**dugaan**). Praktik baik: rekening terpisah, laporan kas berkala, audit saat pergantian pengelola | Diatur dalam aturan PPPSRS/pengelolaan (rincian perlu dibaca dari teks resmi) |

**Implikasi model:**

1. **Operator kawasan adalah entitas berjangka**, bukan konstanta (`operator_terms` dengan `valid_from/valid_to`, `scope_services[]`). Setelah PSU diserahkan, jalan dan drainase menjadi urusan pemda, sehingga komponen tarif IPL berubah.
2. **Dasar penagihan harus tercatat per rumah tangga**: `households.billing_basis {doc_type: ppjb_clause | tata_tertib | musyawarah | ppsrs_resolution, doc_ref, version, accepted_at}`. Tanpa ini, tagihan IPL sulit dipertahankan saat disengketakan.
3. **Tarif harus berdokumen**: `ipl_tariffs.approval_ref` (notulen musyawarah atau keputusan rapat), bukan sekadar angka. Polling aplikasi bersifat konsultatif kecuali diputuskan lain (lihat D-14).
4. **`estates.kind = landed | vertical`.** Model vertikal (PPPSRS, NPP, *sinking fund*) jangan dipaksakan ke tapak, dan sebaliknya.
5. **Serah terima antar-operator**: saldo kas, piutang IPL, kredit warga, dan arsip (`operator_handovers`), dengan pemberitahuan ke subjek data bila pengendali data berganti (UU PDP Pasal 48 untuk badan hukum yang bergabung/beralih; analoginya untuk pergantian operator perlu dikonfirmasi).

### 1.3 Pelindungan data pribadi (UU 27/2022 dan PP 33/2026)

| Ketentuan | Isi (ringkas, dari teks UU di Wikisource/JDIH Komdigi) | Dampak ke fitur penghuni |
|---|---|---|
| Pasal 2 (kegiatan pribadi/rumah tangga) | UU tidak berlaku untuk pemrosesan oleh orang perseorangan dalam kegiatan pribadi atau rumah tangga (nomor ayat perlu dicek di naskah resmi) | CCTV di dalam rumah yang dioperasikan pemiliknya untuk dirinya **mungkin** masuk pengecualian. Estora/vendor yang menyimpan atau menyalurkan videonya tetap prosesor, dan penyewa/ART yang terekam adalah subjek data pihak lain |
| Pasal 4 ayat (2) | Data spesifik: kesehatan, biometrik, genetika, catatan kejahatan, **data anak**, data keuangan pribadi | SOS "medis", anggota anak, dan data tagihan/pembayaran adalah data spesifik |
| Pasal 16 ayat (2) huruf g | Data dimusnahkan/dihapus setelah masa retensi berakhir | TTL `purge_after` per koleksi log, dengan jadwal retensi tertulis |
| Pasal 17 | Alat pemroses data visual di tempat umum wajib menampilkan informasi dan tidak boleh untuk mengidentifikasi seseorang; dikecualikan untuk pencegahan pidana dan penegakan hukum | CCTV kawasan: papan informasi di lokasi, akses hanya untuk keamanan (satpam/pengelola), bukan tontonan warga (R5-11) |
| Pasal 20 ayat (2) | Dasar pemrosesan: persetujuan eksplisit, perjanjian, kewajiban hukum, kepentingan vital, kepentingan umum, kepentingan sah | Petakan dasar per tujuan: tagihan IPL = perjanjian; log gerbang = kepentingan sah (keamanan); notifikasi WA promosi = persetujuan; SOS = kepentingan vital |
| Pasal 22 ayat (1), (5) | Persetujuan tertulis atau terekam; yang tidak memenuhi syarat batal demi hukum | `consent_records` *append-only* dengan versi teks, kanal, dan bukti |
| Pasal 25 | Data anak diproses secara khusus dan wajib persetujuan orang tua/wali | `persons.is_minor`, `guardian_person_ids`, persetujuan oleh wali |
| Pasal 34 ayat (2) | DPIA wajib bila berisiko tinggi: data spesifik, skala besar, pemantauan sistematis, pencocokan/penggabungan data, teknologi baru | Gerbang, tamu, SOS, dan (kelak) CCTV/IoT = pemantauan sistematis + data spesifik → **DPIA sebelum go-live** |
| Pasal 46 ayat (1) | Pemberitahuan tertulis kegagalan pelindungan paling lambat 3×24 jam | `breach_incidents` dengan stempel waktu deteksi dan notifikasi |
| Pasal 51 | Prosesor bekerja atas perintah pengendali; sub-prosesor butuh persetujuan tertulis | Perjanjian dengan PJP, vendor WA, vendor kunci/kamera, perusahaan satpam alih daya, dan mitra (`vendor_processors`) |
| Pasal 53 | Pejabat/petugas PDP wajib untuk pemantauan skala besar yang teratur dan sistematis, atau pemrosesan skala besar atas data spesifik | Tunjuk DPO (organisasional) |
| Pasal 57 | Sanksi administratif sampai denda 2 % pendapatan tahunan | — |
| **PP 33/2026** (diteken 16 Juli 2026, berlaku 16 Januari 2027 menurut Katadata) | 225 pasal. Pasal 34: mekanisme persetujuan elektronik/nonelektronik. Pasal 36: bukti persetujuan disimpan. Pasal 38: identifikasi anak, persetujuan wali yang **diverifikasi** dengan teknologi yang tersedia, hak anak, dan prosedur peralihan saat tidak lagi anak. Pasal 185: denda sampai 2 % | MVP kemungkinan live setelah tanggal berlaku, jadi rancang sekarang |

**Peran pengendali/prosesor (usulan, perlu dikonfirmasi ke konsultan hukum):**

- **Operator kawasan** = pengendali untuk data warga, tagihan, gerbang, dan SOS.
- **Developer** = pengendali untuk data pembeli, AR, dan KYC.
- **Estora (SaaS)** = prosesor bagi keduanya.
- **Perusahaan satpam alih daya, PJP, vendor WA, dan vendor IoT** = prosesor/sub-prosesor.
- Data anggota keluarga yang diisi pemilik: pengendalinya operator; dasar pemrosesannya perlu ditentukan (perjanjian dengan pemilik + pemberitahuan ke anggota dewasa saat undangan diterima).

### 1.4 Pajak (sebatas untuk keputusan model data)

- **Tarif PPN:** 12 % × DPP nilai lain 11/12 untuk barang/jasa non-mewah, sehingga efektif 11 % (PMK 131/2024 berlaku 1 Januari 2025; dikonsolidasikan PMK 11/2025 per 4 Februari 2025).
- **IPL rusun, ND-4/PJ/PJ.02/2025** (23 Mei 2025, menurut DDTC):
  - layanan PPPSRS yang dibiayai iuran rutin anggota **tidak dikenai PPN** karena bukan penyerahan jasa;
  - jasa pelaku pembangunan yang bertindak sebagai pengelola sebelum PPPSRS terbentuk **terutang PPN**;
  - pengelola yang melayani PPPSRS terutang PPN.

  Media juga melaporkan contoh DJP: bagian IPL yang sama dengan tagihan utilitas yang diteruskan tidak dikenai PPN, sedangkan kelebihannya (jasa pengelolaan) dikenai PPN. Bagi kawasan **tapak**, penerapan analog (developer sebagai pengelola → PPN; paguyuban → bukan penyerahan jasa) adalah **dugaan** dan perlu dikonfirmasi ke konsultan pajak.
- **Token listrik/pulsa:** PPN hanya atas komisi/selisih harga agen, bukan nilai token (PMK 6/PMK.03/2021, dicabut sebagian oleh PMK 71/2022).
- **Pasar daring:** PMK 37/2025 (berlaku 14 Juli 2025) menunjuk penyelenggara PMSE yang memenuhi kriteria (antara lain punya rekening *escrow*) sebagai pemungut PPh 22 sebesar 0,5 % atas penjualan pedagang dalam negeri. Pedagang dengan omzet ≤ Rp500 juta menyerahkan surat pernyataan. Pasar kawasan kecil kemungkinan tidak ditunjuk (**dugaan**), tetapi field identitas pajak pedagang sebaiknya disiapkan.

**Implikasi model:**

- `estate_operators.tax_profile {npwp, is_pkp, pkp_since, efaktur_enabled}`.
- `resident_bills.lines[] {code, label, amount, tax_category ∈ {ppn_service, non_object_member_dues, pass_through_utility, penalty, deposit}, dpp, ppn}`.
- Nomor faktur pajak terpisah dari nomor kuitansi.
- Tagihan yang sudah dilaporkan pajaknya tidak boleh dihapus/diganti, hanya dikoreksi lewat nota kredit (mencegah terulangnya E-04).

### 1.5 Yang belum diverifikasi di putaran ini

- PP 80/2019 tentang PMSE dan Permendag turunannya (kewajiban penyelenggara pasar warga).
- Kewajiban pendaftaran PSE lingkup privat untuk aplikasi warga.
- Lama simpan dokumen pajak/pembukuan (umumnya disebut 10 tahun, UU KUP Pasal 28 ayat (11)).
- PBI tentang perlindungan konsumen BI.

Semuanya perlu dikonfirmasi ke konsultan hukum/pajak sebelum fitur terkait dibangun.

---

## 2. Model data ideal

### 2.1 Prinsip (melengkapi konvensi C §4.1)

1. **Lingkup berlapis dan wajib di server:** `org_id` (tenant SaaS) → `estate_id` (kawasan yang dikelola) → `cluster_id?` → `unit_id` → `household_id`. Lingkup diturunkan dari keanggotaan, **tidak pernah** dari body permintaan (AM-5).
2. **Uang dimiliki "buku", bukan "org":** setiap dokumen uang kawasan membawa `book_id` (entitas pembukuan operator). GL developer tidak menerima uang kawasan (R5-01).
3. **Fakta tidak ditolak, tetapi dicatat lalu diselesaikan:** uang yang sudah masuk, tamu yang sudah melewati gerbang, dan SOS yang sudah terkirim adalah fakta. Server mencatatnya, lalu mengalokasikan, menandai anomali, atau merefund (R5-03, R5-14).
4. **Satu penulis per status:** setiap mesin status punya satu modul penulis (*writer of record*) dengan transisi *compare-and-set* (AM-3, AM-4).
5. **Identitas ≠ akun ≠ peran:** `persons` (orang) terpisah dari `portal_users`/`app_accounts` (login) dan dari `household_members` (peran berjangka di satu rumah tangga). `customer_id` hanya untuk pihak yang benar-benar pelanggan developer (C-B01).
6. **Kepemilikan ≠ deal ≠ hunian:** `unit_ownerships` (siapa pemilik), `households` (rumah tangga terdaftar atas kepemilikan itu), dan `occupancy_periods` (siapa yang menghuni) adalah tiga hal berbeda (R5-05).
7. **PII berlabel dan beretensi:** setiap field PII diklasifikasi di katalog skema (AM-7: `schema_catalog`), dan setiap koleksi log punya `purge_after`.

### 2.2 Hierarki lingkup dan operator

```mermaid
erDiagram
  ORGS ||--o{ PROJECTS : "punya"
  PROJECTS ||--o{ CLUSTERS : "punya"
  CLUSTERS ||--o{ UNITS : "punya"
  ORGS ||--o{ ESTATES : "punya"
  ESTATES }o--|| PROJECTS : "mencakup"
  ESTATES ||--o{ OPERATOR_TERMS : "dikelola berjangka"
  ESTATE_OPERATORS ||--o{ OPERATOR_TERMS : "menjalankan"
  ESTATE_OPERATORS ||--o{ LEDGER_BOOKS : "memiliki buku"
  ESTATES ||--o{ LEDGER_BOOKS : "dibukukan di"
  ESTATES ||--o{ SECURITY_POSTS : "punya pos"
  SECURITY_POSTS ||--o{ GATE_DEVICES : "punya perangkat"
```

- `estates`: satu kawasan yang dikelola satu operator dalam satu waktu. Bawaan 1 estate = 1 proyek. Bisa berisi sebagian cluster (`cluster_ids[]`), atau satu estate lintas proyek bila operatornya sama (keputusan D-10). Field `timezone` (IANA, bawaan `Asia/Jakarta`) wajib ada di sini, karena `projects.timezone` belum ada di backend (R5-15).
- `estate_operators`: pihak yang mengelola, dengan `kind ∈ {developer_division, developer_subsidiary, badan_pengelola, paguyuban, rt_rw, ppsrs}`, `legal_name`, `tax_profile`, `bank_accounts[]` (termasking), dan `org_id` pemilik data.
- `operator_terms`: periode operator mengelola estate (`valid_from`, `valid_to`, `scope_services[]`, `basis_doc`). Unik parsial: satu term aktif per estate.
- `ledger_books`: buku per (operator, estate). Bila operator pihak ketiga melayani banyak developer, ia sebaiknya menjadi **org tersendiri** dengan tautan data eksplisit ke org developer (keputusan D-01/D-02).

### 2.3 Identitas, kepemilikan, rumah tangga, hunian

```mermaid
erDiagram
  UNITS ||--o{ UNIT_HANDOVERS : "BAST"
  UNITS ||--o{ UNIT_OWNERSHIPS : "riwayat kepemilikan"
  UNIT_HANDOVERS |o--o| UNIT_OWNERSHIPS : "basis bast_developer"
  UNIT_OWNERSHIPS ||--|{ OWNERSHIP_PARTIES : "pemilik"
  PERSONS ||--o{ OWNERSHIP_PARTIES : "sebagai pihak"
  CUSTOMERS |o--o| PERSONS : "tautan opsional"
  UNIT_OWNERSHIPS ||--o{ HOUSEHOLDS : "satu aktif"
  HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : "anggota berjangka"
  PERSONS ||--o{ HOUSEHOLD_MEMBERS : "menjadi"
  PERSONS |o--o| PORTAL_USERS : "login"
  PORTAL_USERS ||--o{ APP_DEVICES : "sesi perangkat"
  HOUSEHOLDS ||--o{ OCCUPANCY_PERIODS : "penghunian"
  PERSONS ||--o{ CONSENT_RECORDS : "persetujuan"
  PERSONS ||--o{ PERSONS : "wali (guardian)"
```

- `unit_ownerships.basis ∈ {bast_developer, ajb_resale, waris, hibah, lelang, koreksi}` dengan `evidence_file_ids[]`, `verified_by_user_id`, `valid_from`, `valid_to`. Satu kepemilikan aktif per unit. Kepemilikan dari BAST dibuat oleh event `handover.issued`; yang lain dibuat lewat verifikasi dokumen oleh pengelola.
- `households`: lahir untuk setiap kepemilikan aktif. Ia **tidak** dipakai ulang oleh pemilik berikutnya, sehingga riwayat, tagihan, dan log pemilik lama tidak terlihat oleh pemilik baru.
- `household_members.role ∈ {owner, co_owner, adult_member, minor, tenant_lead, tenant_member, helper}` dengan `resides: bool`. Pemilik yang menyewakan rumahnya tetap `owner` dengan `resides=false`. Akses gerbang/pintu bawaannya dicabut, tetapi akses tagihan (bila `bill_to` = pemilik) dan garansi tetap.
- `occupancy_periods {household_id, unit_id, occupant_type: owner|tenant|vacant, from, to, lease_ref?}` menjadi sumber hitung hunian (C-A07) dan riwayat penyewa.

### 2.4 Arus uang kawasan (buku terpisah)

```mermaid
erDiagram
  LEDGER_BOOKS ||--o{ IPL_TARIFFS : "tarif"
  LEDGER_BOOKS ||--o{ BILL_RUNS : "penerbitan"
  BILL_RUNS ||--o{ RESIDENT_BILLS : "menerbitkan"
  HOUSEHOLDS ||--o{ RESIDENT_BILLS : "ditagih"
  RESIDENT_BILLS ||--o{ PAYMENT_INTENTS : "dibayar lewat"
  PAYMENT_INTENTS ||--o{ PAYMENTS : "menerima 0..n"
  PAYMENT_PROVIDER_EVENTS }o--o| PAYMENTS : "membuktikan"
  PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : "dialokasikan"
  RESIDENT_BILLS ||--o{ PAYMENT_ALLOCATIONS : "menerima"
  PAYMENTS ||--o{ HOUSEHOLD_CREDIT_ENTRIES : "lebih bayar"
  HOUSEHOLD_CREDIT_ENTRIES ||--o{ PAYMENT_ALLOCATIONS : "dipakai"
  PAYMENTS ||--o| ESTATE_RECEIPTS : "kuitansi"
  PAYMENTS ||--o{ REFUNDS : "dikembalikan"
  LEDGER_BOOKS ||--o{ ESTATE_LEDGER_ENTRIES : "jurnal"
  ESTATE_ACCOUNTS ||--o{ ESTATE_LEDGER_ENTRIES : "akun"
```

Bagan akun kawasan minimal (`estate_accounts`, per buku):

| Akun | Kelompok | Dipakai saat |
|---|---|---|
| Bank operasional kawasan | Aset | Settlement diterima, pengeluaran |
| Kliring PJP | Aset | Uang diterima PJP, belum di-*settle* |
| Piutang IPL | Aset | Tagihan terbit |
| Titipan/kredit warga | Kewajiban | Lebih bayar, bayar di muka |
| Utang refund | Kewajiban | Refund disetujui, belum dibayar |
| PPN keluaran | Kewajiban | Bila operator PKP |
| Pendapatan iuran/jasa pengelolaan | Pendapatan | Tagihan terbit (akrual) atau saat dibayar (keputusan akuntan) |
| Pendapatan denda | Pendapatan | Terpisah dari pokok (pelajaran E-03) |
| Beban MDR/biaya PJP | Beban | Selisih bruto vs settlement |
| Beban operasional (satpam, kebersihan, PJU, taman, perbaikan) | Beban | Pengeluaran berdokumen |
| Penyisihan/penghapusan piutang | Beban | *Write-off* |

Laporan kas warga (W12/K5) adalah **turunan** dari jurnal akun bank/kliring, bukan dokumen yang diketik.

### 2.5 ER ideal lengkap (MVP + jangkar P1)

```mermaid
erDiagram
  ESTATES ||--o{ HOUSEHOLDS : "berisi"
  UNITS ||--o{ HOUSEHOLDS : "dihuni"
  UNIT_OWNERSHIPS ||--o{ HOUSEHOLDS : "basis"
  HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : "anggota"
  HOUSEHOLDS ||--o{ RESIDENT_BILLS : "tagihan"
  HOUSEHOLDS ||--o{ GUEST_PASSES : "undangan"
  HOUSEHOLDS ||--o{ SOS_EVENTS : "darurat"
  HOUSEHOLDS ||--o{ GATE_EVENTS : "log terkait"
  HOUSEHOLDS ||--o{ RESIDENT_NOTIFICATIONS : "notifikasi"
  HOUSEHOLDS ||--o{ COMPLAINTS : "tiket kawasan"
  UNIT_HANDOVERS ||--o{ WARRANTY_CLAIMS : "garansi"
  GUEST_PASSES ||--o{ GATE_EVENTS : "dipakai di"
  GATE_DEVICES ||--o{ GATE_EVENTS : "mencatat"
  USERS ||--o{ SECURITY_SHIFTS : "bertugas"
  SECURITY_POSTS ||--o{ SECURITY_SHIFTS : "di pos"
  USERS ||--o{ SOS_EVENTS : "menerima"
  USERS ||--o{ ACCESS_AUDIT_LOGS : "melihat PII"
  PERSONS ||--o{ DATA_SUBJECT_REQUESTS : "mengajukan"
  OUTBOX_EVENTS }o--|| ESTATES : "event domain"
```

### 2.6 Diagram status

**a) Rumah tangga dan penghunian (pembeli pra-BAST → warga → ganti penyewa → pindah)**

```mermaid
stateDiagram-v2
  [*] --> Pembeli: deal aktif (belum BAST)
  note right of Pembeli: belum ada household; hanya portal pembeli (portal_scope)
  Pembeli --> MenungguAktivasi: handover.issued → unit_ownerships(bast_developer) + households
  MenungguAktivasi --> Aktif: pemilik menerima undangan + persetujuan tata tertib/PDP
  MenungguAktivasi --> Ditangguhkan: handover.cancelled
  Aktif --> Ditangguhkan: handover.cancelled / sengketa / perintah pengelola
  Ditangguhkan --> Aktif: BAST terbit ulang untuk pihak yang sama / sengketa selesai
  Ditangguhkan --> Berakhir: BAST batal final (deal batal)
  Aktif --> DalamPewarisan: pemilik wafat (dokumen kematian diverifikasi)
  DalamPewarisan --> Berakhir: kepemilikan waris diverifikasi → household baru
  Aktif --> MenungguPeralihan: pengalihan kepemilikan diajukan
  MenungguPeralihan --> Aktif: pengalihan dibatalkan
  MenungguPeralihan --> Berakhir: unit_ownerships baru aktif → household baru
  Berakhir --> [*]

  state Aktif {
    [*] --> DihuniPemilik
    DihuniPemilik --> Disewakan: penyewa diundang (lease_ref, valid_until)
    Disewakan --> Kosong: masa sewa habis / penyewa pindah (hak dicabut otomatis)
    Kosong --> Disewakan: penyewa baru
    Kosong --> DihuniPemilik: pemilik kembali
    Disewakan --> DihuniPemilik: sewa diakhiri
    DihuniPemilik --> Kosong: pemilik pindah
  }
```

Aturan penyertanya:

- Hanya `Aktif` yang membuka hak gerbang/tamu/SOS. `Ditangguhkan` mencabut seluruh kode tamu dan akses perangkat dalam satu transisi.
- Tagihan yang sudah terbit tidak dihapus otomatis. Perlakuannya ditentukan di keputusan D-07/D-08.

**b) Tagihan IPL, niat bayar, dan uang masuk**

```mermaid
stateDiagram-v2
  [*] --> Draft: bill_run disiapkan
  Draft --> Terbit: bill_run dikunci (nomor, PPN, jurnal piutang)
  Draft --> [*]: batch dibatalkan sebelum terbit
  Terbit --> SebagianDibayar: alokasi < total
  Terbit --> Lunas: alokasi = total
  SebagianDibayar --> Lunas: alokasi tambahan
  Terbit --> Batal: void (tanpa alokasi, beralasan, sebelum pajak dilaporkan)
  Terbit --> DihapusBukukan: write-off disetujui (piutang tak tertagih)
  SebagianDibayar --> DihapusBukukan: write-off sisa
  Lunas --> SebagianDibayar: alokasi dibalik (refund/reversal bank)
  Lunas --> [*]
  note right of Terbit: "Terlambat" adalah PREDIKAT turunan: due_date (zona estate) < hari ini lokal dan sisa > 0. Tidak disimpan sebagai status
  note right of Lunas: Koreksi setelah lunas memakai nota kredit/tagihan penyesuaian, bukan edit
```

```mermaid
stateDiagram-v2
  [*] --> Dibuat: POST /payment-intents (nominal = sisa dihitung server)
  Dibuat --> Menunggu: VA/QR diterbitkan PJP
  Menunggu --> Berhasil: uang diterima (webhook terverifikasi ATAU polling status ATAU rekonsiliasi settlement)
  Menunggu --> Kedaluwarsa: expires_at lewat (penyapu) / notifikasi PJP
  Menunggu --> Gagal: PJP menolak
  Menunggu --> Dibatalkan: warga ganti metode / tagihan berubah (VA ditutup di PJP)
  Kedaluwarsa --> Berhasil: uang tetap datang (VA open/terlambat) → payment late=true
  Dibatalkan --> Berhasil: uang tetap datang → payment late=true
  Berhasil --> [*]
```

```mermaid
stateDiagram-v2
  [*] --> Diterima: payments.insert (unik provider+provider_txn_id)
  Diterima --> Teralokasi: alokasi ke tagihan terbuka (aturan D-05)
  Diterima --> MenjadiKredit: tidak ada tagihan terbuka / lebih bayar
  Teralokasi --> MenjadiKredit: sisa setelah alokasi
  MenjadiKredit --> Teralokasi: kredit dipakai tagihan berikutnya
  Teralokasi --> RefundDiminta: tagihan dibatalkan / sengketa
  MenjadiKredit --> RefundDiminta: warga minta refund
  RefundDiminta --> RefundDiproses: disetujui (maker-checker)
  RefundDiproses --> Direfund: transfer berhasil
  RefundDiproses --> RefundGagal: rekening salah → kembali ke MenjadiKredit
  Diterima --> Dibalik: reversal bank/chargeback (e-wallet/kartu)
  Teralokasi --> Dibalik: reversal → alokasi dibalik, tagihan kembali terbuka
```

Invarian (§6.2) memastikan `amount = Σ alokasi + Σ kredit + Σ refund` untuk setiap `payments` yang sudah selesai diproses.

**c) Undangan tamu**

```mermaid
stateDiagram-v2
  [*] --> Terjadwal: dibuat (valid_from di masa depan)
  [*] --> Aktif: dibuat (valid_from ≤ sekarang)
  Terjadwal --> Aktif: valid_from tercapai (turunan waktu)
  Aktif --> Masuk: check-in satpam / perangkat gerbang (use_count+1)
  Masuk --> Keluar: check-out (opsional)
  Masuk --> Aktif: max_uses > use_count (multi-masuk, mis. tukang 3 hari)
  Terjadwal --> Dicabut: penghuni mencabut
  Aktif --> Dicabut: penghuni mencabut / household ditangguhkan
  Aktif --> Kedaluwarsa: valid_until lewat (turunan waktu)
  Masuk --> Anomali: sinkron luring menemukan pemakaian ganda/di luar jendela
  Anomali --> Ditinjau: pengelola menandai sah/tidak sah
  Keluar --> [*]
  Kedaluwarsa --> [*]
  Dicabut --> [*]
```

Peristiwa gerbang yang sudah terjadi **tidak ditolak** saat sinkron. Status `Anomali` hanya menandainya untuk ditinjau (R5-14).

**d) Pesanan jasa/pasar (P2) dengan kegagalan bayar dan refund**

```mermaid
stateDiagram-v2
  [*] --> Keranjang
  Keranjang --> Dipesan: checkout (stok/slot direservasi, TTL)
  Dipesan --> MenungguBayar: payment_intent dibuat
  MenungguBayar --> Dibayar: payments diterima
  MenungguBayar --> KedaluwarsaBayar: intent kedaluwarsa → reservasi dilepas
  KedaluwarsaBayar --> Dibatalkan
  KedaluwarsaBayar --> RefundOtomatis: uang datang terlambat
  Dibayar --> DiterimaMitra: mitra/penjual konfirmasi (SLA)
  Dibayar --> RefundOtomatis: mitra menolak / SLA lewat
  DiterimaMitra --> Dikerjakan
  Dikerjakan --> Selesai: pekerjaan/serah barang dikonfirmasi warga (atau auto-confirm N hari)
  Dikerjakan --> Sengketa: warga mengajukan keluhan
  Selesai --> Sengketa: dalam masa komplain
  Sengketa --> RefundSebagian: keputusan pengelola
  Sengketa --> Selesai: ditolak beralasan
  Selesai --> Diselesaikan: masa tahan lewat → settlement ke mitra lewat PJP (split)
  RefundOtomatis --> Direfund
  RefundSebagian --> Diselesaikan
  Dibatalkan --> [*]
  Direfund --> [*]
  Diselesaikan --> [*]
```

---

## 3. Jalur tidak bahagia: perilaku ideal dan data yang dibutuhkan

| # | Skenario | Perilaku ideal | Data yang dibutuhkan | Kaitan |
|---|---|---|---|---|
| N-01 | **Callback PJP hilang** (server mati, jaringan putus) | Tagihan tidak pernah "macet menunggu". (1) Penyapu menanyakan status ke API PJP untuk intent `pending` > N menit. (2) Rekonsiliasi harian berkas settlement ↔ `payments`. (3) Mutasi bank dicocokkan lewat `bank_match` yang ada. Uang yang ditemukan lewat jalur 2/3 diproses dengan fungsi yang **sama** seperti webhook | `payment_intents.last_polled_at`, `poll_attempts`; `payments.source ∈ {webhook, poll, settlement_recon, bank_match, manual_proof}`; `settlement_batches` (P1) | R5-03, R5-17 |
| N-02 | **Callback ganda/berulang** | Peristiwa diterima dan dicatat sekali (unik per `provider`+`event_key`). Pemrosesan idempoten: `payments` unik `(provider, provider_txn_id)`. Balasan HTTP 200 untuk duplikat, supaya PJP berhenti mencoba ulang | `payment_provider_events {provider, event_key, payload_sha256, signature_ok, received_at, processed_at, result}` | C-A01 |
| N-03 | **Callback terlambat** (setelah intent kedaluwarsa/dibatalkan, setelah tagihan dibayar lewat kanal lain, atau setelah tagihan dibatalkan) | Uang **selalu diterima**: `payments.late=true`. Alokasikan ke tagihan terbuka lain milik household (aturan D-05); bila tidak ada, jadikan kredit. Warga diberi tahu, dan refund tersedia atas permintaan. Jangan pernah `throw` | `payments.late`, `payments.intent_status_at_receipt`, `household_credit_entries` | R5-03 (berlawanan dengan `P/__tests__/payments.test.js:61-68`) |
| N-04 | **VA kedaluwarsa** | VA berjumlah tetap: PJP/bank menolak setelah `expires_at`, intent menjadi `expired`, warga membuat intent baru (nominal dihitung ulang, termasuk denda bila ada). VA statis/terbuka per unit (P1): tidak pernah kedaluwarsa, sehingga semua uang masuk lewat alokasi. Satu intent `pending` per tagihan (indeks unik parsial) | `payment_intents.va_mode ∈ {closed_amount, open_amount_static}`, `expires_at`, `target_key` | C-A01 |
| N-05 | **Bayar sebagian** (transfer manual kurang, VA terbuka) | Tagihan menjadi `partially_paid`. Alokasi ke tagihan **tertua** lebih dulu; di dalam satu tagihan, pokok sebelum denda (D-05). Kuitansi menyebut alokasinya | `payment_allocations {payment_id, bill_id, amount, component}` | C-A06 |
| N-06 | **Lebih bayar** | Kelebihan menjadi kredit household (titipan); otomatis dipakai untuk tagihan berikutnya bila warga memilih begitu (bawaan: ya); refund bisa diminta. **Bukan** saldo yang bisa dipakai di pasar/PPOB (R5-07) | `household_credit_entries {delta, reason, ref, balance_after}` dengan saldo ≥ 0 | R5-07 |
| N-07 | **Dua kanal untuk satu tagihan** (VA dibuat, lalu QRIS dibayar, lalu VA juga dibayar) | Membuat intent baru **menutup** intent lama di PJP (`cancelled`). Bila VA lama tetap terbayar (balapan), N-03 berlaku | `payment_intents.superseded_by` | C-A01 |
| N-08 | **Refund** (booking fasilitas batal, pesanan ditolak mitra, salah transfer) | Refund adalah entitas dengan alur *maker-checker*; jurnal dibalik di buku kawasan; kuitansi asli tidak dihapus, diterbitkan nota kredit/bukti refund | `refunds {payment_id, amount, reason, requested_by, approved_by, method, provider_ref, status}` | C-B02, E-18 |
| N-09 | **Chargeback/reversal** (e-wallet/kartu disengketakan; bank membalik transfer) | `payments.reversed`; alokasi dibalik dan tagihan kembali terbuka; kuitansi diberi cap "dibatalkan"; pengelola diberi tahu. Tidak ada penghapusan | `payments.reversal {at, reason, provider_ref}` | E-16 |
| N-10 | **Pembayar pihak ketiga** (tautan WA dibayar kerabat) | Diterima; `payer_name` dari PJP disimpan sebagai fakta transaksi; kuitansi atas nama rumah tangga. Data pembayar tidak ditampilkan ke anggota lain lebih dari nama | `payments.payer {name, masked_account}` | C-B04 |
| N-11 | **Settlement ≠ bruto** (MDR dipotong, settlement gabungan) | Jurnal: kliring PJP (bruto) → bank (neto) + beban MDR. Kuitansi warga = bruto | `payments.gross_amount`, `fee_amount`, `net_amount`, `settlement_batch_id` | R5-08 |
| N-12 | **Gerbang luring, pemakaian ganda** | Perangkat memvalidasi QR bertanda tangan (HMAC/Ed25519) secara luring di jendela waktu; peristiwa disimpan lokal dengan `device_seq`. Saat sinkron, server menerima semua peristiwa (unik `(device_id, device_seq)`) dan menandai `anomaly=double_use` bila `use_count > max_uses`. Pengelola meninjau | `gate_devices {id, post_id, key_id, last_sync_at, clock_offset_ms}`, `gate_events {client_event_id, device_id, device_seq, device_time, received_at, anomaly[]}` | R5-14, C-A12 |
| N-13 | **Jam perangkat gerbang salah** | Simpan `device_time` dan `received_at`; koreksi offset dari sinkron terakhir; urutan per perangkat memakai `device_seq`, bukan jam | `gate_devices.clock_offset_ms` | R5-14 |
| N-14 | **Perangkat gerbang hilang/dicuri** | Kunci perangkat dicabut (`key_id` dicabut); QR yang ditandatangani dengan kunci estate tetap berlaku, tetapi peristiwa dari perangkat dicabut ditolak dan dilaporkan | `gate_devices.revoked_at` | R5-14 |
| N-15 | **BAST dibatalkan setelah data warga terbentuk** | `handover.cancelled` → household `suspended` dalam satu transisi: undangan tamu dicabut, kode pintu dicabut di vendor (P2), anggota non-pemilik dinonaktifkan, notifikasi dikirim. Tagihan yang sudah terbit tetap (sebagai fakta) dan diputuskan per kasus (D-07: void bila unit tidak pernah dihuni). Data disimpan sesuai retensi, bukan dihapus | `households.suspended_reason`, `suspended_by_event_id`; `outbox_events` | R5-06, C-A02 |
| N-16 | **Jual kembali/peralihan** | Pengelola memverifikasi AJB → `unit_ownerships` baru aktif, yang lama `ended` → household lama `ended`, household baru `pending_activation`. Tunggakan **tidak berpindah otomatis**: tetap atas `bill_to` lama. Surat keterangan bebas tunggakan dari pengelola dianjurkan sebelum AJB (D-08). Pemilik baru tidak melihat tagihan, log, atau anggota lama. Garansi struktural (bila diputuskan melekat ke unit) dibaca dari `unit_handovers` lewat unit, bukan deal (D-08) | `unit_ownerships`, `clearance_letters` (P1), `resident_bills.bill_to` *snapshot* | R5-05 |
| N-17 | **Pemilik wafat/pewarisan** | Akun almarhum dinonaktifkan (`persons.deceased_at`); household `in_succession`. Anggota dewasa yang tinggal tetap punya akses gerbang/SOS; tagihan tetap terbit atas `bill_to` (penanganan tunggakan menurut hukum waris; perlu dikonfirmasi). Setelah dokumen waris diverifikasi, kepemilikan baru dibuat | `persons.deceased_at`, `unit_ownerships.basis=waris`, `evidence_file_ids` | R5-05 |
| N-18 | **Penyewa pergi / masa sewa habis** | `valid_until` dihitung server; penyapu mencabut hak tepat waktu (zona estate); kode tamu yang dibuat penyewa ikut dicabut; tagihan atas nama penyewa (bila `bill_to=tenant`) tetap menagih penyewa; data penyewa dihapus/dianonimkan setelah retensi | `household_members.valid_until`, `revoked_reason=lease_ended`, `purge_after` | C-B11 |
| N-19 | **HP hilang/pengambilalihan akun/SIM swap/ganti nomor** | Sesi per perangkat (`app_devices`) bisa dicabut oleh anggota pemilik lain atau pengelola. Ganti nomor lewat verifikasi ulang (OTP ke nomor baru + konfirmasi pemilik lain/pengelola), lalu semua sesi lama dicabut. Aksi sensitif butuh *step-up*. Notifikasi ke anggota pemilik lain saat ada perangkat baru | `app_devices {device_id, refresh_hash, created_at, last_seen_at, revoked_at, revoked_by}`, `step_up_at`, `security_notifications` | R5-04, R5-13 |
| N-20 | **Anggota ganda** (nama sama, tanpa nomor, satu nomor di dua rumah) | `persons` dedup per `(org_id, phone_e164)` bila ada nomor. Tanpa nomor (anak) **tidak** didedup otomatis berdasarkan nama. Satu orang boleh menjadi anggota beberapa household. Penggabungan (`merged_into`) hanya oleh pengelola, beraudit | `persons.merged_into`, `household_members` unik `(household_id, person_id)` aktif | R5-16 |
| N-21 | **Zona waktu dan batas bulan** | Periode `YYYY-MM` dan `due_date` dalam zona `estates.timezone`. Keterlambatan diukur dari `payments.paid_at` (stempel PJP), bukan waktu webhook diterima. BAST 01.00 WIB = tanggal lokal hari itu (bukan UTC, `B/handover_engine.py:67-68`). `bill_run` idempoten per `(book_id, kind, period)` | `estates.timezone`, `payments.paid_at` (UTC), `bills.due_date` (lokal) | R5-15 |
| N-22 | **Tarif berubah di tengah periode / salah tagih** | Tarif berlaku per periode (`effective_from YYYY-MM`). Koreksi tagihan terbit = tagihan penyesuaian/nota kredit, bukan edit nominal. Tagihan dengan PPN yang sudah dilaporkan tidak boleh di-void | `resident_bills.adjusts_bill_id`, `tax_reported_at` | E-04 |
| N-23 | **SOS diterima dua satpam bersamaan / tidak ada satpam bertugas / salah tekan** | Penerimaan memakai CAS `status: sent → accepted` (yang kalah mendapat 409). Tanpa satpam bertugas atau tanpa penerimaan dalam N detik → eskalasi ke kontak darurat/pengelola. Pembatalan warga sebelum diterima dicatat (`cancelled`); `false_alarm` diisi satpam. Tidak ada hukuman otomatis | `sos_events.escalations[]`, `version` | C-A12 |
| N-24 | **Undangan anggota ke nomor yang salah / kedaluwarsa** | Token undangan sekali pakai (hash), kedaluwarsa 72 jam, bisa dibatalkan. Penerima melihat nama rumah tangga minimal (blok saja) sebelum menerima | `household_members.invite {token_hash, expires_at, status}` | C-B01 |
| N-25 | **Operator berganti** (serah ke paguyuban/badan lain; PSU ke pemda) | `operator_handovers`: saldo per akun ditutup di buku lama dan dibuka di buku baru, daftar piutang dan kredit warga, arsip. Warga diberi tahu siapa pengendali data barunya | `operator_handovers {from_term_id, to_term_id, as_of, balances[], receivables_snapshot_id, credits_snapshot_id, signed_doc_id}` | R5-01 |
| N-26 | **Permintaan hapus data vs kewajiban simpan** | Hapus/anonimkan PII log keamanan sesuai permintaan atau retensi. Kuitansi/tagihan tetap disimpan selama kewajiban pembukuan (perlu dikonfirmasi lamanya), dengan PII diminimalkan | `data_subject_requests`, `legal_hold` per dokumen | R5-19 |

---

## 4. Desain keamanan

### 4.1 Model otorisasi

Otorisasi berbasis **keanggotaan + izin + masa berlaku**, dievaluasi per permintaan dari DB, **tidak** dari klaim token. Token hanya membawa identitas (`sub`, `org_id`, `device_id`, `type`).

**Peran warga dan izin bawaan** (bisa dipersempit pemilik; tidak bisa diperluas di luar batas peran):

| Izin | owner / co_owner | adult_member | minor (tanpa akun bawaan) | tenant_lead | tenant_member | helper (ART) |
|---|---|---|---|---|---|---|
| `bills.view` / `bills.pay` | ✓ (bila `bill_to` = pemilik) | opsional | ✗ | ✓ bila `bill_to=tenant` | ✗ | ✗ |
| `members.manage` | ✓ | ✗ | ✗ | anggota penyewa saja | ✗ | ✗ |
| `guests.invite` | ✓ bila `resides` | ✓ | ✗ | ✓ | ✓ | ✗ (kode akses berjangka, P2) |
| `gate.open` (P1, dengan verifikasi sisi gerbang) | ✓ bila `resides` | ✓ | ✗ | ✓ | ✓ | lewat kode |
| `sos.send` | ✓ | ✓ | ✓ bila punya akun (persetujuan wali) | ✓ | ✓ | ✓ bila punya akun |
| `door.operate` / `cctv_home.view` (P2) | ✓ bila `resides` | ✓ | ✗ | ✓ (perangkat beralih ke penyewa saat disewakan) | ✓ | ✗ |
| `warranty.claim` / `documents.view` (BAST, garansi) | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| `community.post` / `poll.vote` | ✓ | ✓ | ✗ | ✓ (sesuai `polls.eligibility`) | ✓ | ✗ |

Catatan:

- **Pemilik yang menyewakan** (`resides=false`) kehilangan `guests.invite`, `gate.open`, `door.*`, dan `cctv_home.view` secara bawaan. Ini mencegah pemilik memantau bagian dalam rumah penyewa (C-B11, R5-11).
- **`documents.view` warga tidak pernah mencakup AR, KYC, atau dokumen kontrak developer.** Itu tetap di `/portal/*` dengan `portal_scope.owner` (C-B01).

**Peran staf/mitra:**

| Peran | Lingkup | Boleh | Tidak boleh |
|---|---|---|---|
| `satpam` (staf `users`, termasuk alih daya dengan `vendor_party_id`) | Estate yang ditugaskan; **hanya saat shift aktif** (+ jendela tenggang) | Verifikasi kode tamu, catat gerbang, terima/selesaikan SOS, patroli | Mencari warga berdasarkan nama/telepon, melihat tagihan, melihat anggota household, ekspor |
| `pengelola_admin` | Estate | Kelola household (verifikasi kepemilikan), pengumuman, tiket kawasan, shift | Melihat KYC/AR developer; mengubah uang tanpa `pengelola_finance` |
| `pengelola_finance` | Buku estate | Tarif, `bill_run`, rekonsiliasi, refund (*maker*) | Menyetujui refund sendiri (*checker* = peran lain) |
| `teknisi_kawasan` | Tiket yang ditugaskan | Lihat unit + nama depan pelapor + kanal kontak terelai | Daftar warga |
| `developer_cs` | Org developer | Garansi/komplain `responsible=developer` | Data tagihan IPL, log gerbang |
| `mitra` (agen) | `agent_id` sendiri | Lead/fee miliknya (C-B09) | Apa pun di domain warga |
| `merchant` (P2) | Pesanan miliknya | Butir pesanan, blok tujuan, nama depan, telepon terelai/termasking | Data household lain, riwayat |
| Webhook PJP | Endpoint tunggal | Mengirim peristiwa bertanda tangan | — |

### 4.2 Aturan API dan BOLA

Risiko utama API warga adalah BOLA/IDOR (OWASP API Security Top 10 2023, API1). Aturan:

1. **Lingkup di jalur URL, diverifikasi server:** `/api/resident/v1/households/{household_id}/…`. *Dependency* `require_member(household_id, perm)` memuat keanggotaan aktif (status `active`, `valid_from ≤ now < valid_until`, tidak dicabut, akun dan perangkat tidak dicabut, household `active`) lalu menyuntik `scope = {org_id, estate_id, household_id, unit_id}`.
2. **Setiap kueri objek memakai kunci majemuk:** `find_one({"id": x, **scope})`. Objek di luar lingkup mengembalikan **404**, bukan 403 (tidak membocorkan keberadaan).
3. **Body tidak boleh memilih lingkup:** `org_id`, `estate_id`, `household_id`, `unit_id`, `amount`, `status`, dan `bill_to` ditolak di model request (`extra="forbid"`).
4. **Repository terscope** (`scoped(db, org)`, perbaikan P1-9/AM-5) wajib untuk semua koleksi `estate_*`/`resident_*`. Lint CI menolak `db.<koleksi_warga>.find(` di luar repository.
5. **Daftar global dilarang untuk warga:** log gerbang, undangan, dan notifikasi selalu disaring `household_id` (C-A03, `P/surfaces/resident/security/Gate.js:15` saat ini membaca daftar global).
6. **Satpam:** `/api/guard/v1/estates/{estate_id}/…` dengan `require_on_duty(user, estate_id)` dari `security_shifts`. Verifikasi tamu hanya lewat kode/QR, dan responsnya DTO minimal.
7. **Webhook:** verifikasi tanda tangan (SNAP/HMAC penyedia) **sebelum** parsing bisnis, jendela *replay* (mis. ±5 menit), simpan peristiwa mentah dengan hash, dan proses secara idempoten.
8. **Langkah naik (*step-up*):** OTP ulang/PIN perangkat ≤ 5 menit untuk: buka gerbang/pintu jarak jauh, tambah/cabut anggota, ubah `bill_to`/rekening refund, lihat CCTV (P2), ekspor oleh pengelola.
9. **Uji wajib:** fixture dua org × dua estate × dua household. Setiap endpoint warga diuji dengan token household lain dan harus menghasilkan 404 (uji BOLA terotomasi).

### 4.3 Minimisasi PII per audiens

| Audiens | Yang terlihat | Yang tidak |
|---|---|---|
| Satpam: verifikasi tamu | Nama tamu, plat (bila diisi), kode blok tujuan, jendela berlaku, nama depan pengundang | Telepon tamu/pengundang, anggota lain, riwayat kunjungan |
| Satpam: SOS | Blok, jenis (kemalingan/kebakaran/medis/lainnya), nama depan pelapor, tombol telepon via relai/nomor termasking | Detail medis (tidak dikumpulkan), tagihan |
| Warga lain | Pengumuman, agregat polling, profil penjual yang sudah memberi persetujuan publikasi | Log gerbang/tamu household lain, daftar tetangga dengan nomor (tetangga di prototipe, `P/services/fixtures/world.js`) |
| Mitra/agen | Status lead miliknya | Apa pun tentang household |
| Merchant (P2) | Butir pesanan, blok, nama depan, telepon termasking/relai, dihapus N hari setelah selesai | Riwayat lain |
| Pengelola | Household, anggota (nama, peran, telepon termasking bawaan, dibuka dengan alasan + audit), tagihan | NIK/NPWP/KYC/AR developer |

### 4.4 Log akses CCTV dan PII sensitif

Bila CCTV masuk (P2):

- `camera_access_logs {viewer_user_id | viewer_member_id, camera_id, mode: live|playback|export, from, to, reason, ticket_id?, device_id, ip_hash, at}` (*append-only*, retensi ≥ retensi rekaman).
- Pemutaran ulang dan ekspor wajib `reason` + `ticket_id` (laporan kejadian) dan persetujuan pengelola. Rekaman tetap di vendor/NVR, dan Estora tidak menyimpan video (C-B11).
- `access_audit_logs` untuk pembukaan telepon/alamat penuh, ekspor daftar warga, dan pembukaan kuitansi orang lain oleh staf.

### 4.5 Batas penyalahgunaan

| Aksi | Batas awal (setelan `estate.*`) | Alasan |
|---|---|---|
| Minta OTP | ≤ 3/jam/nomor, ≤ 10/hari/nomor, ≤ 20/jam/IP; jeda 60 detik | Biaya WA, enumerasi |
| Verifikasi OTP | ≤ 5 percobaan per kode, lalu kode hangus; kunci 15 menit setelah 3 kode gagal | NIST SP 800-63B §5.2.2 mewajibkan pembatasan percobaan gagal |
| Undangan tamu | ≤ 20 aktif per household; jendela ≤ 24 jam (setelan); multi-hari hanya oleh pemilik | Penyalahgunaan sebagai akses permanen |
| Undang anggota | ≤ 10 undangan tertunda per household | Spam WA |
| Buka gerbang jarak jauh (P1) | ≤ 6/jam/anggota + verifikasi sisi gerbang | Geofence bisa dipalsukan (R5-10) |
| SOS | 1 aktif per household (indeks); pembatalan beruntun dicatat untuk ditinjau | Salah tekan; tidak memblokir darurat sungguhan |
| Niat bayar | 1 `pending` per tagihan; ≤ 10 dibuat/jam/household | Pembuatan VA berulang |
| Ekspor pengelola | Persetujuan + alasan + audit; ≤ N baris tanpa persetujuan kedua | Kebocoran massal |
| Verifikasi kode tamu (satpam) | ≤ 30/menit/perangkat; kode salah beruntun memicu peringatan | Tebak kode |

### 4.6 OTP dan sesi (prasyarat sebelum MVP)

- Kode dari `secrets.randbelow` (CSPRNG) dan disimpan sebagai HMAC. `attempts` dinaikkan secara atomik (`find_one_and_update` dengan `$inc` dan syarat `attempts < 5`).
- Satu tantangan aktif per (nomor, tujuan); OTP master dihapus dari produksi (P0-1).
- Token akses pendek (≤ 15 menit) + *refresh token* berotasi per perangkat (`app_devices`); pencabutan per perangkat dan "keluar dari semua perangkat".
- Saluran OTP lewat WA/SMS dikategorikan "*restricted*" oleh NIST SP 800-63B. Untuk aksi berisiko (gerbang/pintu), pertimbangkan pengikatan perangkat (kunci di *keystore*) sebagai faktor kedua.

---

## 5. Akar masalah di proses prototipe/spek dan pencegahannya

### 5.1 Akar masalah

| Kode | Akar | Bukti | Akibat bila terbawa |
|---|---|---|---|
| RC-1 | **Demo dulu, data belakangan.** Tenggat 5 hari untuk pitch, "semua fitur masuk", dan ±45→60 layar | `SPEC:7-12`, `SPEC:42`, `SPEC:63`, `SPEC:275` | Bentuk data dipilih supaya layar tampil, bukan supaya relasi benar (C-A04, C-A07) |
| RC-2 | **Klaim "backend tinggal disambungkan" tanpa kontrak** | `SPEC:14`, `SPEC:26` ("bentuknya meniru API"), `SPEC:235`; tetapi 57 pembacaan `useProto` langsung (C-A13) | Ilusi bahwa skema sudah ada; adaptor dan semantik tidak pernah ditinjau |
| RC-3 | **State klien sebagai kebenaran.** Aksi seperti `confirmPayment`, `checkInGuest`, `acceptSos` dirancang di klien | `P/services/api/payments.js:101-132`, `P/services/api/guard.js:24-49` | Fungsi demo menjadi "API" (C-A01): nominal dari klien, status lunas dari tombol |
| RC-4 | **Satu dunia, satu rumah, satu persona** | `world.unit` tunggal (C-A03); `RESIDENT = "Rina Ayu"` (`P/services/api/security.js:7`); `GUARD_NAME` (`P/services/api/guard.js:9`) | Tidak ada kunci lingkup; BOLA tak terlihat karena hanya ada satu objek |
| RC-5 | **Uji mengunci perilaku demo sebagai "benar"** | `P/__tests__/payments.test.js:61-68` mengharuskan pembayaran kedua **ditolak**; `security.test.js:94-104` menguji geofence klien sebagai syarat | Saat dibangun ulang, uji lama menjadi "spesifikasi" yang salah |
| RC-6 | **Keputusan bisnis/regulasi diambil *builder*** | `SPEC:273` ("keputusan berikut diambil oleh Claude"); pembayaran, metode e-wallet, dan poin tanpa tinjauan regulasi | Fitur uang tanpa dasar izin/pajak (R5-07…R5-09) |
| RC-7 | **Tidak ada pemeriksaan referensial atau kamus enum bersama** | C-A05, C-A10 | Rujukan menggantung dan status mustahil |

### 5.2 Persyaratan yang perlu ditambahkan ke spek sebelum membangun

Setiap fitur wajib punya **kartu desain data** sebelum tiket implementasi dibuka:

1. **Pemilik data dan pengendali PDP** (operator/developer), dasar pemrosesan per tujuan, kelas PII, dan retensi.
2. **Lingkup**: org/estate/household. Siapa boleh membaca/menulis, dalam matriks izin (§4.1).
3. **Mesin status**: diagram, transisi, penulis tunggal (modul), dan prasyarat CAS.
4. **Kunci bisnis dan idempotensi**: indeks unik (parsial), kunci idempotensi permintaan, dan perilaku pada duplikat.
5. **Uang**: buku (`book_id`), jurnal per peristiwa, pajak per baris, dan alur refund/reversal.
6. **Jalur tidak bahagia**: minimal baris yang relevan dari §3 dengan perilaku yang diharapkan.
7. **Pemeriksaan regulasi**: daftar aturan yang disentuh dan status konfirmasi hukum/pajak.

### 5.3 Kriteria penerimaan (contoh yang wajib diuji)

- Webhook yang sama dikirim 3×, ditambah polling, menghasilkan tepat 1 `payments`, 1 `estate_receipts`, dan 1 entri jurnal, dengan respons 200 ketiganya.
- Uang datang untuk intent `expired`/`cancelled` atau tagihan lunas: diterima, menjadi kredit/teralokasi, dan warga diberi tahu (kebalikan dari uji prototipe di RC-5).
- Kanal balapan VA + QRIS untuk satu tagihan: total kredit + alokasi = uang masuk.
- `handover.cancelled`: dalam satu peristiwa, semua undangan tamu aktif dicabut dan permintaan berikutnya anggota non-pemilik mendapat 404.
- Anggota dicabut: permintaan berikutnya ditolak, walau tokennya belum kedaluwarsa.
- Satpam di luar shift: 403 pada verifikasi tamu.
- BOLA: token household A terhadap semua endpoint household B = 404 (diturunkan otomatis dari OpenAPI).
- Pembayaran 23.50 WITA pada tanggal jatuh tempo di estate WITA tidak dihitung terlambat.
- Penolakan SOS ganda: dua `accept` paralel menghasilkan satu 200 dan satu 409.

### 5.4 Pendekatan *schema-first* dan uji kontrak

1. **Katalog skema dulu** (AM-7): definisikan model penyimpanan Pydantic per koleksi warga, turunkan `$jsonSchema` (`validationLevel: strict` untuk koleksi baru), indeks dari registri tunggal (AM-4), dan klasifikasi PII + retensi.
2. **OpenAPI sebagai kontrak:** DTO per layar (C-A13) ditulis di OpenAPI. Adaptor `P/services/api/*` diganti klien yang dibangkitkan dari OpenAPI. Mock prototipe memakai server mock dari kontrak yang sama, sehingga demo dan produksi berbagi bentuk.
3. **Uji kontrak dua arah:** uji berbasis skema/*property* (mis. Schemathesis) terhadap backend, dan uji konsumen dari aplikasi terhadap mock kontrak.
4. **Fixture garis waktu tunggal:** generator membuat dunia dari satu tanggal BAST per rumah dengan dua org, dua estate, dan banyak household. Pemeriksa referensial berjalan di CI (C-A05).
5. **Pemeriksa invarian terjadwal** (I-xx di §6.2) di produksi dan CI, misalnya Σ alokasi = `paid_amount` dan saldo kredit ≥ 0.
6. **Karantina prototipe:** lint melarang impor `frontend/src/prototype/services/**` dari kode produksi. Fungsi demo yang di produksi harus milik server (`confirmPayment`, `checkInGuest`, `acceptSos`) diberi nama `demo*`.

---

## 6. Target konkret MVP

### 6.0 Prasyarat (dari laporan gabungan dan R5)

Kerjakan sebelum koleksi baru:

- **P0-1 + R5-04:** OTP (CSPRNG, hash, batas percobaan, pembatas laju, hapus OTP master); lookup portal ber-`org_id`.
- **R5-06:** indeks unik parsial `unit_handovers(org_id, unit_id)` dengan `state='issued'`; `cancel()` CAS; `emit('handover.issued'/'handover.cancelled')` lewat outbox; tanggal BAST lokal.
- **P0-7 (E-01):** nomor dokumen berindeks unik, termasuk seri baru `TGH-IPL`, `KWT-IPL`, `RFD`.
- **P1-9 (E-24):** repository `scoped(db, org)`.
- **AM-6 + R5-15:** konvensi waktu; `estates.timezone`.
- **R5-17:** MongoDB *replica set* untuk transaksi multi-dokumen pada posting uang, **atau** pola outbox + penanganan idempoten. Saran: transaksi untuk posting uang, outbox untuk notifikasi/WA/vendor.

### 6.1 Koleksi MVP

Tipe: `str` (UUID kecuali disebut lain), `int` (rupiah/angka), `date` (`YYYY-MM-DD` lokal estate), `period` (`YYYY-MM`), `ts` (UTC ISO `now_iso()`), `enum` (kode di kamus `reference*`). Semua dokumen punya `id`, `org_id`, `created_at`, `updated_at`, `created_by {type, id}`, dan `version:int` untuk entitas bermesin status. **Koleksi C yang dipakai tanpa perubahan berarti:** `estate_announcements`, `resident_notifications`, `security_posts`, `security_shifts` (C §4.3).

#### A. Lingkup dan operator

**`estates`**

| Field | Tipe | Catatan |
|---|---|---|
| `project_id`, `cluster_ids[]` | str | `cluster_ids` kosong = seluruh proyek |
| `code`, `name` | str | `code` unik per org |
| `kind` | enum `landed`/`vertical` | |
| `timezone` | str IANA | bawaan `Asia/Jakarta` |
| `status` | enum `setup`/`active`/`archived` | |
| `settings_ref` | str | kunci `estate.*` di `settings_store` |

Indeks: unik `(org_id, code)`; `(org_id, project_id)`.

**`estate_operators`**: `kind` (enum, §2.2), `legal_name`, `party_ref?` (badan hukum/RT), `tax_profile {npwp_masked, npwp_enc?, is_pkp:bool, pkp_since:date?}`, `bank_accounts[] {bank_code, number_masked, number_enc, holder_name, purpose: collection|operational|refund}`, `contacts[]`. Indeks: `(org_id, kind)`.

**`operator_terms`**: `estate_id`, `operator_id`, `book_id`, `valid_from: date`, `valid_to: date?`, `scope_services[]` (enum: `keamanan`, `kebersihan`, `sampah`, `pju`, `taman`, `jalan_drainase`, `fasum`), `basis_doc {type, ref, file_id}`. Indeks: unik parsial `(org_id, estate_id)` bila `valid_to = null`.

**`ledger_books`**: `operator_id`, `estate_id`, `code`, `currency: 'IDR'`, `period_locked_until: period?`, `status`. Indeks: unik `(org_id, code)`.

#### B. Identitas, kepemilikan, rumah tangga

**`persons`** (registri orang domain kawasan; **bukan** `customers`)

| Field | Tipe | Catatan |
|---|---|---|
| `full_name` | str | |
| `phone_e164` | str? | E.164; anak boleh kosong |
| `email` | str? | lowercase |
| `is_minor` | bool | |
| `birth_year` | int? | hanya bila perlu menentukan status anak (PP 33/2026) |
| `guardian_person_ids[]` | str | wajib bila `is_minor` |
| `customer_id` | str? | **hanya** bila orang ini pelanggan developer (tautan, bukan salinan KYC) |
| `portal_user_id` | str? | akun login |
| `deceased_at` | date? | |
| `merged_into` | str? | |
| `pii_class` | enum | untuk katalog |

Indeks: unik parsial `(org_id, phone_e164)` bila `phone_e164` string dan `merged_into` null; `(org_id, customer_id)` *sparse*.

Validator: `is_minor = true ⇒ guardian_person_ids` tidak kosong.

**`unit_ownerships`**

| Field | Tipe | Catatan |
|---|---|---|
| `unit_id`, `estate_id` | str | |
| `basis` | enum `bast_developer`/`ajb_resale`/`waris`/`hibah`/`lelang`/`koreksi` | |
| `handover_id`, `deal_id` | str? | wajib bila `basis = bast_developer` |
| `parties[]` | `{person_id, role: owner|co_owner, share_pct?}` | ≥ 1 `owner` |
| `valid_from`, `valid_to` | date | |
| `status` | enum `pending_verification`/`active`/`ended`/`disputed` | |
| `evidence_file_ids[]` | str | wajib selain BAST |
| `verified_by_user_id`, `verified_at` | | |

Indeks: unik parsial `(org_id, unit_id)` bila `status ∈ {active, disputed}`; `(org_id, "parties.person_id")`.

**`households`** (menggantikan rancangan C, dengan perubahan)

| Field | Tipe | Catatan |
|---|---|---|
| `estate_id`, `unit_id`, `unit_code` (*snapshot*) | str | |
| `ownership_id` | str | kepemilikan yang melahirkannya |
| `status` | enum `pending_activation`/`active`/`suspended`/`in_succession`/`pending_transfer`/`ended` | |
| `occupancy` | enum `owner_occupied`/`rented`/`vacant` | cermin `occupancy_periods` aktif |
| `bill_to` | `{type: person|operator_internal, person_id, name_snapshot}` | pembayar IPL (D-03) |
| `billing_basis` | `{doc_type, doc_ref, version, accepted_at, accepted_by_person_id}` | §1.2 |
| `ipl_start_period` | period | dari aturan D-07 |
| `emergency_contacts[]` | `{id, name, phone_e164, relation(enum)}` | ≤ 10 |
| `started_on`, `ended_on` | date | |
| `status_reason`, `status_event_id` | str | event BAST/peralihan |

Indeks: unik parsial `(org_id, unit_id)` bila `status ∉ {ended}`; `(org_id, estate_id, status)`.

**`household_members`**

| Field | Tipe | Catatan |
|---|---|---|
| `household_id`, `estate_id`, `unit_id` | str | |
| `person_id` | str | |
| `role` | enum (§4.1) | |
| `resides` | bool | |
| `permissions[]` | enum | ⊆ izin maksimum peran (validasi server) |
| `valid_from`, `valid_until` | date | wajib untuk `tenant_*`, `helper` |
| `lease_ref` | `{file_id?, note}`? | penyewa |
| `invite` | `{status: invited|accepted|expired|cancelled, token_hash, expires_at, invited_by_member_id, accepted_at}` | |
| `status` | enum `invited`/`active`/`revoked`/`expired` | |
| `revoked_at`, `revoked_by`, `revoked_reason` | | `lease_ended`, `bast_cancelled`, `owner_action`, … |
| `purge_after` | ts? | setelah berakhir + retensi |

Indeks:

- unik parsial `(org_id, household_id, person_id)` bila `status ∈ {invited, active}`;
- `(org_id, person_id, status)`;
- unik `invite.token_hash` *sparse*;
- TTL `purge_after`.

**`occupancy_periods`**: `household_id`, `unit_id`, `occupant_type` (`owner`/`tenant`/`vacant`), `from: date`, `to: date?`. Indeks: unik parsial `(org_id, unit_id)` bila `to = null`.

**`consent_records`** (*append-only*): `person_id`, `given_by_person_id` (wali untuk anak), `purpose` (enum: `tata_tertib_kawasan`, `pdp_layanan_warga`, `wa_notifikasi`, `wa_promosi`, `publikasi_penjual`, `cctv_rumah`, …), `text_version`, `action: grant|withdraw`, `channel: app|paper|wa`, `evidence {file_id?, ip_hash, device_id}`, `at`. Indeks: `(org_id, person_id, purpose, at)`.

**`app_devices`**: `portal_user_id`, `device_id`, `platform`, `refresh_hash`, `created_at`, `last_seen_at`, `revoked_at`, `revoked_by`, `push_token_enc?`. Indeks: unik `(portal_user_id, device_id)`; `(refresh_hash)`.

**`otp_challenges`** (pengganti `portal_otps`): `org_id?`, `phone_e164`, `purpose` (`login`/`step_up`/`change_phone`), `code_hmac`, `attempts:int`, `max_attempts:int`, `expires_at`, `consumed_at`, `ip_hash`. Indeks: unik parsial `(phone_e164, purpose)` bila `consumed_at = null`; TTL `expires_at`.

#### C. Tagihan dan uang

**`ipl_tariffs`**: `book_id`, `estate_id`, `cluster_id?`, `unit_type_code?`, `components[] {code, label, basis: flat|per_m2_tanah|per_m2_bangunan, rate:int, tax_category}`, `effective_from: period`, `effective_to: period?`, `approval_ref {type: musyawarah|ppsrs|kontrak|operator, file_id}`, `approved_by`. Indeks: `(org_id, book_id, effective_from)`. Validator: periode tidak tumpang-tindih untuk kombinasi yang sama (diperiksa di modul penulis).

**`bill_runs`** (= `ipl_bill_batches` C): `book_id`, `estate_id`, `kind`, `period`, `status` (`draft`/`issued`/`cancelled`), `unit_count`, `total`, `issued_by`, `issued_at`. Indeks: unik parsial `(org_id, book_id, kind, period)` bila `status ≠ cancelled`.

**`resident_bills`** (rancangan C + perubahan)

| Field | Tipe | Catatan |
|---|---|---|
| `book_id`, `estate_id`, `unit_id`, `household_id` | str | |
| `number` | str | `TGH-IPL/…` dari `sequences`; unik |
| `kind` | enum `ipl`/`air`/`denda`/`fasilitas`/`penyesuaian` | |
| `period` | period? | |
| `bill_to` | `{person_id, name_snapshot}` | |
| `run_id`, `tariff_id`, `adjusts_bill_id?` | str | |
| `lines[]` | `{code, label, amount:int, tax_category, dpp:int, ppn:int}` | |
| `total` | int | = Σ `lines.amount` + Σ `ppn` |
| `paid_amount` | int | = Σ alokasi aktif (dipelihara modul penulis) |
| `status` | enum `draft`/`issued`/`partially_paid`/`paid`/`void`/`written_off` | |
| `due_date` | date | lokal estate |
| `tax_invoice_no`, `tax_reported_at` | str?, ts? | |
| `void_reason`, `voided_by`, `written_off_by`, `write_off_ref` | | |

Indeks:

- unik `(org_id, number)`;
- unik parsial `(org_id, household_id, kind, period)` bila `kind ∈ {ipl, air}` dan `status ∉ {void}`;
- `(org_id, book_id, period, status)`;
- `(org_id, household_id, status, due_date)`.

Contoh validator (dipotong):

```json
{"$jsonSchema": {
  "bsonType": "object",
  "required": ["id","org_id","book_id","estate_id","unit_id","household_id","number","kind","lines","total","paid_amount","status","due_date","version"],
  "properties": {
    "kind": {"enum": ["ipl","air","denda","fasilitas","penyesuaian"]},
    "period": {"bsonType": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$"},
    "due_date": {"bsonType": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
    "total": {"bsonType": ["int","long"], "minimum": 0},
    "paid_amount": {"bsonType": ["int","long"], "minimum": 0},
    "status": {"enum": ["draft","issued","partially_paid","paid","void","written_off"]},
    "lines": {"bsonType": "array", "minItems": 1, "items": {"bsonType": "object",
      "required": ["code","amount","tax_category"],
      "properties": {"amount": {"bsonType": ["int","long"]},
        "tax_category": {"enum": ["ppn_service","non_object_member_dues","pass_through_utility","penalty","deposit"]}}}}
  }}}
```

**`payment_intents`** (rancangan C + perubahan: **bukan** tempat uang)

| Field | Tipe | Catatan |
|---|---|---|
| `book_id`, `household_id`, `payer_portal_user_id` | str | |
| `target_type` | enum `resident_bill` (MVP); kelak `facility_booking`, `market_order` | |
| `target_ids[]`, `target_key` | str | hash id terurut |
| `amount` | int | dihitung server = sisa saat dibuat |
| `fee_amount`, `fee_bearer` | int, enum `merchant`/`payer` | QRIS: wajib `merchant` |
| `channel` | enum `va`/`qris`/`ewallet` | |
| `provider`, `provider_intent_ref`, `bank_code` | str | |
| `va_mode` | enum `closed_amount`/`open_amount_static` | |
| `va_number` / `qr_payload` / `checkout_url` | str | |
| `expires_at` | ts | |
| `status` | enum `created`/`pending`/`succeeded`/`expired`/`failed`/`cancelled` | |
| `superseded_by`, `idempotency_key` | str | |
| `last_polled_at`, `poll_attempts` | ts, int | |

Indeks:

- unik parsial `(org_id, target_type, target_key)` bila `status ∈ {created, pending}`;
- unik `(org_id, idempotency_key)`;
- unik `(provider, provider_intent_ref)` *sparse*;
- `(status, last_polled_at)` untuk penyapu.

**`payments`** (BARU, uang yang benar-benar masuk)

| Field | Tipe | Catatan |
|---|---|---|
| `book_id`, `estate_id`, `household_id` | str | |
| `intent_id` | str? | kosong bila dari bank/manual |
| `source` | enum `webhook`/`poll`/`settlement_recon`/`bank_match`/`manual_proof` | |
| `provider`, `provider_txn_id` | str | |
| `channel` | enum | |
| `gross_amount`, `fee_amount`, `net_amount` | int | |
| `paid_at` | ts | dari PJP/bank |
| `received_at` | ts | server |
| `late` | bool | intent sudah tidak `pending` saat uang datang |
| `payer` | `{name, masked_account}` | |
| `status` | enum `received`/`allocated`/`credited`/`partially_refunded`/`refunded`/`reversed` | |
| `allocated_amount`, `credited_amount`, `refunded_amount` | int | |
| `receipt_id`, `ledger_entry_ids[]` | str | |
| `proof_submission_id` | str? | jalur unggah bukti |

Indeks: unik `(provider, provider_txn_id)`; `(org_id, household_id, paid_at)`; `(org_id, book_id, paid_at)`.

Validator: `gross_amount > 0`; `allocated + credited + refunded ≤ gross_amount`.

**`payment_provider_events`** (= `payment_webhook_events` C, diperluas): `provider`, `event_key` (id peristiwa atau hash muatan kanonis), `external_id?` (SNAP), `signature_ok:bool`, `payload_sha256`, `payload_enc?`, `received_at`, `processed_at`, `result` (`created_payment`/`duplicate`/`ignored`/`error`), `error`, `payment_id?`. Indeks: unik `(provider, event_key)`; TTL muatan setelah N hari (metadata tetap).

**`payment_allocations`**: `payment_id?`, `credit_entry_id?` (salah satu wajib), `bill_id`, `amount:int>0`, `component` (`principal`/`penalty`/`tax`), `reversed_at?`. Indeks: `(org_id, bill_id)`; `(org_id, payment_id)`.

**`household_credit_entries`** (*append-only*): `household_id`, `book_id`, `delta:int` (≠ 0), `reason` (`overpayment`, `late_payment`, `prepayment`, `applied_to_bill`, `refund`, `refund_failed_return`, `transfer_out_operator_handover`), `ref {type, id}`, `balance_after:int ≥ 0`, `seq:int`. Indeks: unik `(org_id, household_id, book_id, seq)`. Penulisan: CAS pada `seq` terakhir.

**`estate_receipts`** (rancangan C + perubahan): `book_id`, `number` (`KWT-IPL`, unik per org+buku+tahun), `payment_id` (unik), `household_id`, `unit_id`, `amount`, `allocations_snapshot[]`, `credited_amount`, `status` (`issued`/`cancelled_by_reversal`), `pdf_file_id`. Indeks: unik `(org_id, number)`; unik `(org_id, payment_id)`.

**`refunds`**: `payment_id`, `household_id`, `book_id`, `amount`, `reason`, `destination {bank_code, number_enc, holder_name}`, `requested_by`, `approved_by` (≠ `requested_by`), `status` (`requested`/`approved`/`processing`/`succeeded`/`failed`/`rejected`), `provider_ref`, `version`. Indeks: `(org_id, status)`; unik `(org_id, idempotency_key)`.

**`estate_accounts`**: `book_id`, `code`, `name`, `class` (`asset`/`liability`/`equity`/`revenue`/`expense`), `subtype` (`bank`, `psp_clearing`, `receivable`, `member_credit`, `refund_payable`, `vat_out`, `dues_revenue`, `penalty_revenue`, `mdr_expense`, …), `active`. Indeks: unik `(org_id, book_id, code)`.

**`estate_ledger_entries`** (*append-only*, pengganti `estate_cash_entries` C): `book_id`, `entry_date: date`, `period` (turunan, zona estate), `source_event` (mis. `bill_issued:<id>`, `payment:<id>`, `refund:<id>`, `expense:<id>`), `lines[] {account_id, debit:int, credit:int, household_id?, unit_id?}`, `description`, `file_ids[]`, `reverses_entry_id?`, `posted_by`. Indeks: unik `(org_id, book_id, source_event)` (pelajaran E-02); `(org_id, book_id, period)`. Validator: Σ`debit` = Σ`credit` > 0 (modul penulis) dan tidak boleh ditulis ke periode terkunci.

**`expenses`** (kas keluar berdokumen, P0 bila laporan kas di MVP): `book_id`, `category` (enum), `amount`, `paid_on`, `vendor_name`, `file_ids[]`, `approved_by`, `ledger_entry_id`, `status`.

#### D. Keamanan

**`guest_passes`** (rancangan C + perubahan): tambah `max_uses`, `use_count`, `qr_sig_key_id`, `status` (`active`/`revoked`/`closed`; terjadwal/kedaluwarsa = turunan), `anomaly[]`, `created_by_member_id`, `purpose` (enum). Kode disimpan `code_hmac` + `code_last2`; QR berisi `{pass_id, estate_id, valid_from, valid_until, nonce}` bertanda tangan. Indeks: unik parsial `(org_id, estate_id, code_hmac)` bila `status = active`; `(org_id, household_id, valid_until)`; TTL `purge_after`.

**`gate_devices`**: `estate_id`, `post_id`, `kind` (`guard_phone`/`gate_controller`), `key_id`, `last_sync_at`, `clock_offset_ms`, `last_seq`, `revoked_at`. Indeks: unik `(org_id, estate_id, key_id)`.

**`gate_events`** (rancangan C + perubahan): tambah `device_id`, `client_event_id`, `device_seq`, `device_time`, `received_at`, `anomaly[]`, `recorded_by_user_id`. Indeks: unik `(device_id, device_seq)`; unik `(org_id, client_event_id)`; `(org_id, household_id, at)`; TTL `purge_after`.

**`sos_events`**: seperti C, ditambah `escalations[] {at, to, channel, result}`, `on_duty_snapshot[]` (user id satpam yang bertugas saat dikirim), dan `type` tanpa detail medis.

#### E. Kepatuhan dan keandalan

- **`outbox_events`**: `topic` (`handover.issued`, `household.suspended`, `payment.received`, …), `aggregate {type, id}`, `payload`, `status` (`pending`/`dispatched`/`failed`), `attempts`, `available_at`, `dedup_key`. Indeks: unik `dedup_key`; `(status, available_at)`.
- **`access_audit_logs`** (*append-only*): `actor {type, id}`, `action` (`reveal_phone`, `export`, `view_receipt_other`, `camera_view`), `target {type, id}`, `reason`, `at`, `ip_hash`. TTL sesuai keputusan (≥ 1 tahun).
- **`data_subject_requests`**: `person_id`, `type` (`access`/`correction`/`deletion`/`withdraw_consent`/`objection`), `status`, `due_at`, `handled_by`, `outcome`, `legal_hold_refs[]`.
- **`processing_activities`**, **`vendor_processors`**, **`breach_incidents`**: registri organisasional (bisa dokumen, tetapi disimpan terstruktur agar bisa diaudit): tujuan, dasar, kategori data, retensi, prosesor, perjanjian, serta waktu deteksi/notifikasi untuk insiden.

**Perluasan koleksi yang ada:** sama dengan C §4.2, dengan tambahan:

- `portal_users.person_id`;
- `unit_handovers`: emit lewat outbox dan indeks unik aktif;
- `complaints`/`warranty_claims`: `household_id`, `reporter_person_id`;
- `users`: `vendor_party_id` untuk satpam alih daya;
- `settings_store`: kunci `estate.retention.*`, `estate.limits.*`, `estate.allocation_rule`.

### 6.2 Invarian

| ID | Invarian | Ditegakkan oleh |
|---|---|---|
| I-01 | Maksimal satu `unit_ownerships` aktif/sengketa per unit, satu `households` tidak-berakhir per unit, satu `occupancy_periods` terbuka per unit | Indeks unik parsial |
| I-02 | `households.ownership_id` menunjuk kepemilikan `active`; `households.unit_id` = `ownership.unit_id` | Modul household (penulis tunggal) + pemeriksa terjadwal |
| I-03 | Dokumen domain warga membawa `org_id` + `estate_id`. Dokumen ber-household membawa `household_id` dan `unit_id` yang cocok dengan household-nya | Validator + repository terscope |
| I-04 | `household_members.permissions` ⊆ izin maksimum `role`. `minor` tanpa `portal_user_id`, kecuali ada `consent_records` wali yang aktif | Modul household |
| I-05 | `persons.customer_id` hanya ada bila orang itu pihak `customers` developer. Anggota non-pemilik tidak pernah mendapat `customer_id` (C-B01) | Modul household + uji |
| I-06 | `resident_bills.paid_amount` = Σ `payment_allocations` aktif ke tagihan itu ≤ `total`. Status diturunkan dari `paid_amount` | Modul billing (CAS `version`) |
| I-07 | Untuk `payments` yang selesai diproses: `gross_amount` = `allocated_amount` + `credited_amount` + `refunded_amount` (tidak ada uang tak bertuan) | Modul pembayaran + pemeriksa harian |
| I-08 | Saldo kredit household ≥ 0 per buku; kredit hanya dipakai untuk tagihan household dan buku yang sama; tidak ada transfer antar-household | Penulisan CAS `seq` |
| I-09 | Setiap `estate_ledger_entries` seimbang; `source_event` unik per buku; tidak ada penulisan ke periode terkunci; koreksi hanya lewat pembalikan | Indeks + modul ledger |
| I-10 | Σ Piutang IPL (buku) = Σ sisa tagihan `issued`/`partially_paid`. Σ Titipan warga = Σ saldo kredit | Pemeriksa rekonsiliasi |
| I-11 | Maksimal satu `payment_intents` `created`/`pending` per `target_key`. `amount` intent = sisa tagihan saat dibuat (server) | Indeks + modul pembayaran |
| I-12 | `payments` unik per `(provider, provider_txn_id)`; `payment_provider_events` unik per `(provider, event_key)` | Indeks |
| I-13 | Tidak ada PIN/OTP/kode tamu/token undangan polos; rekening disimpan terenkripsi + termasking | Validator (tidak ada field `pin`/`code`) + tinjauan |
| I-14 | `period`/`due_date` dalam zona `estates.timezone`; `*_at` UTC dengan satu format | Validator pola + fungsi waktu tunggal |
| I-15 | Undangan tamu: `valid_until − valid_from` ≤ batas setelan; `use_count ≤ max_uses` kecuali ditandai `anomaly` | Modul keamanan |
| I-16 | Maksimal satu SOS `sent`/`accepted` per household | Indeks unik parsial |
| I-17 | Setiap transisi status punya entri riwayat/aktivitas dengan aktor | Modul penulis |

### 6.3 Mesin status: penulis tunggal

| Entitas | Field status | Modul penulis (satu-satunya) | Transisi sah (dari → ke) | Pemicu |
|---|---|---|---|---|
| `unit_ownerships` | `status` | `estate_household.py` | `pending_verification→active`, `active→ended`, `active↔disputed` | event BAST; verifikasi pengelola |
| `households` | `status` | `estate_household.py` | lihat §2.6a | outbox `handover.*`, peralihan, wafat, aksi pengelola |
| `household_members` | `status` | `estate_household.py` | `invited→active/expired`, `active→revoked/expired` | undangan, penyapu `valid_until`, aksi pemilik |
| `bill_runs`, `resident_bills` | `status` | `estate_billing.py` | lihat §2.6b | `bill_run.issue`, alokasi, void, *write-off* |
| `payment_intents` | `status` | `estate_payments.py` | `created→pending→succeeded/expired/failed/cancelled`; `expired/cancelled→succeeded` (terlambat) | API warga, webhook, penyapu |
| `payments`, `payment_allocations`, `household_credit_entries` | `status` | `estate_payments.py` (dalam transaksi) | lihat §2.6b | webhook/polling/rekonsiliasi/bukti |
| `refunds` | `status` | `estate_payments.py` | `requested→approved→processing→succeeded/failed`; `requested→rejected` | *maker-checker*, PJP |
| `estate_ledger_entries` | — (*append-only*) | `estate_ledger.py` | — | event uang |
| `guest_passes` | `status` | `estate_security.py` | lihat §2.6c | warga, satpam/perangkat, penyapu |
| `sos_events` | `status` | `estate_security.py` | `sent→accepted→resolved`, `sent→cancelled`, `accepted→false_alarm` | warga, satpam |

Semua transisi berbentuk `update_one({"id", "org_id", "status": {"$in": from}, "version": v}, {"$set": {...}, "$inc": {"version": 1}})` dengan pemeriksaan `matched_count`. Uji CI "pemilik penulis" gagal bila field status ditulis di luar modulnya (AM-3).

### 6.4 Aturan otorisasi API (MVP)

| Kelompok endpoint | Aktor | Pemeriksaan | Catatan |
|---|---|---|---|
| `POST /auth/otp/request`, `/auth/otp/verify` | publik | pembatas laju (§4.5), CSPRNG, hash | Respons seragam (tidak membocorkan nomor terdaftar) |
| `POST /auth/refresh`, `DELETE /me/devices/{id}` | akun | `app_devices` tidak dicabut | Cabut perangkat sendiri/semua |
| `GET /resident/v1/me/households` | akun | keanggotaan aktif | Daftar rumah tangga milik akun saja |
| `GET/POST /resident/v1/households/{hid}/members` | anggota | `members.manage` untuk tulis; *step-up* | Pemilik tidak bisa memberi izin di atas batas peran |
| `GET /resident/v1/households/{hid}/bills`, `POST …/payment-intents` | anggota | `bills.view`/`bills.pay` | Nominal dari server; `Idempotency-Key` wajib |
| `GET /resident/v1/households/{hid}/payments`, `…/receipts/{id}` | anggota | `bills.view` | Gabungan *read-model* dengan kuitansi developer **hanya** bila akun juga pembeli (lewat `/portal/*`) |
| `POST /resident/v1/households/{hid}/guest-passes`, `DELETE …/{id}` | anggota | `guests.invite` + household `active` + batas | |
| `GET /resident/v1/households/{hid}/gate-events` | anggota | `guests.invite` | Hanya baris household itu |
| `POST /resident/v1/households/{hid}/sos`, `POST …/sos/{id}/cancel` | anggota | `sos.send` | Unik aktif |
| `POST /guard/v1/estates/{eid}/guest-checks` | satpam | `require_on_duty` | DTO minimal |
| `POST /guard/v1/estates/{eid}/sos/{id}/accept|resolve` | satpam | `require_on_duty`, CAS | 409 bila kalah |
| `POST /guard/v1/devices/{did}/events:sync` | perangkat gerbang | kunci perangkat tidak dicabut | Idempoten per `(device_id, device_seq)` |
| `/manager/v1/estates/{eid}/…` (household, tarif, bill run, laporan) | pengelola | peran + estate; uang = `pengelola_finance` | Ekspor/pembukaan PII → `access_audit_logs` |
| `POST /manager/v1/refunds/{id}/approve` | pengelola | *checker* ≠ *maker* | |
| `POST /webhooks/payments/{provider}` | PJP | tanda tangan + jendela waktu | Selalu 200 setelah peristiwa tersimpan |

### 6.5 Urutan bangun dan cakupan MVP

1. **Prasyarat** §6.0.
2. **Identitas dan rumah tangga:** `estates`, `estate_operators`, `operator_terms`, `ledger_books`, `persons`, `unit_ownerships`, `households`, `household_members`, `occupancy_periods`, `consent_records`, `app_devices`, `otp_challenges`, outbox BAST.
3. **Tagihan tanpa gateway dulu:** `ipl_tariffs`, `bill_runs`, `resident_bills`, `payments` (sumber `manual_proof`/`bank_match`), `payment_allocations`, `household_credit_entries`, `estate_receipts`, `estate_accounts`, `estate_ledger_entries`, `expenses`, laporan kas turunan.
4. **Gateway:** `payment_intents`, `payment_provider_events`, penyapu/polling, rekonsiliasi settlement, `refunds`.
5. **Keamanan:** `guest_passes`, `gate_devices`, `gate_events`, `sos_events`, `security_posts`, `security_shifts`.
6. **Komunikasi:** `resident_notifications`, `estate_announcements`, perluasan `complaints`/`warranty_claims`.
7. **Kepatuhan:** `access_audit_logs`, `data_subject_requests`, registri PDP, DPIA selesai **sebelum** go-live.

**Di luar MVP:** CCTV (rumah/kawasan), kunci pintu, buka gerbang jarak jauh (P1 dengan verifikasi sisi gerbang), PPOB, pasar/jasa (P2 via PJP *split*), poin, dompet (tidak dibangun), energi, polling mengikat.

---

## 7. Keputusan pemilik (rekomendasi dan alasan)

| # | Pertanyaan | Pilihan | Rekomendasi ★ | Alasan regulasi/desain |
|---|---|---|---|---|
| D-01 (K-P1) | Operator dan pemilik dana IPL | a) divisi developer, IPL di GL developer · b) badan pengelola/anak usaha dengan buku sendiri · c) paguyuban/RT, Estora hanya mencatat | ★ **Buku terpisah (`ledger_books`) apa pun operatornya.** Developer boleh menjadi operator sementara dengan rekening penampungan atas nama operator. Bila operator pihak ketiga melayani banyak developer, ia menjadi org sendiri | Dana warga ≠ pendapatan developer. Operator berganti saat PSU diserahkan/paguyuban terbentuk (UU 1/2011 Pasal 47; Permendagri 15/2026). Perlakuan PPN berbeda per jenis operator (ND-4/PJ/PJ.02/2025, analogi). GL Estora satu entitas per org (R5-01). Perlu dikonfirmasi ke konsultan hukum/pajak |
| D-02 (K-P2) | Identitas login | a) per org (sekarang) · b) global per nomor + keanggotaan per org | ★ (b) untuk desain. MVP boleh (a) **asal** aktivasi hanya lewat undangan/tautan estate, tanpa pencarian nomor lintas org | Cegah enumerasi lintas tenant (E-13); satu warga bisa punya rumah di dua developer (R5-18) |
| D-03 (K-P2) | Siapa boleh masuk; pembayar IPL | Pemilik saja · pemilik + anggota dewasa + penyewa · semua | ★ Pemilik/co-pemilik, anggota dewasa, penyewa utama/anggota penyewa. Anak dan ART tanpa akun secara bawaan. `bill_to` = pemilik secara bawaan; boleh dialihkan ke penyewa dengan persetujuan pemilik | Data anak: persetujuan wali terverifikasi (UU PDP Pasal 25; PP 33/2026). Kewajiban IPL melekat pada perjanjian pemilik (§1.2) |
| D-04 (K-P3) | Jalur bayar MVP | Unggah bukti saja · PJP VA/QRIS · keduanya | ★ Mulai dengan unggah bukti + pencocokan mutasi (tahap 3 §6.5), lalu PJP berizin dengan VA berjumlah tetap per niat bayar + QRIS dinamis (API SNAP). VA statis per unit di P1 | Izin PJP ada di penyedia (PBI 23/6/2021 Pasal 11); SNAP (PADG 23/15/PADG/2021). VA berjumlah tetap mengurangi bayar-sebagian |
| D-05 | Urutan alokasi bayar sebagian/terbuka | Tertua dulu · pilihan warga · denda dulu | ★ Tagihan tertua dulu; dalam satu tagihan, pokok sebelum denda; tulis di tata tertib | Ramah konsumen, mencegah denda berbunga; perlu dasar tertulis |
| D-06 | Lebih bayar | Refund otomatis · kredit · ditolak | ★ Kredit household otomatis (titipan), dipakai untuk tagihan berikutnya, bisa direfund; tidak bisa dipakai di pasar/PPOB/transfer | Menghindari unsur uang elektronik *open loop* (PBI 23/6/2021 Pasal 156, 158); uang yang sudah masuk tidak bisa "ditolak" |
| D-07 (K-P5) | Awal IPL; unit belum dihuni; BAST batal | Dari tanggal BAST prorata · bulan berikutnya | ★ Bulan berikutnya setelah tanggal BAST lokal (kecuali PPJB menyatakan lain). Unit stok belum terjual: developer sebagai pemilik membayar (keputusan bisnis). BAST batal: tagihan yang terbit di-void bila unit tidak pernah dihuni; bila dihuni, tetap ditagih | Dasar penagihan kontraktual; hindari tagihan tanpa penerimaan rumah (C-A02) |
| D-08 (K-P10) | Tunggakan saat jual kembali/waris; garansi pasca-jual | Tunggakan ikut unit · tetap pada pihak lama | ★ Tetap pada `bill_to` lama. Pengelola menerbitkan surat keterangan bebas tunggakan sebelum AJB. Garansi struktural mengikuti unit sampai habis (dibaca dari BAST lewat unit), bukan dari deal | Utang bersifat perdata/personal (perlu dikonfirmasi ke konsultan hukum); privasi pemilik lama |
| D-09 (K-P7) | CCTV dan retensi | — | ★ Tanpa CCTV di MVP. Kelak: kawasan hanya satpam/pengelola, tanpa grid untuk warga; CCTV rumah hanya untuk penghuni yang `resides`. Retensi usulan: `gate_events`/`guest_passes` 90 hari setelah berakhir; `sos_events` 2 tahun; `household_members` penyewa 1 tahun setelah berakhir (anonimkan); `camera_access_logs`/`access_audit_logs` 2 tahun; tagihan/kuitansi selama kewajiban pembukuan (perlu dikonfirmasi) | UU PDP Pasal 16 ayat (2) huruf g, 17, 34; minimisasi |
| D-10 (K-P4) | Batas kawasan | Proyek · cluster · bebas | ★ Entitas `estates` (bawaan = satu proyek) dengan `cluster_ids` opsional | Operator dan tarif bisa berbeda per cluster; tidak mengunci ke proyek |
| D-11 (K-P6) | Perutean tiket | `complaints` diperluas · koleksi baru | ★ `complaints` diperluas (`responsible: developer|operator`, `book_id`/`estate_id`) + `warranty_claims` untuk kerusakan bergaransi | Hindari kosakata ketiga (B-06); RBAC per operator |
| D-12 (K-P8) | Pasar, PPOB, poin, dompet | — | ★ Tidak di MVP. P2 lewat PJP *split settlement*; dompet tidak dibangun; poin tidak dapat diuangkan | PBI 23/6/2021 Pasal 4 ayat (3) huruf e, 11, 156–162; PMK 37/2025 |
| D-13 | Satpam alih daya | Staf internal · alih daya | ★ Tetap `users` dengan `vendor_party_id`, akses hanya saat shift, perjanjian prosesor | UU PDP Pasal 51 |
| D-14 | Polling/iuran | Mengikat · konsultatif | ★ Konsultatif di aplikasi. Keputusan iuran/tarif berlaku lewat notulen musyawarah/rapat yang diunggah (`approval_ref`); kelayakan suara per unit (pemilik) | Dasar iuran tapak = musyawarah/kontrak; rusun = rapat PPPSRS |
| D-15 | Kapan DPIA dan DPO | Sebelum go-live · sesudah | ★ DPIA sebelum go-live fitur keamanan/tagihan; tunjuk DPO; perjanjian prosesor dengan PJP/WA/vendor IoT/satpam | UU PDP Pasal 34, 51, 53; PP 33/2026 berlaku 16 Januari 2027 |

---

## 8. Rincian temuan R5

Format: **Bukti** · **Akibat** · **Penyebab** · **Rekomendasi**. Rekomendasi detail ada di §6/§7.

**R5-01 · Kritis · Operator kawasan dan buku uang tidak dimodelkan** (C-B02, C-B10)
- **Bukti:** GL hanya mengenal satu bagan akun per `org_id`; tenant = batas isolasi uang (`B/routers/orgs_router.py:1-11` "All money/data stays isolated by org_id"). C §4.6 menyisakan pilihan "IPL di GL developer". Fixture menyebut penulis IPL "Bendahara RT" sementara IPL diterbitkan pengelola (C §5-1). Tidak ada konsep PSU/operator di backend (pencarian `ipl|psu|prasarana` hanya menemukan kategori biaya).
- **Akibat:** dana warga bercampur dengan pendapatan developer, perlakuan pajak salah, dan serah terima ke paguyuban/badan lain tidak bisa dilakukan tanpa memilah ulang data.
- **Penyebab:** model satu dunia; konsep "pengelola" dimodelkan sebagai layar, bukan pihak hukum.
- **Rekomendasi:** `estates`, `estate_operators`, `operator_terms`, `ledger_books`, `operator_handovers`; D-01.

**R5-02 · Kritis · Buku kas tunggal tidak cukup** (C-A07, C-B02)
- **Bukti:** C §4.3 `estate_cash_entries {direction in/out, category, amount}`.
- **Akibat:** buku kas tunggal tidak bisa menyajikan piutang IPL (tagihan terbit belum dibayar), titipan lebih bayar, kliring PJP (uang di PJP belum *settle*), utang refund, PPN keluaran, dan *write-off*. Neraca kawasan dan rekonsiliasi mustahil.
- **Penyebab:** laporan kas warga (W12) dijadikan model data.
- **Rekomendasi:** `estate_accounts` + `estate_ledger_entries` *double-entry*; laporan kas = turunan.

**R5-03 · Kritis · Niat bayar ≠ uang masuk; fakta uang ditolak** (C-A01, C-B04)
- **Bukti:**
  - `confirmPayment` melempar "Tagihan ini sudah lunas" untuk pembayaran kedua (`P/services/api/payments.js:111`), dan ujinya mengharuskan penolakan itu (`P/__tests__/payments.test.js:61-68`).
  - `expiresAt` dibuat (`:86`) tetapi tidak diperiksa saat konfirmasi.
  - Membuat niat bayar mengubah status **tagihan** menjadi `pending` (`:91`).
  - `apply_receipt` menolak lebih bayar kecuali `allow_overpay` (`B/finance_engine.py:514-547`).
  - Rancangan C menyimpan `provider_ref`/`paid_at` di `payment_intents` (satu intent = satu pembayaran).
- **Akibat:** dengan VA terbuka, balapan kanal, atau callback terlambat, uang warga masuk rekening tanpa catatan. Webhook gagal lalu dicoba ulang ±24 jam (dokumentasi Xendit), dan tagihan "menunggu" menghentikan pengingat.
- **Penyebab:** simulasi pembayaran sebagai aksi klien (RC-3, RC-5).
- **Rekomendasi:** `payments` terpisah dengan unik `(provider, provider_txn_id)`; alokasi; kredit; refund; status tagihan hanya dari alokasi; jalur gateway selalu menerima uang.

**R5-04 · Kritis · OTP portal tidak layak untuk aplikasi yang membuka gerbang** (§3.5, E-13, C-A14)
- **Bukti:**
  - `gen_otp` memakai `random.randint` (`B/notifications.py:44-45`), bukan CSPRNG.
  - Kode disimpan polos di `portal_otps` (`B/routers/portal_router.py:98-102`).
  - `attempts: 0` di-set tetapi tidak pernah dinaikkan atau diperiksa di `verify_otp` (`:124-137`).
  - Tidak ada pembatas laju di kode (pencarian `limiter|rate_limit|slowapi` nihil) maupun di `deploy/nginx.conf`/`deploy/Caddyfile`.
  - OTP master bernilai bawaan di kode (`:129`, nilainya tidak dikutip).
  - `_find_portal_user` mencari tanpa `org_id` (`:50-53`).
- **Akibat:** kode 6 digit berlaku 10 menit tanpa batas percobaan dapat ditebak secara otomatis (**dugaan** kelayakan serangan; bergantung pada latensi dan proteksi lapisan luar yang tidak terlihat di repo). Setelah fitur gerbang/tamu/SOS ada, pengambilalihan akun berarti akses fisik.
- **Penyebab:** portal awalnya baca-saja untuk pembeli.
- **Rekomendasi:** §4.6; `otp_challenges`; NIST SP 800-63B §5.2.2.

**R5-05 · Kritis · Kepemilikan diturunkan dari deal** (C-A02, C-B01)
- **Bukti:** `active_deals`/`my_units`/`my_handovers` (`B/portal_scope.py:42-67`); akun portal dibuat dari `customers` atau `leads` berdeal (`B/routers/portal_router.py:50-71`).
- **Akibat:** pembeli rumah bekas, ahli waris, dan pemenang lelang tidak bisa menjadi "pemilik" di aplikasi tanpa dijadikan pelanggan developer (mencemari CRM/AR). Akses pemilik lama tidak punya titik akhir yang jelas.
- **Penyebab:** portal dirancang untuk pembeli primer.
- **Rekomendasi:** `persons` + `unit_ownerships` + household per kepemilikan.

**R5-06 · Tinggi · BAST sebagai jangkar tidak atomik** (C-A02, AM-3, AM-4)
- **Bukti:**
  - `issue()` memeriksa `active_handover` lalu `insert_one` (`B/handover_engine.py:310-313, 354`), padahal indeks hanya `uq_handover_number` (`B/indexes.py:134`).
  - `cancel()` memeriksa `state` lalu `update_one` tanpa prasyarat status di filter (`B/handover_engine.py:391, 402-405`).
  - Tidak ada `emit` di keduanya.
  - `today_str()` memakai tanggal UTC (`B/handover_engine.py:67-68`).
- **Akibat:** dua permintaan paralel bisa menerbitkan dua BAST, lalu dua kepemilikan/rumah tangga. Pembatalan ganda bisa menulis status dua kali. BAST tanpa tanggal yang diterbitkan 00.00–07.00 WIB tercatat sehari sebelumnya, sehingga garansi dan awal IPL bergeser.
- **Penyebab:** idempotensi di kode aplikasi (AM-4).
- **Rekomendasi:** indeks unik parsial `(org_id, unit_id)` untuk `state='issued'`, CAS pada `cancel`, emit lewat outbox, tanggal lokal estate.

**R5-07 · Tinggi · Batas BI untuk dompet/poin/pasar belum diterjemahkan ke model** (C-B02, K-P8)
- **Bukti:** metode `ewallet` (`P/services/api/payments.js:18`); poin (`P/services/fixtures/buyer.js:40`, `P/services/fixtures/partner.js:8`); pasar dengan pesanan dan penjual (C-A16); PPOB (`P/surfaces/resident/bills/TopUp.js`).
- **Akibat:** tanpa garis tegas, "saldo"/"kredit"/"poin" mudah berkembang menjadi uang elektronik *open loop* atau penerusan dana tanpa izin.
- **Penyebab:** model bisnis "Marketplace (komisi vendor)" di deck (`SPEC:18`) tanpa tinjauan regulasi (RC-6).
- **Rekomendasi:** §1.1; D-06, D-12.

**R5-08 · Tinggi · Biaya QRIS/VA tidak dikunci pembebanannya** (C-B04)
- **Bukti:** C §4.3 `fee_amount`, `fee_bearer` bebas. BI: "Tidak ada biaya tambahan bagi konsumen saat menggunakan QRIS".
- **Akibat:** baris "biaya admin QRIS" di tagihan warga melanggar ketentuan QRIS (perlu dikonfirmasi teks PADG), dan beban MDR tidak terbukukan.
- **Rekomendasi:** `fee_bearer=merchant` wajib untuk QRIS (validator); jurnal MDR.

**R5-09 · Tinggi · Pajak tagihan kawasan** (C-A09, C-B02)
- **Bukti:** tagihan prototipe hanya `amount` (`P/services/fixtures/resident.js:55-65`). Rancangan C `lines[] {code, label, amount}` tanpa kategori pajak.
- **Akibat:** bila operator PKP, PPN tidak terhitung atau salah dasar. Biaya utilitas yang diteruskan ikut dikenai PPN, dan koreksi terhadap tagihan yang sudah dilaporkan merusak arsip pajak (pola E-04).
- **Rekomendasi:** §1.4, `tax_category` per baris, nota kredit.

**R5-10 · Tinggi · Geofence klien sebagai kontrol buka gerbang** (C-A14)
- **Bukti:** `openGate` hanya memeriksa `state.location === "outside"` (`P/services/api/security.js:108-121`). Lokasi di-set lewat `setLocation` (`P/services/api/session.js:62`), dan ujinya menguji perilaku ini (`P/__tests__/security.test.js:94-104`). Spek W6 "cek lokasi … buka gerbang".
- **Akibat:** di produksi, lokasi GPS dari aplikasi bisa dipalsukan, sehingga gerbang terbuka jarak jauh oleh akun yang diambil alih.
- **Rekomendasi:** P1 saja, dengan verifikasi sisi gerbang (QR dinamis di gerbang yang dipindai aplikasi, atau BLE/NFC), *step-up*, batas laju, dan log `gate_events`.

**R5-11 · Tinggi · CCTV** (C-B11)
- **Bukti:** grid kamera kawasan untuk semua warga (`P/surfaces/resident/security/AreaCameras.js`); izin `cctv` dapat diberikan ke penyewa/ART (`P/services/api/account.js:6-11`); kamera ruang tamu (C-B11).
- **Akibat:** bertentangan dengan arah UU PDP Pasal 17 (tidak untuk mengidentifikasi orang); pemilik dapat memantau interior rumah yang disewakan.
- **Rekomendasi:** D-09, §4.4.

**R5-12 · Tinggi · Data anak dan persetujuan** (C-B11)
- **Bukti:** `prepare` mewajibkan nomor ≥ 10 digit untuk setiap anggota (`P/services/api/resident.js:65`); anak di fixture (C-B11); tidak ada field wali atau persetujuan.
- **Akibat:** anak dipaksa punya akun/nomor (atau nomor palsu), tanpa persetujuan wali. Kewajiban PP 33/2026 (berlaku 16 Januari 2027) tidak terpenuhi.
- **Rekomendasi:** `persons.is_minor`, `guardian_person_ids`, `consent_records`; anak tanpa akun secara bawaan.

**R5-13 · Tinggi · Sesi tanpa registri perangkat** (C-B01)
- **Bukti:** token portal 12 jam berisi `sub`, `cid`, dan `org_id` (`B/portal_security.py:14-22`). Pencabutan hanya lewat `is_active` per akun (`:83-87`). Tidak ada koleksi sesi atau perangkat.
- **Akibat:** HP hilang tidak bisa diputus tanpa menonaktifkan seluruh akun. Bila otorisasi warga kelak membaca klaim token, anggota yang dicabut tetap berwenang sampai token kedaluwarsa.
- **Rekomendasi:** `app_devices`, token akses pendek, otorisasi dari DB (§4.1).

**R5-14 · Tinggi · Gerbang luring dan kode tamu** (C-A12, C-A14)
- **Bukti:** `checkInGuest` mencari kode polos dan menulis `used` di klien (`P/services/api/guard.js:24-49`). Tidak ada konsep perangkat, urutan, atau sinkron.
- **Akibat:** di produksi, gerbang tanpa sinyal tidak bisa memverifikasi tamu, atau sinkron menimpa/menolak fakta.
- **Rekomendasi:** QR bertanda tangan, `gate_devices`, `gate_events` idempoten per `(device_id, device_seq)`, anomali (N-12…N-14).

**R5-15 · Sedang · Zona waktu: koreksi asumsi C dan tanggal UTC** (C-A08, AM-6)
- **Bukti:** pencarian `"timezone"` di backend nihil. `period_of` dikunci ke konstanta `WIB` (`B/core_utils.py:54-74`). `today_iso_date()` memakai tanggal UTC (`B/core_utils.py:50-51`, dipakai 54 kali). `today_str()` BAST juga UTC. Rekomendasi C menulis "`projects.timezone` (bawaan `Asia/Jakarta`, `B/core_utils.py:54`)" seolah field itu ada.
- **Akibat:** kawasan WITA/WIT salah periode dan salah tanggal jatuh tempo; keterlambatan salah hari.
- **Rekomendasi:** `estates.timezone` + fungsi waktu tunggal; keterlambatan dari `paid_at`.

**R5-16 · Sedang · Dedup anggota** (C-B01, C-B12)
- **Bukti:** `inviteFamily` menganggap anggota sama bila **nama sama atau nomor sama** (`P/services/api/account.js:38`). `prepare` melewati nama yang sudah ada (`P/services/api/resident.js:58-73`).
- **Akibat:** ayah dan anak bernama sama tidak bisa didaftarkan (undangan diam-diam mengembalikan anggota lama). Anggota tanpa nomor ditolak.
- **Rekomendasi:** `persons` dengan dedup hanya per nomor E.164, penggabungan beraudit (N-20).

**R5-17 · Tinggi · Posting uang multi-dokumen tanpa transaksi/outbox** (AM-4, C-A01)
- **Bukti:** laporan gabungan: "MongoDB tidak diberi validator skema maupun transaksi" (§4). Satu pembayaran menyentuh `payments`, `payment_allocations`, `resident_bills`, `household_credit_entries`, `estate_receipts`, `estate_ledger_entries`, notifikasi, dan WA.
- **Akibat:** proses yang mati di tengah meninggalkan tagihan lunas tanpa jurnal/kuitansi, atau sebaliknya.
- **Rekomendasi:** transaksi *replica set* untuk posting uang + outbox untuk efek samping + pemeriksa invarian (I-06…I-10).

**R5-18 · Sedang · Identitas lintas org** (E-13, C-B10)
- **Bukti:** unik `(org_id, phone)` di `portal_users` (`B/indexes.py:60`); lookup tanpa org (`B/routers/portal_router.py:50-53`); tenant per developer (`B/routers/orgs_router.py`).
- **Akibat:** warga dengan rumah di dua developer punya dua akun yang ditemukan secara acak; pengelola pihak ketiga tidak punya tempat.
- **Rekomendasi:** D-02.

**R5-19 · Sedang · Kewajiban PDP organisasional tanpa padanan data** (C-B11)
- **Bukti:** C §4.1 butir 10 hanya mengatur `purge_after`. Tidak ada registri pemrosesan, perjanjian prosesor, insiden, atau permintaan subjek data.
- **Akibat:** tidak bisa membuktikan kepatuhan Pasal 22, 34, 46, 51, 53 UU PDP; tenggat 3×24 jam tidak terukur.
- **Rekomendasi:** §6.1-E; D-15.

**R5-20 · Sedang · Pasar/jasa/PPOB** (C-A16, C-B15)
- **Bukti:** C-A16 (stok, pesanan tanpa pembeli/penjual), C-B15. Belum ada model refund/sengketa/settlement mitra.
- **Akibat:** kewajiban PMSE, PPh 22 (PMK 37/2025 bila ditunjuk), dan PJP (*disbursement*) tidak tertangani.
- **Rekomendasi:** P2; §2.6d; D-12.

**R5-21 · Tinggi · Proses** (C-A13)
- **Bukti:** RC-1…RC-7 (§5.1).
- **Akibat:** tanpa perubahan proses, kelas cacat sistem eksisting (AM-1…AM-5) akan terulang di modul warga.
- **Rekomendasi:** §5.2–§5.4.

---

## 9. Sumber

**Regulasi dan dokumen resmi**

- PBI 23/6/PBI/2021 tentang Penyedia Jasa Pembayaran (PDF BI; teks diekstrak untuk Pasal 2, 4, 11, 12, 156–162): https://www.bi.go.id/elicensing/helps/PBI_230621%20Penyedia%20Jasa%20Pembayaran.pdf · halaman: https://www.bi.go.id/id/publikasi/peraturan/Pages/PBI_230621.aspx
- PBI 22/23/PBI/2020 tentang Sistem Pembayaran: https://www.bi.go.id/id/publikasi/peraturan/Pages/PBI_222320.aspx · siaran pers: https://www.bi.go.id/id/publikasi/ruang-media/news-release/Pages/sp_230621.aspx
- QRIS (MDR, dasar PADG): https://www.bi.go.id/id/fungsi-utama/sistem-pembayaran/ritel/kanal-layanan/qris/default.aspx · https://www.bi.go.id/id/publikasi/ruang-media/cerita-bi/Pages/mdr-QRIS.aspx
- PADG 23/15/PADG/2021 (SNAP): https://www.bi.go.id/id/publikasi/peraturan/Pages/PADG_231521.aspx · https://www.bi.go.id/elicensing/helps/PADG_231521_SNAP.pdf · halaman SNAP: https://www.bi.go.id/id/layanan/Standar/SNAP/default.aspx · pengalihan ke ASPI: https://www.bi.go.id/id/publikasi/ruang-media/news-release/Pages/sp_2524023.aspx
- UU 27/2022 tentang Pelindungan Data Pribadi: https://id.wikisource.org/wiki/Undang-Undang_Republik_Indonesia_Nomor_27_Tahun_2022 · https://jdih.komdigi.go.id/produk_hukum/view/id/832/t/undangundang+nomor+27+tahun+2022
- UU 1/2011 tentang PKP: https://peraturan.go.id/files/uu1-2011bt.pdf · kajian BPK Jatim (Pasal 47 jo. Cipta Kerja): https://jatim.bpk.go.id/wp-content/uploads/2024/03/TH-2023-Fasum-Fasos.pdf
- PP 12/2021 (perubahan PP 14/2016): https://jdih.kemenkeu.go.id/download/14219899-21e9-4129-a1af-7bfe330e14e6/12TAHUN2021PP.pdf
- Permendagri 15/2026 (penyerahan PSU; teks lengkap tidak dapat diunduh di sesi ini, isi dari cuplikan mesin pencari): https://peraturan.go.id/files/permendagri-no-15-tahun-2026.pdf
- Permen PUPR 14/2021 (PPPSRS): https://peraturan.bpk.go.id/Download/211280/Permen%20PUPR%2014_2021.pdf · PP 13/2021: https://jdih.kemenkeu.go.id/download/42cd9850-039f-47a3-b5af-5fc2755d7d70/13TAHUN2021PP.pdf
- Permen PKP 4/2025 (pengelolaan rusun milik dan PPPSRS): https://jdih.kemenkoinfra.go.id/cfind/source/files/permenpkp/2025pmpkp010.pdf · ringkasan: https://www.dfdl.com/insights/legal-and-tax-updates/new-rules-for-apartment-management-permen-rukim-no-4-2025/
- Permendagri 18/2018 (LKD, RT/RW): https://peraturan.go.id/files/bn569-2018.pdf · penjelasan iuran RT: https://www.hukumonline.com/klinik/a/dasar-hukum-iuran-rukun-tetangga-lt57e10cf54f19d
- PMK 131/2024 (PPN 12 % × 11/12): https://www.pajak.go.id/id/artikel/pmk-1312024-tarif-ppn-sebelas-dua-belas · https://jdih.kemenkeu.go.id/download/b6655071-d62e-4733-a9e2-72a8b4d233cd/131%20Tahun%202024.pdf
- PMK 6/PMK.03/2021 (pulsa/token): https://peraturan.bpk.go.id/Details/158982/pmk-no-6pmk032021 · https://jdih.kemenkeu.go.id/dok/6-pmk-03-2021/overview
- PMK 37/2025 (PPh 22 lokapasar): https://www.pajak.go.id/id/artikel/simak-baru-terbit-pmk-372025-pengelola-platform-lokapasar-kini-pungut-pph-pasal-22 · https://pajak.go.id/id/pemungutan-pph-oleh-marketplace

**Sekunder (berita/ulasan; dipakai hanya untuk konteks, ditandai di teks)**

- ND-4/PJ/PJ.02/2025, PPN pengelolaan rusun (DDTC): https://news.ddtc.co.id/berita/nasional/1811079/djp-terbitkan-nota-dinas-soal-perlakuan-ppn-atas-pengelolaan-rusun · PPh: https://news.ddtc.co.id/berita/nasional/1811103/djp-terbitkan-nota-dinas-soal-perlakuan-pph-atas-pengelolaan-rusun
- DJP soal PPN IPL apartemen: https://economy.okezone.com/read/2024/09/27/470/3068232/ipl-apartemen-kena-ppn-11-djp-itu-aturan-lama · https://news.ddtc.co.id/berita/nasional/1805783/djp-tegaskan-ppn-atas-ipl-apartemen-bukanlah-kebijakan-baru
- PP 33/2026 (pelaksanaan UU PDP; data anak, tanggal berlaku): https://katadata.co.id/finansial/makro/6a9979b7c5745/pp-pelindungan-data-pribadi-berlaku-januari-2027-ini-aturan-baru-data-anak · https://veritask.ai/id/artikel/pengaturan-teknis-pelindungan-data-pribadi-dan-kewajiban-pengendali-serta-prosesor-akhirnya-terbit-lewat-pp-33-2026
- Hukumonline, Pasal 17 UU PDP (data visual): https://www.hukumonline.com/klinik/a/pemrosesan-data-visual-tidak-sah-ini-sanksinya-lt63368386819ef · DPIA: https://www.hukumonline.com/berita/a/memahami-data-protection-impact-assessments-dalam-perlindungan-data-pribadi-lt667615ca09b2e/
- Hukumonline, dasar uang elektronik: https://www.hukumonline.com/klinik/a/dasar-hukum-uang-elektronik-lt693236a46bba3/
- MDR QRIS tidak dibebankan ke konsumen (berita): https://www.liputan6.com/bisnis/read/5584059/bank-indonesia-tegaskan-pedagang-tanggung-biaya-layanan-qris

**Standar teknis**

- Xendit, percobaan ulang dan duplikat webhook: https://docs.xendit.co/webhook/delivery-attempts-and-retries · https://help.xendit.co/hc/en-us/articles/360037748532-If-Xendit-send-webhook-what-kind-of-handling-has-to-be-prepared-by-my-server · https://hookdeck.com/webhooks/xendit/guide-duplicates-ordering-retries-timeouts
- OWASP API Security Top 10 2023, API1 Broken Object Level Authorization: https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
- NIST SP 800-63B (pembatasan percobaan autentikasi §5.2.2; status OTP via PSTN "restricted"): https://pages.nist.gov/800-63-3/sp800-63b.html

**Bukti internal (repo, baca-saja):** `docs/audit/skema-2026-12/C-prototipe-penghuni.md`; `docs/audit/2026-12-12-audit-skema-data.md` §3.5, §4, §6, §7; `docs/superpowers/specs/2026-11-25-aplikasi-penghuni-prototype-design.md`; `frontend/src/prototype/services/api/{payments,security,guard,account,resident,session,sos}.js`; `frontend/src/prototype/__tests__/{payments,security}.test.js`; `backend/{portal_scope,portal_security,handover_engine,finance_engine,core_utils,notifications,indexes,db}.py`; `backend/routers/{portal_router,orgs_router}.py`; `deploy/{nginx.conf,Caddyfile}`.
