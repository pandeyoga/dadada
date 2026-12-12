# Audit skema data Estora, putaran 2: akar masalah, standar, relasi, keamanan, jalur tidak bahagia

| | |
|---|---|
| Tanggal | 2026-12-12 |
| Kode yang diperiksa | HEAD `0ad7275` (putaran 1: `0616ae1`). Di antara keduanya hanya `backend/ai/`, `backend/tests_ai/`, dan pengaturan AI di frontend yang berubah, sehingga verifikasi putaran 1 tetap berlaku. |
| Pembaca | Pemilik (bukan *database engineer*) dan engineer yang akan memperbaiki |
| Laporan rinci | R1 akar masalah dan standar, R2 relasi dan siklus hidup, R3 keamanan, R4 jalur tidak bahagia, R5 prototipe ideal (tautan di §10.5) |
| Laporan sebelumnya | [`2026-12-12-audit-skema-data.md`](2026-12-12-audit-skema-data.md) (putaran 1: E-01..E-50, AM-1..AM-9, P0/P1/P2, K-xx) |

**Konvensi.**
- Path kode relatif terhadap `backend/`, kecuali yang diawali `deploy/` atau `frontend/`.
- Skala severity sama dengan putaran 1: Kritis, Tinggi, Sedang, Rendah.
- ID gabungan baru:
  - `L-xx`: sistem eksisting, temuan baru putaran 2.
  - `S-xx`: keamanan.
  - `H-xx`: prototipe aplikasi penghuni.
  - `AP/AD/AT-x`: akar masalah di lapis proses, desain, dan teknis.
  - `P0-A..`, `P1-A..`, `P2-A..`: langkah peta jalan.
  - `KP-xx`: keputusan pemilik.
  - ID asal (E-xx, R1-xx..R5-xx, AM-xx, AR-x, AK-x, RC-x, INV-xx, I-xx, D-xx, K-xx) tetap dipakai dan dipetakan di §10.

**Kolom Verifikasi.**

| Kode | Arti |
|---|---|
| **TK** | Terverifikasi di kode HEAD oleh konsolidasi ini (baca-saja) |
| **DE** | Dibuktikan eksperimen: R3, R4, atau B putaran 1. Semua eksperimen di DB uji, bukan produksi |
| **ST** | Bukti statis di laporan sumber, tidak diverifikasi ulang di sini |
| **DG** | Dugaan |

Dugaan tidak dinaikkan menjadi fakta.

Laporan ini tidak memuat rahasia. Nilai bawaan OTP, kata sandi, token, dan kunci hanya disebut lokasinya.

---

## 1. Ringkasan eksekutif

### 1.1 Apa yang ditambahkan putaran 2

Putaran 1 mencatat **gejala**: 50 temuan sistem eksisting dan 33 temuan prototipe. Putaran 2 mencari **sebab**, membandingkan kondisi dengan **standar**, dan menguji jalur yang tidak berjalan mulus.

1. **Sebab.** Ke-50 temuan tumbuh dari empat akar proses, tujuh akar desain, dan enam akar teknis (§2). Dua akar paling dalam adalah:
   - **Lapisan data tanpa kontrak yang dieksekusi:** 0 validator DB, dan 96% situs tulis membangun dokumen sebagai dict tangan.
   - **DB standalone yang tidak mampu transaksi.**

   Akar proses yang memungkinkan semuanya: pengembangan per fase tanpa CI, ADR, uji paralel, atau uji dua tenant.
2. **Relasi.** Tidak ada akar agregat "Penjualan". Satu penjualan tersebar di 12 koleksi, masing-masing dengan penulis sendiri yang tidak memeriksa status induk. Akibatnya entitas yang sudah dibatalkan bisa "hidup lagi" lewat pintu samping: pendapatan diakui, AJB dicatat, dan pembayaran diterima untuk deal yang sudah batal (L-02, L-03, L-08).
3. **Keamanan.** Ada 18 temuan, 4 di antaranya Kritis, dan 15 terbukti dinamis. Contohnya:
   - Siapa pun bisa masuk portal pembeli (S-01).
   - Owner tenant bisa menjadi `super_admin` (S-02).
   - Matriks izin berlaku global lintas tenant (S-03).
   - Restore bisa menimpa tenant lain (S-04).
4. **Jalur tidak bahagia.** Dari 43 eksperimen terlihat bahwa aplikasi aman bila semua berjalan berurutan dan normal. Aplikasi rusak bila:
   - aksi datang bersamaan (klik ganda, retry, dua tab),
   - proses gagal di tengah,
   - data dikoreksi mundur.

   Uang bisa keluar dua kali (L-01). Rekonsiliasi bawaan hanya menangkap 4 dari sekitar 10 jenis kerusakan (L-18).
5. **Standar.** Rata-rata kematangan tata kelola data **1,2 dari 4** (18 area). Target 12 bulan sekitar **3,1** (§3).
6. **Prototipe.** Regulasi BI, UU PDP/PP 33/2026, PSU/PPPSRS, dan PPN mengubah model data aplikasi penghuni (§7): buku uang kawasan terpisah, kepemilikan yang tidak diturunkan dari deal, dan uang yang tidak pernah "ditolak".

### 1.2 Jumlah temuan gabungan

| Register | Kritis | Tinggi | Sedang | Rendah | Total |
|---|---|---|---|---|---|
| Sistem eksisting, baru (L) | 4 | 16 | 11 | 0 | **31** |
| Keamanan (S) | 4 | 6 | 5 | 3 | **18** |
| Prototipe penghuni (H) | 4 | 8 | 5 | 0 | **17** |

Catatan:
- Temuan putaran 1 (E-01..E-50) tetap berlaku. Status 31 di antaranya diperbarui di §6.3: 14 terbukti eksperimen (seluruhnya, sebagian, atau variannya), 2 dipersempit, sisanya diperluas/terkait. 19 lainnya tidak disentuh.
- Sebanyak 127 temuan sumber (R1 15, R2 32, R3 18, R4 41, R5 21) dideduplikasi menjadi register di atas plus pembaruan E-xx (indeks balik di §10.2).
- Semua temuan Kritis sudah diverifikasi ulang di kode HEAD (TK), termasuk E-01..E-07. Sebagian di antaranya juga terbukti eksperimen. Pengecualiannya: H-02 adalah kritik atas rancangan dokumen C, sehingga diperiksa terhadap dokumen itu, dan dampak L-04 masih dugaan.

### 1.3 Paling mendesak (P0, rincian §8.2)

1. **Keamanan produksi (≤1 minggu):** OTP portal (S-01); kredensial bawaan dan demo (S-08); eskalasi ke `super_admin` dan akses by-id lintas tenant (S-02, S-05, ditambah penahan sementara S-03); backup/restore/impor penuh (S-04); OTP terbaca di log WA (S-06).
2. **Uang ganda:** compare-and-set pada setiap transisi uang, `Idempotency-Key`, klaim atomik dispatcher, dan indeks unik `source_event` setelah jurnal ganda dibalik (L-01, E-02).
3. **Penjaga status induk:** pengakuan pendapatan, `legal_advance`, alokasi ke AR batal, jadwal AR, dan komisi (L-02, L-03, L-08, L-11). Ditambah penahan sementara pembatalan ber-KPR (L-04).
4. **Rekonsiliasi diperluas**, supaya kerusakan yang sudah ada di produksi terukur sebelum diperbaiki (L-18).
5. **Lanjutan P0 putaran 1:** E-03..E-07, E-09, E-16, E-19.
6. **Paralel:** T0 platform. Ini meliputi replica set satu anggota, auth Mongo, log, dan `mongodump --oplog`, yang menjadi prasyarat transaksi di P1.

### 1.4 Vonis terhadap standar

**Belum memenuhi standar** untuk sistem yang menyimpan catatan keuangan, pajak, dan legal, apalagi bila multi-tenant. Alasannya:
- Buku besar tidak imutabel. Jurnal bisa dihapus, ditimpa impor/restore, atau ditulis ulang migrasi. Ini bertentangan dengan praktik *reversal-only* dan kewajiban simpan 10 tahun UU KUP Ps. 28(11).
- Tidak ada atomisitas multi-dokumen.
- Keunikan dan idempotensi tidak dijamin DB.
- Autentikasi portal bisa dilewati.

Yang sudah baik: double-entry seimbang, periode tertutup ada, normalisasi HP dan dedup berurutan bekerja, reservasi paralel atomik, tenant diambil dari identitas di DB, dan banyak penahan bekerja bila aksi diulang secara berurutan (§5.3; kontrol positif di R4 §2).

Masalahnya **struktural, bukan kecerobohan**. Karena itu perbaikannya harus berupa constraint, transaksi, dan modul penulis tunggal, bukan tambalan per gejala.

### 1.5 Yang terbantah, menyempit, atau masih dugaan

- **E-01 aspek konkurensi terbantah** (R4-D1). Counter `$inc` atomik (`sequences.py:24-26`) menghasilkan 100/100 nomor unik. Nomor kembar tetap mungkin lewat konfigurasi pola/reset, purge, dan ketiadaan indeks unik (B-E1).
- **"Unit dijual dua kali lewat reservasi paralel" terbantah** (R4-D2). `reserve` memakai CAS `status: available` (`sales_reserve.py:62`). Penjualan ganda tetap mungkin lewat **jalur lain** (§6.4 konflik 1).
- **E-23 menyempit untuk jalur Excel master** (R4-D3): 255 label "update", 0 perubahan field. Jalur "Semua Data" tetap terbukti mengubah data (B-E2, B-E3).
- **Redelivery Meta bersamaan tidak membuat lead ganda** (R4-12). Indeks unik menahannya, tetapi muncul entri "Gagal Masuk" palsu.
- **Masih dugaan, belum dieksperimenkan:**
  - L-04, nominal refund yang memasukkan uang bank KPR.
  - L-29, merge identitas.
  - Dua BAST terbit tanpa `client_ref` sama (R2-26/R5-06).
  - `force_delete` yang membebaskan unit milik deal lain (R2-10).
  - R3-08 menjadi Kritis hanya bila produksi memakai sandi bawaan.
- **Severity keamanan bersyarat.** R3 menilai untuk model multi-org dalam satu DB, yang memang didukung kode. Bila produksi satu org per DB (`deploy/add_instance.sh`), bagian lintas tenant S-02..S-05 turun satu tingkat, sedangkan S-01 tetap Kritis. **Produksi tidak diperiksa sama sekali** di kedua putaran.

---

## 2. Peta sebab-akibat

### 2.1 Diagram

```mermaid
flowchart LR
  subgraph P [Proses dan organisasi]
    AP1["AP-1 Dibangun per fase oleh agen AI;<br/>uji perilaku di seed; tanpa CI/ADR"]
    AP2["AP-2 Keputusan bisnis, regulasi, tenancy<br/>tidak diambil sebelum membangun"]
    AP3["AP-3 Default dev/demo<br/>terbawa ke produksi"]
    AP4["AP-4 Uji hanya jalur bahagia:<br/>1 tenant, berurutan, waktu kini"]
  end
  subgraph D [Desain]
    AD1["AD-1 Tanpa kontrak data<br/>yang dieksekusi"]
    AD2["AD-2 Tanpa agregat/penulis tunggal;<br/>jalur lama dan admin generik hidup"]
    AD3["AD-3 GL = proyeksi dokumen kerja<br/>yang bisa diubah"]
    AD4["AD-4 Model waktu satu sumbu"]
    AD5["AD-5 Multi-tenant ditempel;<br/>otorisasi per handler"]
    AD6["AD-6 Regulasi tidak<br/>dimodelkan sebagai data"]
    AD7["AD-7 Prototipe: state klien<br/>sebagai kebenaran"]
  end
  subgraph T [Teknis]
    AT1["AT-1 Cek-lalu-tulis<br/>tanpa constraint/CAS"]
    AT2["AT-2 Tanpa idempotensi<br/>permintaan/konsumen"]
    AT3["AT-3 Multi-dokumen tanpa<br/>transaksi/outbox"]
    AT4["AT-4 Mongo standalone, tanpa auth;<br/>scheduler tanpa leader"]
    AT5["AT-5 Fallback literal;<br/>konfigurasi gagal-terbuka"]
    AT6["AT-6 Router akses db langsung;<br/>default ORG_ID"]
  end
  subgraph F [Kelas temuan]
    F1["Uang/jurnal ganda, lost update<br/>E-02 E-12 E-17 E-34 L-01 L-11 L-15"]
    F2["Entitas batal hidup lagi<br/>E-06 E-08 E-10 L-02..L-09 L-12 L-16"]
    F3["Pajak, denda, periode, cut-off<br/>E-03 E-04 E-05 L-13 L-14"]
    F4["Lintas tenant, eskalasi, BOLA<br/>E-24 S-02..S-05 S-09"]
    F5["Bypass login, rahasia bocor<br/>S-01 S-06 S-08 S-11 S-13"]
    F6["Bukti dan buku bisa hilang<br/>E-16 S-04 S-10 L-19 L-20 L-22"]
    F7["Selisih dengan regulasi<br/>L-04 L-10 L-14 H-01 H-05..H-11"]
    F8["Kerusakan tak terdeteksi<br/>L-18 L-21 L-26"]
  end
  AP1 --> AD1
  AP1 --> AD2
  AP1 --> AD3
  AP1 --> AD4
  AP2 --> AD5
  AP2 --> AD6
  AP2 --> AD7
  AP3 --> AT4
  AP3 --> AT5
  AP4 --> AT1
  AP4 --> AT2
  AP4 --> F8
  AD1 --> AT1
  AD2 --> AT1
  AD3 --> AT3
  AD5 --> AT6
  AT4 --> AT3
  AT1 --> F1
  AT2 --> F1
  AT3 --> F1
  AT3 --> F2
  AD2 --> F2
  AT1 --> F2
  AD3 --> F3
  AD4 --> F3
  AD6 --> F3
  AD5 --> F4
  AT6 --> F4
  AT5 --> F5
  AD2 --> F6
  AT4 --> F6
  AD6 --> F7
  AD7 --> F7
  AD3 --> F8
```

### 2.2 Hierarki akar gabungan

| Akar | Lapis | ID asal | Bukti kunci | Menjelaskan |
|---|---|---|---|---|
| AP-1 | Proses | AM-13, AR-5, RC-1, RC-2, RC-5, R1-10, R1-15 | 0 pipeline CI (`.github/` tidak ada); 75 skrip gate dijalankan manual; 0 ADR; 1.157 komentar "Fase NN"; riwayat VCS sebelum 2026-10-01 hilang; uji prototipe mengunci perilaku demo (`frontend/src/prototype/__tests__/payments.test.js:61-68`) | Semua kelas. Paling langsung: L-31, H-12 |
| AP-2 | Proses | RC-6, AM-R2 (sisi proses), K-09/K-R1-1 terbuka | Spek prototipe menyerahkan keputusan bisnis ke *builder* (R5 RC-6); tenancy tanpa ADR (R1-14) | L-10, L-14, L-30, H-01, H-05..H-11 |
| AP-3 | Proses/operasi | AR-3, AM-14 (sisi desain) | `SEED_DEMO_USERS` bawaan `true` di compose produksi (`deploy/compose.instance.yml:37`, `deploy/docker-compose.yml:32`); OTP master bawaan; WA simulasi tanpa penjaga `ENV` | S-01, S-08, S-12, S-17, L-17 |
| AP-4 | Proses (uji) | AK-4 (sisi proses), AM-10 (why-4), RC-4 | 0 uji paralel untuk alur uang; 0 uji/gate dengan org kedua; 0/46 laporan *testing agent* menyebut tenant kedua | L-01, L-16, E-24, S-05 |
| AD-1 | Desain | AM-1, AM-2, AM-7, AR-4, RC-7 | 0 validator; 821/854 situs tulis membangun dict tangan; 303 grup enum, 0 ditegakkan saat simpan; 26 daftar koleksi manual; PII tidak diklasifikasi | E-07, E-09..E-11, E-16, E-21, E-27, E-30, E-35, L-23, L-27, S-15 |
| AD-2 | Desain | AM-3, AM-R1, AM-11, AM-8 | Penjualan tersebar di 12 koleksi; `units.status` ditulis di 14 situs dalam 12 berkas; 5 implementasi "lepas unit"; impor "Semua Data" bisa menulis semua koleksi kecuali 5 | E-06, E-08, E-12, E-23, L-02..L-09, L-12, L-20, L-24, S-04 |
| AD-3 | Desain | AM-12, AM-9, AK-2 | GL ditambahkan di Fase 13 dengan prinsip "no changes to finance_engine"; `tax_records.delete_many` (`finance_engine.py:390`); `_recalc_invoice` menulis ulang `items`; `paid = bill.paid + amount` lalu `$set` (`finance_ap.py:81-91`) | E-02..E-04, E-16..E-18, L-18, L-22 |
| AD-4 | Desain | AM-6, AM-10, AK-5 | `ReceiptCreate` tanpa tanggal transaksi (`models.py:373-383`); `[:7]` dipakai 33×; nomor dokumen dari jam UTC; 4 definisi WIB | E-05, E-33, L-13, H-13 |
| AD-5 | Desain | AM-5, AR-1, AR-2, R1-14 | 348 fungsi ber-default `ORG_ID`; 88 handler by-id tanpa `org_id`; `roles`/`permission_settings` global | E-13, E-24, S-02..S-05, S-09, L-30 |
| AD-6 | Desain | AM-R2, akar R1-04 | Tidak ada fase dan pihak lalai di pembatalan; prasyarat PPJB per unit, bukan per kawasan; pajak per deal; operator kawasan tidak dimodelkan | L-04, L-10, L-14, H-01..H-11 |
| AD-7 | Desain (prototipe) | RC-3 | `confirmPayment`/`checkInGuest` dirancang di klien; uang terlambat ditolak | H-03, H-07, H-12 |
| AT-1 | Teknis | AM-4, AK-1, R1-07, R1-11 | CAS hanya 24/187 transisi (13%); 17 koleksi uang/legal tanpa indeks unik; `(org_id, source_event)` tidak unik (`seed_indexes.py:128`) | E-01, E-02, E-12, E-34, L-01, L-05, L-11, L-25, L-26 |
| AT-2 | Teknis | AK-4 | Header `Idempotency-Key` tidak diproses di kode non-uji (TK, grep) | L-01 |
| AT-3 | Teknis | AK-3 | 0 transaksi; alur 3–8 koleksi ditulis berurutan | L-09, L-16, E-17 |
| AT-4 | Teknis/platform | AM-14, R1-08, R4-41 | `mongod` tanpa `--replSet`, log ke `/dev/null` (`deploy/docker-compose.yml:5`, `deploy/compose.instance.yml:8`); backup 14 hari tanpa `--oplog`; scheduler di tiap proses | L-17, L-19, AT-3 |
| AT-5 | Teknis | AR-3 (teknis) | Fallback literal di `seed.py:32` dan `routers/portal_router.py:129` | S-01, S-08, S-12, S-13 |
| AT-6 | Teknis | AM-5/AR-1 (teknis) | `db.<koleksi>` dipanggil dari 119 router | S-02, S-05, S-07, S-09, S-18 |

### 2.3 Pemetaan ID akar asal → akar gabungan

- **Putaran 1:** AM-1, AM-2, AM-7 → AD-1 · AM-3, AM-8 → AD-2 · AM-4 → AT-1, AT-2 · AM-5 → AD-5, AT-6 · AM-6 → AD-4 · AM-9 → AD-3.
- **R1:** AM-10 → AD-4 · AM-11 → AD-2 · AM-12 → AD-3 · AM-13 → AP-1 · AM-14 → AT-4, AP-3.
- **R2:** AM-R1 → AD-2 · AM-R2 → AD-6, AP-2.
- **R3:** AR-1 → AD-5, AT-6 · AR-2 → AD-5 · AR-3 → AP-3, AT-5 · AR-4 → AD-1 · AR-5 → AP-1.
- **R4:** AK-1 → AT-1 · AK-2 → AD-3 · AK-3 → AT-3 · AK-4 → AT-2, AP-4 · AK-5 → AD-4.
- **R5:** RC-1, RC-2, RC-5 → AP-1 · RC-3 → AD-7 · RC-4 → AP-4 · RC-6 → AP-2, AD-6 · RC-7 → AD-1.

---

## 3. Penilaian terhadap standar

### 3.1 Matriks kesenjangan (ringkas)

Rincian bukti dan target ada di R1 §8 (baris 1–19). Baris 12–16 dan 19 adalah tambahan dari R3, R2, dan R5.

| # | Standar / praktik ideal | Kondisi kini (bukti) | Kesenjangan → temuan | Target |
|---|---|---|---|---|
| 1 | Skema penyimpanan ditegakkan DB (`$jsonSchema`) | 0 validator; 96% dict tangan; Pydantic hanya untuk request | Bentuk dokumen tak dijaga → E-07, E-09, E-21 | Model `*Doc` + validator `warn` lalu `error` untuk ±15 koleksi inti |
| 2 | Kosakata status terkendali | 303 grup enum, 0 ditegakkan saat simpan | Nilai liar dan filter negatif → E-10, E-11, E-19, R2-27 | Enum di validator; konstanta hasil generate; pemindai literal di CI |
| 3 | Keunikan kunci bisnis (indeks unik parsial) | 17 koleksi uang/legal tanpa unik; gagal membuat indeks hanya di-log | E-01, E-12, E-34, L-05, L-26 | Registri indeks tunggal (R1 §9.3); readiness merah bila indeks wajib absen |
| 4 | Idempotensi: Idempotency-Key (IETF draft, Stripe); *idempotent consumer* | Tanpa header; kunci UUID per panggilan (`marketing_fee.py:203`) | L-01, E-02, L-21 | `idempotency_keys(org_id,key)` unik + TTL; `event_consumptions(event_id,handler)` |
| 5 | Atomisitas multi-dokumen; *transactional outbox* | 0 transaksi; DB standalone | L-09, L-16, E-17 | Replica set; `with_transaction` untuk kuitansi, pembatalan, revrec, replace AR; outbox |
| 6 | Konkurensi optimistik / CAS | 13% transisi ber-guard; 0 field `version` | L-01, L-05, L-11 | `version` + filter status asal; 409 bila `modified_count==0` |
| 7 | Agregat DDD dan mesin status penulis tunggal | Penulis paralel; 4 definisi gerbang legal; 3 konsep BAST | E-06, E-08, L-02, L-03, L-07 | Agregat `Sale`; tabel transisi; uji AST "penulis tunggal" |
| 8 | Buku besar imutabel, *reversal-only* (Modern Treasury, ERPNext); simpan 10 tahun (UU KUP Ps. 28(11)) | Hapus fisik (`force_delete`), purge, impor/restore, migrasi baris | E-02, E-16, S-04, L-22 | Jurnal append-only; `reverse_journal`; peran DB tanpa `update`/`remove`; hash berantai |
| 9 | Waktu bitemporal (waktu bisnis vs waktu rekam) | Hanya instant; `[:7]`; kuitansi tanpa tanggal | E-05, E-33, L-13 | `*_at` BSON Date UTC; `*_date` lokal; `period` dihitung saat tulis; `value_date` wajib |
| 10 | Uang dan pembulatan eksplisit | Rupiah integer (sudah benar); `round()` banker's | E-45 | `Decimal` + `ROUND_HALF_UP` (perlu dikonfirmasi ke konsultan pajak) |
| 11 | Multi-tenancy (OWASP Multi-Tenant Cheat Sheet) | 348 default `ORG_ID`; RBAC global; 88 handler by-id | E-24, S-02..S-05 | ADR tenancy; `TenantRepo` sebagai satu-satunya pintu; uji 2 tenant di CI |
| 12 | Autentikasi (OWASP API2, ASVS V2/V3, NIST SP 800-63B) | OTP master bawaan, non-CSPRNG, percobaan tanpa batas; token di `localStorage`/URL; tanpa pencabutan | S-01, S-11 | OTP CSPRNG + hash + batas + *rate limit*; `token_version`; cookie HttpOnly |
| 13 | Otorisasi objek/properti/fungsi (API1/API3/API5) | Per handler; `view_own` opsional | S-02, S-05, S-07, S-09 | `authorize()` mengembalikan scope wajib; DTO per peran |
| 14 | Rahasia dan konfigurasi (ASVS 2.10, 6.4, 14.1; NIST SP 800-57) | Fallback literal; kredensial di riwayat git; satu `JWT_SECRET` | S-08, S-13 | *Fail-closed* saat start produksi; secret manager; kunci terpisah |
| 15 | Jejak audit tahan ubah (ASVS V7) | `insert_one` terpisah; bisa dihapus atau ditimpa restore | S-04, S-10 | Append-only, hash-chain, dari *change streams* |
| 16 | Retensi dan PDP (UU 8/1997; UU 27/2022 Ps. 16, 34, 46) | Purge menghapus semua; backup 14 hari; TTL salah tipe | L-19, S-15, E-30 | Retensi per kelas koleksi; arsip WORM ≥10 tahun; katalog PII |
| 17 | Pajak per *tax point*; NSFP dari Coretax (PER-11/PJ/2025) | 3 baris per deal; nomor faktur internal | L-14, E-04 | `tax_events` per penerimaan; NSFP diisi dari Coretax (perlu dikonfirmasi ke konsultan pajak) |
| 18 | PSAK 72 / IFRS 15 *point in time* | Revrec tanpa penjaga; tanggal = klik; denda ikut | L-02, E-03 | Revrec sebagai akibat event BAST/AJB; tanggal BAST; dapat dibalik |
| 19 | PP 12/2021 Ps. 22H–22L (pembatalan, PPJB, batas 80% dana) | Potongan 35/50% dari uang diterima; refund menunggu unit terjual ulang (`settings_store.py:220-230`) | L-04, L-10 | Kebijakan berversi per fase dan pihak lalai (perlu dikonfirmasi ke konsultan hukum) |
| 20 | Mutu data DAMA, rekonsiliasi subledger | `reconcile` hanya 5 akun + TB; menangkap 4 dari ±10 jenis kerusakan | L-18 | Job DQ harian: dokumen ↔ subledger ↔ GL, termasuk 1-1300 dan `source_event` |
| 21 | Tata kelola perubahan (CI, ADR, migrasi berversi) | 0 CI, 0 ADR; migrasi idempoten tiap startup | L-31 | CI: gate struktural, uji paralel, uji 2 tenant, round-trip |
| 22 | Platform DB (MongoDB: "always use a replica set in production") | Standalone, tanpa auth, log `/dev/null`, dump 14 hari | L-17 | `--replSet`, auth, log, `mongodump --oplog`, retensi berjenjang |

### 3.2 Kematangan (0–4)

Skala R1:
- 0 = tidak ada
- 1 = ad hoc
- 2 = sebagian/terdokumentasi
- 3 = ditegakkan dan diuji
- 4 = terukur dan terotomasi

Empat baris keamanan adalah **estimasi konsolidasi** dari bukti R3, bukan skor R1.

| Area (R1) | Kini → 12 bln | Area (R1) | Kini → 12 bln |
|---|---|---|---|
| Skema penyimpanan | 1 → 3 (inti keuangan 4) | Uang/pembulatan | 2 → 3 |
| Kosakata terkendali | 1 → 3 | Multi-tenancy | 1 → 3 |
| Keunikan | 2 → 4 | Katalog/integritas referensial | 1 → 3 |
| Idempotensi | 1 → 3 | Jejak audit | 1 → 3 |
| Atomisitas | 1 → 3 | Retensi 10 tahun + PII | 0 → 3 |
| CAS | 1 → 3 | Model pajak | 1 → 3 |
| Mesin status | 1 → 3 | Pengakuan pendapatan | 2 → 3 |
| Buku besar imutabel | 2 → 4 | Mutu data | 2 → 3 |
| Waktu | 1 → 3 | Tata kelola perubahan | 1 → 3 |
| **Rata-rata 18 area** | **1,2 → 3,1** | | |
| *Autentikasi (estimasi)* | 1 → 3 | *Otorisasi objek/tenant (estimasi)* | 1 → 3 |
| *Rahasia/konfigurasi (estimasi)* | 0 → 3 | *Perlindungan data pribadi (estimasi)* | 0 → 2 |

---

## 4. Relasi dan siklus hidup

### 4.1 Kesimpulan kunci

1. **Tidak ada akar agregat Sale** (AM-R1).
   - Penjualan tersebar di `deals`, `units`, `contracts`, `ar_invoices`, `contract_liabilities`, `revenue_recognitions`, `financing_apps`, `unit_handovers`, `cancellations`, `commissions`, `marketing_fees`, dan `booking_fee_invoices`.
   - `units` memegang 4–5 penunjuk balik: `reserved_by_deal`, `booked_by_deal`, `sold_by_deal`, `deal_id`, `handover_id`. Tiap pembaca dan pelepas memakai subset yang berbeda (R2-12).
   - Akibatnya, penulis tidak memeriksa status induk.
2. **Pintu samping yang menghidupkan entitas batal** (semua TK):
   - `POST /ar/{deal}/bast` → `recognize_revenue` (`routers/ar_router.py:222-230`, `finance_engine.py:741-775`) tanpa cek status deal, handover, atau pelunasan. Unit diset `sold`/`paid_off` dengan update by id tanpa org, deal diset `completed`, dan tanggal = saat klik (L-02).
   - `legal_advance` (`contracts_engine.py:630-664`) hanya memeriksa tahap yang tidak dikenal, tahap yang sudah tercatat, dan `legal_gates`. Pada AJB (`:709-722`) ia menulis unit `sold` + `sold_by_deal` tanpa CAS kepemilikan (L-03).
   - `_allocate`/`_recalc_invoice` (`finance_engine.py:423-499`) tidak melewati item `cancelled` dan menimpa status (L-08).
   - `POST /ar/{deal}/schedule` (`routers/ar_router.py:164-180`) hanya memeriksa keberadaan deal, lalu `replace=True` (L-08, E-04).
3. **Tiga konsep BAST plus satu gerbang yang membaca konsep yang salah** (L-07).
   - Tiga konsepnya: `unit_handovers`, `contracts.legal.bast`, dan `deals.bast_at` + `revenue_recognitions`.
   - `legal_gates` mencari handover dengan `state ∉ {"dibatalkan"}` (`contracts_engine.py:404-406`), padahal nilai nyatanya `issued`/`cancelled`. Akibatnya handover batal tetap lolos.
4. **Empat definisi prasyarat legal** (§4.4) untuk satu tonggak. Hasilnya bergantung pada menu yang dipakai. Inilah wujud relasional E-06.
5. **Pembatalan tidak mengenal sumber dana** (L-04, TK).
   - `received` diambil dari `contract_liabilities.balance` (`cancellation_engine.py:107-111`).
   - Modul pembatalan tidak merujuk `financing_apps` atau KPR sama sekali (grep: 0).
   - Bahwa saldo ini memasukkan pencairan bank sehingga uang bank ikut "dikembalikan ke pembeli" adalah **dugaan** dari R2 (statis).
6. **Aturan PP 12/2021 tidak dimodelkan sebagai data** (AM-R2): fase pra/pasca-PPJB, pihak lalai, tenggat 30 hari, denda 1‰/hari, prasyarat PPJB di tingkat proyek/kawasan, dan batas 80% dana (L-10).

### 4.2 ER ideal (R2 §3.5)

```mermaid
erDiagram
  PROJECT ||--o{ PROJECT_PERMIT : "PBG, sertifikat induk, PSU, keterbangunan"
  PROJECT ||--o{ UNIT : "project_id"
  UNIT ||--o| LAND_TITLE : "sertifikat pecahan"
  UNIT ||--o| SALE : "current_sale_id (unik aktif)"
  SALE ||--|{ SALE_PARTY : "pembeli, co-buyer"
  SALE_PARTY }o--|| CUSTOMER : "customer_id"
  CUSTOMER ||--o{ LEAD : "lead.customer_id"
  SALE ||--o{ LEGAL_MILESTONE : "SPR, PPJB, AKAD, AJB (unik per jenis)"
  SALE ||--|| RECEIVABLE : "satu per sale"
  RECEIVABLE ||--|{ INSTALLMENT : "versi jadwal + adendum"
  RECEIPT ||--|{ ALLOCATION : "alokasi"
  ALLOCATION }o--|| INSTALLMENT : "installment_id"
  RECEIPT ||--o| RECEIPT_VOID : "void + jurnal balik"
  SALE ||--o| FINANCING : "unik aktif per sale"
  FINANCING ||--o{ DISBURSEMENT : "tranche"
  SALE ||--o| HANDOVER : "unik terbit per sale"
  SALE ||--o{ CANCELLATION : "maks satu terbuka"
  CANCELLATION ||--o| REFUND_OBLIGATION : "tenggat 30 hari"
  SALE ||--o{ COMMISSION_ACCRUAL : "unik (sale, penerima, pemicu)"
  SALE ||--o| REVENUE_RECOGNITION : "akibat HANDOVER/AJB, dapat dibalik"
  JOURNAL }o--|| BUSINESS_SOURCE : "unik (source_type, source_id, kind)"
  JOURNAL ||--o| JOURNAL : "reversal_of"
  PORTAL_ACCOUNT }o--|| CUSTOMER : "org_id + customer_id"
```

### 4.3 Mesin status ideal (paling penting)

**Unit.** Ketersediaan adalah proyeksi dari Sale. Dimensi konstruksi dan hak atas tanah dipisah.

```mermaid
stateDiagram-v2
  [*] --> available
  available --> held: sale.reserved (CAS current_sale_id null ke id)
  held --> available: sale.expired / sale.cancelled (CAS current_sale_id = id)
  held --> under_contract: sale.spr_signed
  under_contract --> available: sale.cancelled (CAS, sesudah refund diputuskan)
  under_contract --> transferred: sale.handed_over atau sale.ajb
  transferred --> [*]
  available --> blocked: blokir manual (alasan)
  blocked --> available: buka blokir
```

**Sale dan legal.** Pembatalan bergantung pada fase. Setelah AJB tidak ada transisi batal; yang ada hanya proses "beli kembali" yang terpisah.

```mermaid
stateDiagram-v2
  [*] --> reserved: NUP/BF (TTL)
  reserved --> expired: TTL habis
  reserved --> cancelled_pre: batal (refund BF menurut kebijakan)
  reserved --> spr_signed: SPR + jadwal
  spr_signed --> ppjb_signed: gerbang 22I proyek + notaris
  spr_signed --> cancelled_pre: 22H (lalai pelaku 100%, KPR ditolak potong 10%, lain 20%)
  ppjb_signed --> financed: KPR SP3K lalu akad
  ppjb_signed --> paid_off: tunai lunas
  financed --> paid_off: pencairan bank selesai
  ppjb_signed --> cancelled_post: 22L (lalai pelaku 100%, lalai pembeli maks 10% harga)
  financed --> cancelled_post: hanya dengan penyelesaian bank
  paid_off --> handed_over: BAST
  handed_over --> ajb_signed: AJB PPAT
  paid_off --> ajb_signed: AJB lebih dulu (KPR ready stock)
  ajb_signed --> title_transferred: balik nama
  title_transferred --> closed
  cancelled_pre --> [*]
  cancelled_post --> [*]
```

**Serah terima.** Void memicu kompensasi lewat event: revrec, legal, dan unit dibalik.

```mermaid
stateDiagram-v2
  [*] --> scheduled: Sale aktif + konstruksi selesai
  scheduled --> inspected: inspeksi bersama + daftar cacat
  inspected --> issued: BAST ditandatangani
  issued --> voided: salah terbit, tanpa klaim terbuka
  issued --> warranty_active: masa pemeliharaan
  warranty_active --> warranty_closed: masa habis
  voided --> [*]
  warranty_closed --> [*]
```

**AR** (R2 §3.6):
- Item tidak dihapus atau ditimpa setelah ada pembayaran. Perubahan dilakukan lewat adendum berversi.
- `cancelled` dan `superseded` bersifat terminal.
- Alokasi ke item batal ditolak.

| Entitas | Aktual | Ideal |
|---|---|---|
| Unit | 6 status; 14 situs penulis; 3 dimensi dalam satu field; penunjuk deal ganda | 1 dimensi ketersediaan (proyeksi Sale); 1 penunjuk `current_sale_id` dengan CAS |
| Deal/kontrak | 2 dokumen, 3 field status + `legal_stage` "terakhir dicatat"; jalur legal lama dan baru hidup bersama | 1 agregat Sale; tonggak legal sebagai himpunan bergerbang |
| AR | Status dihitung ulang dari angka (menimpa `cancelled`); 5 jalur replace | Item terminal; adendum berversi |
| Serah terima | 3 konsep BAST; batal menebak status unit (`handover_engine.py:402-406`) | 1 Handover per Sale; void memicu kompensasi lewat event |

### 4.4 Gerbang prasyarat legal: empat definisi untuk satu tonggak (R2 §4)

| Tonggak | `deals_router` (lama) | `contracts_engine.legal_gates` | `documents_router` | PP 12/2021 (perlu dikonfirmasi ke konsultan hukum) |
|---|---|---|---|---|
| PPJB | Tanpa gerbang bermakna | DP terbayar | Progres **unit** ≥20% | 5 kepastian, termasuk keterbangunan 20% **kawasan**; notaris; dana ≤80% sebelum syarat terpenuhi |
| AJB | Tanpa cek bayar (`deals_router.py:550-556`) | KPR: PPJB + akad; tunai: lunas + BAST (filter salah) | Ada `revenue_recognitions` | Akta PPAT; sertifikat pecahan |
| BAST | `/ar/{deal}/bast` tanpa gerbang | `unit_handovers` (filter `dibatalkan` tidak cocok) | — | Waktu serah terima diperjanjikan (22J) |

### 4.5 Invarian lintas entitas

Lapisan penegak:
- **DB:** indeks unik parsial atau `$jsonSchema`.
- **AGG:** layanan agregat sebagai satu-satunya penulis, dengan transisi CAS.
- **REK:** rekonsiliasi harian.

| ID | Invarian | Hari ini | Seharusnya | Temuan |
|---|---|---|---|---|
| INV-01 | ≤1 Sale aktif per unit | CAS hanya saat hold; booking dan sweeper tanpa CAS; tanpa indeks | DB `active_unit_key` unik parsial; AGG CAS `current_sale_id`; REK | L-05 |
| INV-02 | Status unit konsisten dengan Sale dan Handover | Tidak dijaga; 14 situs penulis | AGG proyeksi; REK | L-07, E-08 |
| INV-03 | Sale batal ⇒ tidak ada langkah legal, alokasi, revrec, atau pengingat baru | Tidak dicek di `legal_advance`, `apply_receipt`, `recognize_revenue`, jadwal AR | AGG cek `sale.state`; REK aktivitas setelah `cancelled_at` | L-02, L-03, L-08 |
| INV-04 | PPJB ⇒ prasyarat 22I proyek + DP + jeda | Tiga definisi berbeda | AGG gerbang tunggal + `ProjectPermit`; DB unik per tonggak | L-10 |
| INV-05 | Dana pra-PPJB ≤80% harga | Tidak ada | AGG saat menerbitkan termin; REK | L-10 |
| INV-06 | AJB ⇒ PPJB ∧ (lunas atau akad) ∧ sertifikat pecahan | Sebagian; jalur lama tanpa cek bayar | AGG + `LandTitle` | L-03, E-06 |
| INV-07 | BAST ⇒ Sale aktif; tepat satu BAST terbit per Sale | Checklist tidak menahan; tanpa indeks | DB unik parsial `state=issued`; AGG | L-07 |
| INV-08 | Revrec ⇔ tonggak pengalihan pengendalian; void ⇒ revrec dibalik | Berdiri sendiri; tidak dibalik | AGG handler event; DB unik aktif | L-02 |
| INV-09 | Jurnal terposting immutable | Migrasi menulis ulang; hapus keras | DB peran tanpa update/remove; AGG `reverse()` | L-22, E-16 |
| INV-10 | Jurnal idempoten per kunci bisnis | Per id event; indeks tidak unik | DB unik `(org_id, source_event)` | E-02, L-01 |
| INV-11 | Komisi/fee unik per (sale, penerima, pemicu); status hanya maju; batal ⇒ clawback | `paid → approved` mungkin (`finance_commission.py:62-75`) | DB unik; AGG CAS; handler `sale.cancelled` | L-11, E-12, E-34 |
| INV-12 | Jadwal AR immutable setelah pembayaran atau PPJB, kecuali lewat adendum | 5 jalur dengan penjaga berbeda | AGG `Receivable.reschedule` | L-08, E-04 |
| INV-13 | ≤1 Financing aktif per Sale; batal ⇒ penyelesaian bank | Tidak unik; tidak disentuh pembatalan | DB unik parsial; AGG | L-04, E-28 |
| INV-14 | Liabilitas kontrak dipisah per sumber dana (pembeli vs bank) | Satu saldo campuran | AGG ledger per sumber; REK | L-04 |
| INV-15 | Potongan dan tenggat refund mengikuti fase dan pihak lalai | 35/50% dari uang diterima; menunggu jual ulang | AGG kebijakan berversi + `due_at`; REK | L-10 |
| INV-16 | Setelah AJB tidak bisa dibatalkan | Penahan hanya saat pengajuan; jalur lama tidak terbaca | AGG; validasi ulang saat `decide` | L-09, E-06 |
| INV-17 | Kuitansi immutable; koreksi = void + jurnal balik | Hapus keras masih ada | AGG; tanpa hapus keras | E-16, E-18 |
| INV-18 | Hapus tidak boleh melepas pengikatan entitas lain atau menghapus induk yang punya jejak uang | Tidak dicek (`force_delete.py:108-116`) | AGG RESTRICT + CAS pelepasan | L-06 |
| INV-19 | Pembeli portal melihat semua Sale miliknya dalam org, dan hanya itu | Lewat `customer.lead_id` pertama; provisioning tanpa org | AGG `SaleParty` + org; REK | E-13 |
| INV-20 | Lead tidak `lost` selama punya Sale aktif; satu definisi `won` | Tidak dijaga | AGG proyeksi | L-27 |
| INV-21 | Status hanya dari enum terdaftar | Tidak divalidasi saat tulis | DB enum `$jsonSchema`; REK | E-41 |

Invarian prototipe (I-01..I-17) ada di §7.5.

---

## 5. Keamanan

### 5.1 Konteks severity

Kode mendukung beberapa org dalam satu DB:
- `POST /api/orgs` dan `/{org_id}/switch` (`routers/orgs_router.py:67,123`),
- seed membuat dua tenant (`seed.py:126-130`).

Sebaliknya, deploy per domain memakai satu DB (`deploy/add_instance.sh`). Pertanyaan K-09 putaran 1 tetap terbuka (KP-01). Bila produksi benar-benar satu org per DB, sisi lintas tenant S-02..S-05 turun satu tingkat. Namun:
- eskalasi ke `super_admin` tetap eskalasi ke peran platform,
- S-01 tetap Kritis dalam model apa pun.

### 5.2 Register keamanan (dideduplikasi)

| ID | Temuan | Sev | Standar | Bukti / Verifikasi | Perbaikan | ID asal |
|---|---|---|---|---|---|---|
| S-01 | Masuk portal pembeli tanpa memegang nomor: (1) OTP master punya nilai bawaan, dan kode kosong diterima bila env diset kosong; (2) `dev_code` dikembalikan saat WA simulasi; (3) OTP dari `random.randint`, disimpan polos; (4) `attempts` diset 0 dan tak pernah naik; (5) tanpa *rate limit*. Untuk aplikasi penghuni ditambah: geofence klien sebagai syarat buka gerbang, token 12 jam tanpa registri perangkat | **Kritis** | API2:2023; ASVS 2.2.1, 2.7.x; NIST SP 800-63B §5.2.2 | **TK** `routers/portal_router.py:6,97-111,124-137`, `notifications.py:44-45` + **DE** (R3). Prototipe: ST `frontend/src/prototype/services/api/security.js:112` | Hapus OTP master; `secrets` + hash; batas percobaan + kunci sementara; rate limit per nomor/IP; `dev_code` hanya bila `ENV≠production`; lookup ber-org + email lowercase; sesi per perangkat yang bisa dicabut | §3.5, P0-1, E-13 (lookup), A1-09, R3-01, R5-04, R5-10, R5-13 |
| S-02 | Owner tenant bisa menaikkan diri ke `super_admin` dan mereset sandi user tenant lain | **Kritis** | API5/API1; ASVS 4.1.3, 4.3.1 | **TK** `routers/admin_router.py:255` (cari user tanpa `org_id`), `:261-267` (`super_admin` tidak ditolak), `:272-275` + **DE** (R3: rantai org-nusa → org-sipro) | `super_admin` hanya lewat CLI platform + MFA; filter `org_id`; pemberian peran monoton | R3-02 |
| S-03 | Matriks RBAC dan peran kustom global lintas tenant | **Kritis** | API5/API8; ASVS 4.1.1 | **TK** `rbac.py:140` (`roles` tanpa org), `:256,287` (`permission_settings` kunci global) + **DE** (R3) | Sementara: hanya peran platform yang boleh mengubah matriks. Target: override per org di atas bawaan platform | R3-03 |
| S-04 | Backup, restore, dan impor penuh: (1) mode merge menimpa dokumen tenant lain berdasarkan `_id`/`id`; (2) mode replace menghapus izin global; (3) impor/restore menulis jurnal, periode, counter, dan audit; (4) arsip berisi hash sandi | **Kritis** | API1/API5; ASVS 7.3.3 | **TK** `data_mgmt_backup.py:52-53` (filter `{}` untuk `permission_settings`), `:172` (`delete_many`), `:189` (`replace_one` upsert tanpa org) + **DE** (R3); R1-05 ST (`data_mgmt_full_schema.py:15`) | Hanya koleksi tenant; kecualikan audit, jurnal, periode, counter; tanpa `password_hash`; checksum dan tanda tangan arsip; mode `setup` vs operasional | R3-04, R1-05, sebagian E-16 |
| S-05 | BOLA by-id: baca dan batalkan deal tenant lain; komplain menunjuk unit orang lain; artefak AI dan komentar activity lintas org | Tinggi | API1 | **DE** (R3) | `TenantRepo`; 404 untuk objek lintas tenant | R3-05, E-24 (by-id), A1-17, R2-31, sebagian R3-14 dan R3-18 |
| S-06 | OTP pembeli terbaca oleh semua pemegang `inbox:view` | Tinggi | API1/API3; ASVS 2.7.5, 8.3.4 | **TK** OTP dikirim sebagai isi pesan (`routers/portal_router.py:106`); daftar pesan hanya membuang `document` (`wa_stats.py:70`) + **DE** (R3) | Redaksi OTP sebelum disimpan; scope `/wa/messages` | R3-06 |
| S-07 | KTP/KK/SLIK bisa diunduh semua staf; unggahan HTML/SVG disajikan inline (stored XSS); token di `localStorage` | Tinggi | API1/API3; ASVS 12.x | **DE** (R3) | Otorisasi per `doc_type`; allow-list MIME; `attachment` + CSP sandbox; token di cookie HttpOnly | R3-07 |
| S-08 | Kredensial bawaan/demo: sandi demo literal; fallback sandi super admin; sandi super admin direset tiap startup; demo user aktif di compose produksi; rahasia di riwayat git | Tinggi (**Kritis bila produksi memakai default, DG**) | ASVS 2.5.4, 2.10.4, 6.4.1 | **TK** `seed.py:28,32,55-73`, `deploy/compose.instance.yml:37`, `deploy/docker-compose.yml:32` + **DE** (R3 T02). Lokasi riwayat git dan commit ada di R3-08 | Rotasi semua; `SEED_DEMO_USERS=false`; aplikasi menolak start bila rahasia kosong atau bernilai contoh; secret scanning | R3-08, AM-14 (sebagian) |
| S-09 | PII berlebih di respons; mass assignment `kyc_status` | Tinggi | API3; ASVS 5.1.2 | **DE** (R3) | DTO per peran; transisi KYC lewat endpoint khusus | R3-09 |
| S-10 | Force delete menghapus permanen catatan keuangan dan pajak; audit tidak lengkap dan bisa diubah | Tinggi | ASVS 7.1.3, 7.3.3 | **DE** (R3 T25; R4-35) | Void/reversal; audit append-only + hash-chain | R3-10, E-16 |
| S-11 | Sesi: tanpa pencabutan token; token di URL dan `localStorage`; sandi minimal 6 karakter; tanpa lockout | Sedang | API2; ASVS 2.1.1, 3.x | **DE** (R3) | `token_version`; lockout; sandi ≥12 karakter | R3-11 |
| S-12 | Webhook lead tanpa autentikasi; verifikasi WA lolos bila secret kosong; `ORG_ID` hardcoded; formula injection di ekspor | Sedang | API4/API6/API8; OWASP CSV Injection | **DE** (R3) | Verifikasi *fail-closed*; endpoint per org; netralisasi `= + - @` | R3-12 |
| S-13 | Satu `JWT_SECRET` untuk tiga fungsi; kunci Fernet diturunkan darinya; dekripsi gagal senyap | Sedang | ASVS 6.4.x; NIST SP 800-57 | ST (R3) | KEK/DEK dengan `kid`, MultiFernet, kunci staf dan portal terpisah | R3-13 |
| S-14 | AI: masking PII tidak lengkap; prapemeriksaan KPR tanpa cek persetujuan di jalur staf; transfer lintas negara | Sedang | API10; UU PDP Ps. 56 | DE sebagian (R3) | Masking berbasis katalog; consent; perjanjian pemrosesan (perlu dikonfirmasi ke konsultan hukum) | R3-14 |
| S-15 | Siklus hidup data pribadi: tanpa enkripsi field, retensi, eksekusi penghapusan, prosedur insiden; TTL salah tipe sehingga tidak pernah jalan | Sedang | ASVS 8.x, 6.1.1; UU PDP Ps. 46 | ST (R3) | Katalog PII; TTL bertipe Date; runbook notifikasi 3×24 jam; DPIA/ROPA | R3-15, E-30 (PII) |
| S-16 | `$regex` dari input tanpa escape di enam router | Rendah | ASVS 5.3.4 | DE (R3) | `re.escape` | R3-16 |
| S-17 | Default CORS `*` dengan kredensial; header keamanan belum lengkap | Rendah | ASVS 14.5.3, 14.4.3 | DE (R3) | Allow-list origin; CSP/HSTS | R3-17 |
| S-18 | SSRF lewat gateway tidak resmi; token `doc_share` disimpan polos; komentar activity lintas org | Rendah | API7; ASVS 12.6.1 | ST (R3) | Allow-list host; hash token | R3-18 |

### 5.3 Kontrol yang sudah baik (R3 §4)

Tenant diambil dari rekaman user, bukan dari request; `customers_router` menjawab 404 untuk objek tenant lain; Pydantic menolak operator NoSQL di login; `JWT_SECRET` tanpa fallback dengan HS256 dikunci; token `doc_share` kuat dan bisa dicabut; portal setelah login sudah ber-scope pemilik; compose produksi memakai `ENV=production`, `COOKIE_SECURE`, dan `/docs` mati; ada limiter 429 di endpoint publik dan legal. Endpoint OTP portal **tidak** termasuk limiter itu (TK: tidak ada limiter di `routers/portal_router.py`).

### 5.4 Catatan regulasi keamanan

Estora saat ini tidak memproses pembayaran, sehingga rezim PJP belum berlaku langsung. Namun bukti bayar, rekening, slip gaji, dan iDeb SLIK adalah **data keuangan pribadi** (UU PDP Ps. 4(2) f). Konsekuensinya:
- **DPIA** wajib.
- **Notifikasi kegagalan 3×24 jam** wajib (Ps. 46).
- Pemakaian dan penyimpanan iDeb SLIK oleh developer **perlu dikonfirmasi ke konsultan hukum** (POJK 18/2017 jo. 64/2020 jo. 11/2024; KP-24).

---

## 6. Jalur tidak bahagia

### 6.1 Polanya

Dalam 43 eksperimen R4, penahan bekerja bila aksi diulang **sesudah** aksi pertama selesai. Penahan gagal pada tiga keadaan:
1. **Bersamaan:** klik ganda, retry jaringan, dua tab, dispatcher inline bersamaan dengan tick scheduler.
2. **Gagal di tengah:** tidak ada transaksi, saga, atau kompensasi.
3. **Koreksi mundur:** hapus, replace, impor basi.

Akar teknisnya AT-1..AT-3 (AK-1..AK-4) dan AD-4 (AK-5). Platform (AT-4, R4-41) menaikkan kemungkinan kejadian. Bila worker lebih dari satu, setiap job terjadwal berjalan N kali karena `start_scheduler()` tidak punya *leader lock*.

### 6.2 FMEA teratas (RPN = keparahan × kemungkinan × sulit dideteksi)

| # | ID R4 | Mode kegagalan dan efek | S·O·D | RPN | Gabungan |
|---|---|---|---|---|---|
| 1 | R4-06 | Klik ganda/retry "Simpan kuitansi" → 2 kuitansi resmi; AR dan GL dobel | 8·6·7 | 336 | L-01 |
| 2 | R4-20 | Replace jadwal AR setelah PPN disetor → catatan pajak terhapus; PPN Rp102 jt diakru dan disetor 2× | 9·4·9 | 324 | E-04 |
| 3 | R4-02 | Approve/bayar komisi paralel → Rp70,8 jt keluar untuk komisi Rp35,4 jt; rekonsiliasi tetap hijau | 8·5·8 | 320 | L-01, L-11 |
| 4 | R4-03 | Bayar marketing fee paralel → 2 `payments_out` | 8·5·8 | 320 | L-01, E-12 |
| 5 | R4-15 | Dua transfer sah identik dalam satu mutasi → yang kedua dibuang tanpa jejak | 7·5·9 | 315 | L-15 |
| 6 | R4-07 | Event diproses 2× / `post_journal` paralel → 5 paralel menghasilkan 5 jurnal | 8·5·7 | 280 | E-02 |
| 7 | R4-21 | Reservasi kedaluwarsa dengan BF sudah dibayar → titipan tertahan tanpa tugas | 7·5·8 | 280 | L-12 |
| 8 | R4-13 | Orang yang sama dari kampanye baru → atribusi kampanye hilang | 5·6·9 | 270 | E-14, E-15 |
| 9 | R4-04 | Kuitansi berbeda bersamaan → *lost update* AR Rp30 jt | 8·4·8 | 256 | E-17 |
| 10 | R4-36 | Re-impor ekspor basi → revisi harga kembali ke nilai lama tanpa peringatan | 7·4·9 | 252 | L-20 |
| 11 | R4-23 | Klik ganda "Tagih denda" → pendapatan denda 2×, AR hanya 1 item | 6·5·8 | 240 | E-03, L-01 |
| 12 | R4-22 | Booking bersamaan dengan sweeper → deal punya AR dan komisi, tetapi `expired` dan unit `available` | 9·3·8 | 216 | L-05 |
| 13 | R4-33 | AJB lewat jalur lama lalu pembatalan → rumah ber-AJB kembali menjadi stok | 10·3·7 | 210 | E-06 |
| 13 | R4-08 | Bayar BF paralel → 2 kuitansi, titipan 2× | 7·5·6 | 210 | L-01, L-12 |
| 15 | R4-01 | Bayar AP paralel → Rp40 jt keluar untuk tagihan Rp20 jt | 8·5·5 | 200 | L-01 |
| 15 | R4-19 | Handler B gagal → retry menjalankan ulang handler A | 5·5·8 | 200 | L-21 |

**Deteksi (R4-40, L-18).** Di DB uji R4 setelah semua kerusakan dibuat, `reconcile` hanya menandai 4 cek: 2-1100, 2-1200, 2-1400, 2-1450. Yang **tidak** tertangkap:
- selisih AR terbayar vs kuitansi di 4 deal (Σ|selisih| Rp795 jt),
- AP, komisi, dan fee vs uang keluar,
- 7 kunci `source_event` dengan 10 jurnal kelebihan senilai Rp277.993.824.

Angka ini berasal dari data eksperimen, **bukan produksi**.

### 6.3 Status temuan putaran 1 yang disentuh putaran 2

| E | Status | Bukti putaran 2 | Catatan |
|---|---|---|---|
| E-01 | **Dipersempit** | R4-D1 (100/100 unik); B-E1 | Bukan perlombaan. Penyebabnya konfigurasi pola/reset, purge, dan tanpa indeks unik (TK: tidak ada unik `receipt_no` di `indexes.py`/`seed_indexes.py`). Tetap Kritis |
| E-02 | **Terbukti** | R4-07 (1g–1m, 4c) | TK `gl_engine.py:127-131,182`; `seed_indexes.py:128` |
| E-03 | **Terbukti** | R4 4c, R4-23 | TK `late_fee_engine.py:50-51`; `finance_engine.py:753` |
| E-04 | **Terbukti** | R4-20, R4-10 (6 `tax_records`) | TK `finance_engine.py:390` |
| E-05 | **Terbukti** | R4-26 (posting 00:00–06:59 WIB tanggal 1) | TK `cash_period_lock.py:47`. Di putaran 1, B-T4 belum berhasil mereproduksi |
| E-06 | **Terbukti, diperluas** | R4-33; R2-15 (4 definisi gerbang) | TK `deals_router.py:550-556` |
| E-07 | Belum diuji ulang | — | TK masih ada (`docgen.py:476-478` vs `masterplan.py:208`) |
| E-08 | Diperluas | R2-01, R2-06, R4-09 | L-02, L-07 |
| E-09 | **Terbukti** | R4-34; R2-14 | Penahan membaca `status`, padahal field-nya `state` |
| E-10 | **Terbukti, diperluas** | R4-21, R4-22, R2-27 | L-05, L-12 |
| E-11 | Tetap | R2-18 | L-27 |
| E-12 | Diperluas | R2-21 (pemicu tidak semantik); R4-03 (varian konkurensi) | L-01 |
| E-13 | Diperluas | R2-16 (lewat `customer.lead_id` pertama) | Bagian OTP/lookup digabung ke S-01 |
| E-14 | **Terbukti** | R4-12, R4-39 | Lead ganda tidak tercipta pada redelivery bersamaan; kegagalan palsu dan HTTP 500 saat impor |
| E-15 | Diperluas | R4-13 | Atribusi kampanye kedua hilang |
| E-16 | **Terbukti, diperluas** | R4-35, R3 T25, R2-11, R2-32 | S-10, L-06 |
| E-17 | **Terbukti** | R4-04, R4-05, R4-16 | L-01, L-16 |
| E-18 | Diperluas | R2-23 | Dua jalur koreksi kuitansi |
| E-19 | Diperluas | R2-07, R2-08 | L-08 |
| E-23 | **Dipersempit** | R4-D3 (jalur master: 0 perubahan); B-E2/E3 tetap (jalur "Semua Data") | §6.4 konflik 3. Varian baru: L-20 |
| E-24 | **Terbukti** (bagian by-id) | R3 (BOLA deal) | S-05. Aspek proses latar per org tetap |
| E-27 | Diperluas | R2-29 | Salinan hierarki tidak ada di `DENORM_MAP` |
| E-28 | Diperluas | R2-22 | Dua field status KPR; SLIK lolos menjadi `approved` |
| E-30 | Diperluas | R1-06, R3-15 | L-19, S-15 |
| E-33 | **Terbukti** | R4-31 | Jatuh tempo dari tanggal dasar UTC |
| E-34 | **Terbukti** (varian konkurensi) | R4-02 | L-01, L-11 |
| E-35 | Diperluas | R2-30, R4-37 | Harga negatif lolos |
| E-37 | Sejenis | R4-15 | L-15 |
| E-41 | Diperluas | R2-27 | `expired`, `closed`, `cancelled` di luar enum |
| E-45 | **Terbukti** | R4-30, R1-13 | Pembulatan banker's |
| E-46 | Terkait | R4-29 | Retensi 150% di-approve, jurnal gagal diam-diam |

Tidak disentuh putaran 2, sehingga status putaran 1 tetap berlaku: E-20, E-21, E-22, E-25, E-26, E-29, E-31, E-32, E-36, E-38, E-39, E-40, E-42, E-43, E-44, E-47, E-48, E-49, E-50.

### 6.4 Konflik antarlaporan dan penyelesaiannya

1. **"Unit dijual dua kali": R4 bilang terbantah, R2 bilang mungkin.** Keduanya benar karena jalurnya berbeda.
   - **Reservasi paralel** atomik (`sales_reserve.py:62`, CAS `status: available`), terbukti [200, 409].
   - Jalur lain menulis by-id tanpa CAS kepemilikan: (a) **booking vs sweeper** (R4-22, DE; TK `deals_router.py:404-436` cek status di Python lalu update by id, `engine_sweepers.py:13-26` set `expired` dan unit `available` tanpa syarat); (b) **AJB jalur lama lalu pembatalan** (R4-33, DE; E-06); (c) **`legal_advance` AJB pada kontrak batal** menimpa `sold_by_deal` (TK, dampak belum dieksperimenkan); (d) **`force_delete`** melepas unit tanpa memeriksa bahwa unit masih terikat ke deal itu (TK `force_delete.py:108-116`, dampak DG); (e) **tidak ada indeks unik "satu deal aktif per unit"** (R2-13).
   - Kesimpulan: L-05 ditetapkan Tinggi. Jalur E-06 tetap Kritis.
2. **E-01.** Counter atomik (R4-D1) dan nomor kembar (B-E1) tidak bertentangan. Kembar lahir dari konfigurasi reset/pola dan purge yang me-reset counter, ditambah ketiadaan indeks unik. Perbaikan P0-7 putaran 1 tetap, tetapi alasannya bergeser dari "konkurensi" ke "konfigurasi + constraint".
3. **E-23.** R4 menguji `/api/data-mgmt/export.xlsx` + `/import` pada 16 koleksi master; `document_templates` dan `ad_spend` tidak termasuk. B-E2/E3 menguji jalur "Semua Data". Konversi sel `_cell_value` (`data_mgmt_excel.py:150-160`) dipakai kedua jalur, tetapi data yang terdampak (string kosong pada template) hanya ada di jalur penuh.
4. **BAST ganda.**
   - R4 6c, kontrol positif: dua BAST dengan `client_ref` sama menghasilkan [409, 200].
   - R2-26/R5-06: `issue()` memakai cek-lalu-sisip tanpa indeks unik (TK `handover_engine.py:310-313`).
   - Perbedaannya: dedup `offline_intake` hanya bekerja bila `client_ref` sama. Dua permintaan berbeda (dua staf/tab) belum diuji, sehingga **dugaan**.
5. **E-14 vs R4-12.** Indeks `uq_leads_phone` mencegah lead ganda pada redelivery bersamaan. E-14 tetap berlaku untuk impor dan jalur yang melewati normalisasi (B-E6 HTTP 500, R4-39).
6. **E-05 dan jurnal manual.** Input tanggal polos di dialog jurnal manual aman (kontrol positif R4: periode tertutup ditolak 400). Yang terdampak adalah posting otomatis pukul 00:00–06:59 WIB di tanggal 1 (R4-26).
7. **Zona waktu.** C-A08 mengasumsikan `projects.timezone` ada. R5-15 membuktikan field itu belum ada. R1 §9.4 dan R5 mengusulkan `orgs.timezone`/`estates.timezone` (bawaan `Asia/Jakarta`). Keputusannya ada di KP-13.
8. **Severity keamanan vs model deploy.** Lihat §5.1. Ini bukan konflik bukti, tetapi ketergantungan pada keputusan KP-01. Putaran 2 **tidak** menjawab K-09.
9. **P0-11 putaran 1 vs R2-01.** Putaran 1 hanya menyoroti `paid_off`/`sold` tanpa cek pelunasan. R2 memperluasnya: juga tanpa handover dan untuk deal batal. Ini perluasan, bukan pertentangan. Keduanya digabung menjadi P0-G.

---

## 7. Prototipe aplikasi penghuni

### 7.1 Kesimpulan desain ideal (R5)

1. **Uang kawasan milik "buku", bukan "org".**
   - Operator kawasan bisa berganti: developer → badan pengelola/paguyuban → PSU diserahkan ke pemda.
   - Model yang dibutuhkan: `estates`, `estate_operators`, `operator_terms` (berjangka), `ledger_books`, dan buku besar kawasan double-entry yang terpisah dari GL developer.
   - Buku kas tunggal versi C tidak cukup.
2. **Niat bayar ≠ uang masuk.**
   - Uang yang sudah berpindah tidak pernah ditolak. Ia dicatat sebagai `payments`, lalu dialokasikan, dijadikan kredit rumah tangga, atau direfund.
   - Lebih bayar menjadi titipan yang tidak bisa dipindahkan. Ini menghindari unsur uang elektronik (PBI 23/6/PBI/2021).
3. **Kepemilikan ≠ deal ≠ hunian.**
   - Ketiganya dimodelkan terpisah: `unit_ownerships` (BAST, jual-kembali, waris, lelang), `households`, dan `occupancy_periods`.
   - Portal hari ini menurunkan "rumah saya" dari deal aktif (TK `portal_scope.py:42-67`).
4. **Data keamanan dan privasi sejak awal.**
   - Tanpa CCTV di MVP.
   - Anak tanpa akun secara bawaan, dan `consent_records` bersifat append-only.
   - Sesi per perangkat; tidak ada PIN, OTP, atau kode tamu yang disimpan polos.
5. **Penulis tunggal + outbox + indeks unik** untuk setiap mesin status.

### 7.2 Register prototipe

| ID | Temuan | Sev | Verifikasi | ID asal |
|---|---|---|---|---|
| H-01 | Operator kawasan dan buku uang tidak dimodelkan; GL satu entitas per org | **Kritis** | **TK** (tidak ada `ledger_books`/`estate_operators` di `backend/`; isolasi uang per `org_id`, `routers/orgs_router.py:1-11`) | R5-01, C-B02, C-B10, K-P1 |
| H-02 | Buku kas tunggal (`estate_cash_entries` versi C) tidak bisa mencatat piutang, titipan, kliring, refund, PPN | **Kritis** | Tinjauan desain: diperiksa terhadap dokumen C (`skema-2026-12/C-prototipe-penghuni.md:714`); koleksi ini belum ada di kode | R5-02, C-A07, C-B02 |
| H-03 | Uang terlambat/ganda ditolak di prototipe dan ujinya; `apply_receipt` menolak lebih bayar secara bawaan | **Kritis** | **TK** `frontend/src/prototype/__tests__/payments.test.js:61-68`; `finance_engine.py:514-547` (bawaan `allow_overpay=False`) | R5-03, C-A01, C-B04 |
| H-04 | Kepemilikan unit diturunkan dari deal; jual-kembali, waris, dan lelang tidak bisa dimodelkan | **Kritis** | **TK** `portal_scope.py:42-67` | R5-05, C-A02, C-B01 |
| H-05 | Batas BI untuk dompet, poin, dan pasar belum diterjemahkan ke model | Tinggi | ST | R5-07, K-P8 |
| H-06 | MDR QRIS tidak boleh dibebankan ke warga; `fee_bearer` belum dikunci | Tinggi | ST | R5-08 |
| H-07 | Pajak tagihan kawasan bergantung pada status operator; tagihan tanpa kategori pajak per baris (perlu dikonfirmasi ke konsultan pajak) | Tinggi | ST | R5-09, C-A09 |
| H-08 | CCTV kawasan untuk warga, CCTV rumah vs penyewa/ART, tanpa log akses (UU PDP Ps. 17) | Tinggi | ST | R5-11, C-B11 |
| H-09 | Data anak dan persetujuan wali (PP 33/2026); prototipe memaksa nomor WA ≥10 digit untuk setiap anggota | Tinggi | ST `frontend/src/prototype/services/api/resident.js:65` | R5-12 |
| H-10 | Gerbang luring dan konflik sinkron tidak dirancang; kode tamu dicocokkan polos | Tinggi | ST | R5-14, C-A12 |
| H-11 | Posting uang multi-dokumen tanpa transaksi atau outbox | Tinggi | ST (sama dengan L-16, AT-3) | R5-17 |
| H-12 | Proses: uji mengunci perilaku demo; klaim "backend tinggal disambungkan" tanpa kontrak; keputusan bisnis diambil *builder* | Tinggi | ST | R5-21, C-A13 |
| H-13 | `projects.timezone` tidak ada; tanggal BAST dan "hari ini" dalam UTC; keterlambatan harus dihitung dari `paid_at` | Sedang | ST (koreksi asumsi C-A08) | R5-15 |
| H-14 | Dedup anggota per nama **atau** nomor menggabungkan dua orang bernama sama | Sedang | ST | R5-16 |
| H-15 | Identitas lintas org (dua developer, pengelola pihak ketiga) | Sedang | ST | R5-18, E-13 |
| H-16 | Kewajiban PDP organisasional tanpa padanan data (DPIA, DPO, notifikasi, prosesor) | Sedang | ST | R5-19 |
| H-17 | Pasar, jasa, dan PPOB: PMSE, PMK 37/2025, refund/sengketa | Sedang | ST | R5-20 |

Dialihkan ke register lain: R5-04, R5-10, R5-13 → S-01; R5-06 → L-07. Ke-33 temuan C putaran 1 tetap berlaku sebagai rincian.

### 7.3 Batasan regulasi yang mengubah model data

Semua butir di bawah **perlu dikonfirmasi ke konsultan hukum/pajak**. Sumber sekunder ditandai.

| Batasan | Sumber | Perubahan model |
|---|---|---|
| Uang elektronik = nilai yang disetor lebih dulu; *closed loop* dengan float < Rp1 miliar dikecualikan dari izin, tetapi tetap wajib manajemen risiko | PBI 23/6/PBI/2021 Ps. 156, 158, 162 | Tanpa top-up/dompet. Lebih bayar = `household_credit_entries` (tidak bisa dipindah, bisa direfund) |
| Meneruskan dana ke penjual = aktivitas PJP | PBI 23/6/PBI/2021 Ps. 4(3)e, 11 | Pasar memakai *split settlement* PJP berizin; Estora tidak menampung dana penjual |
| QRIS: tidak ada biaya tambahan bagi konsumen | Halaman QRIS BI; berita (sekunder) | `fee_bearer` = merchant; MDR menjadi beban operator |
| PSU diserahkan ke pemda, bisa oleh perwakilan warga | UU 1/2011 Ps. 47; Permendagri 15/2026 (**sekunder, teks penuh tidak terunduh**) | `operator_terms` berjangka; serah terima saldo antar-operator |
| Rusun: PPPSRS dan badan pengelola; iuran lewat rapat | UU 20/2011; PP 13/2021; Permen PUPR 14/2021; Permen PKP 4/2025 | `estates.kind` = tapak/vertikal |
| PPN: iuran anggota PPPSRS bukan penyerahan jasa; jasa pengelola terutang PPN | ND-4/PJ/PJ.02/2025 (**sekunder**; analogi ke tapak = dugaan) | `estate_operators.tax_profile`; `tax_category` per baris; DPP nilai lain (PMK 131/2024) |
| CCTV di tempat umum: wajib papan informasi, tidak untuk identifikasi | UU 27/2022 Ps. 17 | `area_cameras.visibility` bawaan `staff_only`; `camera_access_logs` |
| Data anak: persetujuan wali terverifikasi; PP 33/2026 berlaku 16 Januari 2027 | UU 27/2022 Ps. 25; PP 33/2026 (**sekunder: Katadata**) | `persons.is_minor`, `guardian_person_ids`, `consent_records` append-only |
| Persetujuan terekam; DPIA; notifikasi 3×24 jam; perjanjian prosesor | UU 27/2022 Ps. 22, 34, 46, 51, 53 | `consent_records`, `processing_activities`, `vendor_processors`, `breach_incidents`, `data_subject_requests` |

### 7.4 Model inti dan siklus uang (R5 §2.2–2.6, diringkas)

```mermaid
erDiagram
  ESTATES ||--o{ OPERATOR_TERMS : "dikelola berjangka"
  ESTATE_OPERATORS ||--o{ OPERATOR_TERMS : "menjalankan"
  ESTATE_OPERATORS ||--o{ LEDGER_BOOKS : "memiliki buku"
  UNITS ||--o{ UNIT_HANDOVERS : "BAST"
  UNITS ||--o{ UNIT_OWNERSHIPS : "riwayat kepemilikan"
  UNIT_OWNERSHIPS ||--o{ HOUSEHOLDS : "satu aktif"
  HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : "anggota berjangka"
  PERSONS ||--o{ HOUSEHOLD_MEMBERS : "menjadi"
  PERSONS ||--o{ CONSENT_RECORDS : "persetujuan"
  PORTAL_USERS ||--o{ APP_DEVICES : "sesi perangkat"
  LEDGER_BOOKS ||--o{ BILL_RUNS : "penerbitan"
  BILL_RUNS ||--o{ RESIDENT_BILLS : "menerbitkan"
  HOUSEHOLDS ||--o{ RESIDENT_BILLS : "ditagih"
  RESIDENT_BILLS ||--o{ PAYMENT_INTENTS : "dibayar lewat"
  PAYMENT_INTENTS ||--o{ PAYMENTS : "menerima 0..n"
  PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : "dialokasikan"
  RESIDENT_BILLS ||--o{ PAYMENT_ALLOCATIONS : "menerima"
  PAYMENTS ||--o{ HOUSEHOLD_CREDIT_ENTRIES : "lebih bayar"
  PAYMENTS ||--o{ REFUNDS : "dikembalikan"
  LEDGER_BOOKS ||--o{ ESTATE_LEDGER_ENTRIES : "jurnal"
```

```mermaid
stateDiagram-v2
  [*] --> Diterima: payments.insert (unik provider + provider_txn_id)
  Diterima --> Teralokasi: alokasi ke tagihan terbuka (aturan D-05)
  Diterima --> MenjadiKredit: tidak ada tagihan terbuka / lebih bayar
  Teralokasi --> MenjadiKredit: sisa setelah alokasi
  MenjadiKredit --> Teralokasi: kredit dipakai tagihan berikutnya
  Teralokasi --> RefundDiminta: tagihan dibatalkan / sengketa
  MenjadiKredit --> RefundDiminta: warga minta refund
  RefundDiminta --> RefundDiproses: disetujui (maker-checker)
  RefundDiproses --> Direfund: transfer berhasil
  RefundDiproses --> MenjadiKredit: rekening salah
  Diterima --> Dibalik: reversal bank / chargeback
  Teralokasi --> Dibalik: alokasi dibalik, tagihan terbuka lagi
```

Untuk intent: niat bayar yang `Kedaluwarsa`/`Dibatalkan` tetap bisa berakhir `Berhasil` (`late=true`). Diagram rumah tangga, tagihan, dan tamu ada di R5 §2.6.

### 7.5 Yang wajib ada di spek sebelum membangun

**Prasyarat dari sistem eksisting** (R5 §6.0):
- S-01 selesai.
- L-07: BAST atomik dengan indeks unik parsial `state=issued`, `cancel()` dengan CAS, dan event lewat outbox.
- E-01: nomor berindeks unik, termasuk seri baru tagihan/kuitansi IPL dan refund.
- `TenantRepo`/`scoped(db, org)`.
- Konvensi waktu + `estates.timezone`.
- Replica set (transaksi untuk posting uang) atau outbox + konsumen idempoten.

**Kartu desain data per fitur** (R5 §5.2). Setiap kartu menjawab:
1. Pemilik data dan pengendali PDP, dasar pemrosesan, kelas PII, retensi.
2. Lingkup org/estate/household dan matriks izin.
3. Mesin status, penulis tunggal, prasyarat CAS.
4. Kunci bisnis, indeks unik, kunci idempotensi.
5. Uang: `book_id`, jurnal per peristiwa, pajak per baris, refund/reversal.
6. Jalur tidak bahagia (dari tabel N-01..N-26 di R5 §3).
7. Status konfirmasi hukum/pajak.

**Invarian minimum** (R5 I-01..I-17, diringkas): ≤1 kepemilikan/household/hunian aktif per unit (indeks unik parsial); untuk setiap `payments` bruto = alokasi + kredit + refund; kredit ≥0 dan hanya di buku dan household yang sama; jurnal kawasan seimbang, `source_event` unik per buku, koreksi hanya lewat pembalikan; ≤1 intent terbuka per target dengan nominal dari server; `payments` unik per `(provider, provider_txn_id)`; tanpa PIN/OTP/kode polos; `due_date` dalam zona estate; ≤1 SOS aktif per household; setiap transisi punya riwayat beraktor.

**Kriteria penerimaan wajib** (R5 §5.3): webhook 3× + polling menghasilkan tepat 1 pembayaran, 1 kuitansi, dan 1 jurnal; uang untuk intent kedaluwarsa atau tagihan lunas diterima menjadi kredit; balapan VA + QRIS: kredit + alokasi = uang masuk; `handover.cancelled` mencabut semua undangan tamu dalam satu peristiwa; anggota dicabut langsung ditolak walau tokennya belum kedaluwarsa; BOLA antar-household = 404 (diturunkan dari OpenAPI); dua `accept` SOS paralel menghasilkan satu 200 dan satu 409.

**Pendekatan:** *schema-first* (katalog → `$jsonSchema` `strict` untuk koleksi baru); OpenAPI sebagai kontrak dengan uji kontrak dua arah; karantina `frontend/src/prototype/services/**` dari kode produksi.

---

## 8. Peta jalan terpadu

### 8.1 Prinsip dan dependensi

- **Amati dulu, perbaiki data, baru tegakkan.** Setiap indeks unik atau validator didahului laporan pelanggaran dan perbaikan data yang disetujui finance. Koreksi historis dibukukan sebagai jurnal koreksi di periode berjalan (KP-03).
- **CAS, `Idempotency-Key`, klaim atomik, dan indeks unik tidak butuh replica set.** Semuanya bisa dikerjakan sekarang.
- **Transaksi multi-dokumen, *retryable writes*, *change streams*, dan PITR butuh replica set (T0).** P1-C dan P2-B bergantung pada T0.
- **Sebelum indeks unik `source_event`:** jurnal ganda dibalik, bukan dihapus.
- **Sebelum indeks unik nomor dokumen:** nomor kembar diselesaikan menurut KP-04.
- **Sebelum validator:** laporan dokumen yang melanggar dibuat lebih dulu.

```mermaid
flowchart LR
  S["P0 keamanan<br/>A-E"] --> CI["P1-A CI: uji lintas tenant<br/>+ uji paralel"]
  REK["P0-L rekonsiliasi diperluas"] --> REP["Perbaikan data<br/>(balik jurnal ganda, nomor, pajak)"]
  REP --> IDX["Indeks unik<br/>(P0-F, P0-J)"]
  CAS["P0-F CAS + Idempotency-Key"] --> IDX
  T0["T0 replica set + auth + oplog"] --> TX["P1-C transaksi + outbox"]
  IDX --> AGG["P2-A agregat Sale<br/>+ penulis tunggal"]
  TX --> AGG
  TX --> AUD["P2-B audit dari change streams"]
```

### 8.2 P0: kerjakan sekarang (≤2 minggu; butir keamanan ≤1 minggu)

| ID | Tindakan | Temuan | Asal putaran 1 | Perbaikan data | Verifikasi |
|---|---|---|---|---|---|
| P0-A | OTP portal: hapus nilai bawaan dan tolak OTP master di produksi; tolak kode kosong/pendek; `secrets` + hash; batas percobaan + kunci sementara; rate limit; `dev_code` hanya bila `ENV≠production`; lookup ber-`org_id`; email lowercase | S-01, E-13 | P0-1 | `portal_users` salah org/`customer_id`; lowercase email | Probe R3 (`sec-tools`) dibalik: kode master → 400; percobaan ke-N → 429; tanpa `dev_code` di produksi |
| P0-B | Rotasi semua kredensial bawaan dan demo; `SEED_DEMO_USERS=false` di compose; hapus fallback literal; hentikan reset sandi tiap startup; aplikasi menolak start bila rahasia kosong atau bernilai contoh | S-08 | — | Nonaktifkan akun demo di instance produksi | T02 dibalik (login sandi bawaan → 401); startup gagal bila env kosong |
| P0-C | Larang pemberian/perubahan `super_admin` lewat API tenant; filter `org_id` di `update_user` dan semua handler deal by-id; penahan sementara S-03: hanya peran platform yang boleh mengubah matriks/peran | S-02, S-05, S-03 (sementara) | P1-9 (sebagian ditarik) | Audit `users.role=super_admin` dan perubahan `permission_settings`/`roles` | Uji 2 tenant: semua probe lintas tenant → 404/403 |
| P0-D | Backup/restore/impor: hanya koleksi tenant; kecualikan `audit_logs`, `journal_entries`, `accounting_periods`, `counters`, dan koleksi global; buang `password_hash` | S-04, R1-05 | — | Periksa `permission_settings` dan dokumen yang `org_id`-nya berubah sejak restore | Restore arsip org A ke org B tidak mengubah dokumen B lain; jurnal tetap |
| P0-E | Redaksi OTP dari `messages`; scope `/wa/messages` | S-06 | — | Redaksi OTP lama di `messages` | Pemegang `inbox:view` tidak melihat kode |
| P0-F | Uang ganda: CAS (filter status asal) di approve/pay AP, komisi (hanya dari `pending`), fee, BF, booking, sweeper; klaim atomik `dispatch_pending`; `Idempotency-Key` di semua POST uang (memakai pola `offline_intake`); kunci jurnal deterministik (`mfee.pay:<fee>:<n>`); `amount: 0` ditolak; indeks unik `journal_entries(org_id, source_event)` setelah perbaikan | L-01, L-11, E-02, E-12, E-17 (bagian), E-34 | P0-4, P0-8, P1-10 | Cari dan **balik** jurnal `source_event` kembar; cocokkan AP/komisi/fee vs `payments_out` (KP-12) | `asyncio.gather` 5–10× pada setiap endpoint uang → tepat 1 efek; R4 1a–1n diulang |
| P0-G | Penjaga status induk: `recognize_revenue` hanya untuk deal aktif + handover `issued` milik deal itu + kebijakan bayar, dengan tanggal = tanggal BAST; `legal_advance` menolak kontrak/deal batal; `_allocate`/`apply_receipt` menolak item atau deal batal; `/ar/{deal}/schedule` diberi penjaga yang sama dengan `payment_scheme_engine` | L-02, L-03, L-08 | P0-11 (diperluas) | Daftar revrec pada deal batal atau tanpa handover; tonggak legal setelah batal; alokasi ke item batal → jurnal koreksi | Uji: setiap perintah pada deal batal → 409 |
| P0-H | Jalur legal: endpoint lama dialihkan ke `contracts_engine` atau 410; pembatalan ditolak bila salah satu sumber menunjukkan AJB/BAST; filter gerbang `state == "issued"` dan cocok dengan deal; **penahan sementara KPR**: pembatalan kontrak dengan akad/pencairan ditolak dan dialihkan ke proses manual | E-06, E-09, L-07 (gerbang), L-04 (sementara) | P0-2 | Salin `deals.ppjb/ajb` ke kontrak; tinjau unit `available` yang ber-AJB | R4-33/34 dibalik; pembatalan ber-KPR → 409 |
| P0-I | Pajak dan denda: hentikan `tax_records.delete_many`; mesin status pajak (sebaiknya langsung model `tax_events`); pisahkan denda dari revrec; pembayaran denda ke 1-1300; cek 1-1300 di `reconcile` | E-04, E-03 | P0-5, P0-6 | Rekonsiliasi `tax_records` ↔ jurnal pajak; jurnal koreksi 1-1300/4-1100 | R4-20 dan 4c dibalik |
| P0-J | Nomor dokumen dan dokumen legal: validasi aturan penomoran; indeks unik semua nomor; purge tidak me-reset counter; perbaiki nama field luas di docgen | E-01, E-07 | P0-7, P0-3 | Selesaikan nomor kembar (KP-04); terbitkan ulang SPR/SPKT (KP-05) | Indeks terbentuk tanpa galat; dokumen menampilkan luas |
| P0-K | `force_delete` diganti reversal dan cek pengikatan unit; pengingat WA berhenti untuk AR batal; filter `receipts` positif; kunci periode memakai `period_of` | E-16, L-06, E-18, E-19, E-05 | P0-9, P0-10, P0-12 | Cari yatim dari force delete lama; backfill `receipts.status/direction` | R4-35 dibalik (0 perubahan di periode tertutup) |
| P0-L | Perluas `finance_audit.reconcile`: AR terbayar vs Σ kuitansi; AP/komisi/fee vs `payments_out`; 1-1300; pajak vs `tax_records`; `source_event` kembar; titipan pada deal batal/kedaluwarsa; alur macet. Jalankan harian dengan tugas ke finance | L-18 | — | Jalankan pertama kali untuk **mengukur kerusakan produksi** sebelum P0-F/G/I | Pemeriksaan `final_detect.py` (R4) jadi uji; semua jenis kerusakan R4 tertangkap |

**T0 platform** (paralel dengan P0, 1–2 minggu; L-17):
1. Backup penuh dan uji restore.
2. `mongod --replSet rs0` satu anggota, lalu `rs.initiate()` dan `MONGO_URL …?replicaSet=rs0`.
3. Auth Mongo dengan user aplikasi berhak terbatas.
4. Log ke stdout.
5. `mongodump --oplog` dengan retensi berjenjang.
6. Scheduler hanya di satu proses atau dengan kunci pemimpin di Mongo.
7. ADR pertama: replica set, tenancy, *reversal-only*, tanggal bisnis, butir pajak.

Gerbang keluar: transaksi uji lulus di staging dan restore PITR teruji.

### 8.3 P1: sprint berikutnya (≤1 bulan)

| ID | Tindakan | Temuan | Asal putaran 1 |
|---|---|---|---|
| P1-A | CI minimal: uji lintas tenant dari probe R3 (dibalik), uji paralel `asyncio.gather` untuk endpoint uang, injeksi kegagalan per langkah, round-trip ekspor-impor, secret scanning | L-31, AP-1, AP-4 | (baru) |
| P1-B | `release_unit(sale_id)` tunggal dengan CAS kepemilikan, dipakai `deal_cancel`, sweeper, pembatalan, force delete, dan purge; indeks unik parsial `deals(org_id, unit_id)` untuk status aktif; status kedaluwarsa sesuai KP-07 + tugas otomatis untuk titipan BF | L-05, L-12, E-10, E-08 | P1-3 (diperluas) |
| P1-C | Transaksi (setelah T0) untuk kuitansi+alokasi+liabilitas+outbox, AP approve/pay, pembatalan, revrec, replace AR, konversi; sebelum itu: urutan tulis aman + status langkah | L-16, L-09, E-17 | P1-2 |
| P1-D | Pembatalan: validasi ulang + CAS saat `decide`; handler `cancellation.approved` untuk KPR, komisi (clawback), fee, BF, pajak; dana bank dipisah; aturan potongan/tenggat sesuai KP-19/20/22 | L-04, L-09, L-10, L-11 | — |
| P1-E | Tanggal bisnis: `value_date` wajib di kuitansi/pembayaran/mutasi; `doc_date` untuk nomor; `period` disimpan saat tulis; jatuh tempo lokal; backfill menurut KP-14 | L-13, E-05, E-33 | P1-1 |
| P1-F | Keamanan lanjutan: matriks RBAC per org; otorisasi berkas + MIME + CSP; proyeksi PII + transisi KYC; void/reversal + audit append-only; `token_version` + lockout + sandi ≥12 karakter; webhook *fail-closed* + netralisasi formula | S-03, S-07, S-09, S-10, S-11, S-12 | — |
| P1-G | Impor: fingerprint mutasi bank memakai nomor urut baris/saldo berjalan; `version`/If-Match pada impor master; dry-run memeriksa duplikat intra-batch; validasi domain (batas nominal, retensi ≤100%, harga ≥0, NFKC); `amount` eksplisit | L-15, L-20, L-23, L-24, E-35 | P1-8 |
| P1-H | Dispatcher: `event_consumptions(event_id, handler)`; kegagalan handler menjadi tugas; pengingat WA *claim-before-send*; indeks unik `conversations(org_id, channel, phone)` | L-21, L-25 | — |
| P1-I | Indeks wajib dari registri tunggal; readiness merah bila indeks absen | L-26, E-32 | P2-4 (dimajukan) |
| P1-J | Lanjutan P1 putaran 1: P1-4 (pintu lead), P1-5, P1-6, P1-7, P1-11..P1-15 | E-14, E-15, E-20..E-22, E-26..E-29, E-31, E-36, E-37 | P1-4..P1-15 |
| P1-K | Retensi: purge hanya mode `setup`; arsip sesuai KP-15 | L-19, E-30 | — |
| P1-L | Pajak per *tax point* dan NSFP dari Coretax (setelah konsultan pajak, KP-16) | L-14 | — |

### 8.4 P2: penguatan struktural (≤1 kuartal)

| ID | Tindakan | Temuan | Asal |
|---|---|---|---|
| P2-A | Agregat `Sale` sebagai satu-satunya penulis status penjualan; unit, lead, dan portal menjadi proyeksi; uji AST "penulis tunggal"; rekonsiliasi INV-01..INV-21 harian | AD-2, L-02..L-09, L-27 | P2-3, R2 §7 |
| P2-B | Audit dari *change streams* ke koleksi append-only; hash berantai jurnal; arsip bulanan WORM ≥10 tahun | S-10, L-19, L-22 | R1 T5 |
| P2-C | Model `*Doc` + `$jsonSchema` (inti `warn` → `error`); kosakata dari kamus; katalog skema yang menurunkan REF_MAP/DENORM_MAP/purge/PII | AD-1, E-xx AM-1/2/7 | P2-1, P2-2, P2-5 |
| P2-D | `TenantRepo` + uji AST (router dilarang mengimpor `db`) | AD-5, S-05 | P1-9, R3 P2 |
| P2-E | Pemisahan kunci dan rotasi; masking AI berbasis katalog; enkripsi field; erasure; DPIA/ROPA/DPO | S-13, S-14, S-15 | R3 P2 |
| P2-F | Hardening Rendah: regex, CORS, CSP/HSTS, SSRF, hash token `doc_share` | S-16..S-18 | R3 P3 |
| P2-G | Lanjutan P2 putaran 1: P2-6, P2-7, P2-8; ADR tenancy (KP-01) | L-30, E-38..E-50 | P2-6..P2-8 |

**Prototipe:** bangun MVP hanya setelah P0-A, P0-J, P1-B, P1-E, T0/P1-C, dan keputusan KP-26..KP-30, KP-34, serta KP-40 (DPIA) selesai (R5 §6.5).

### 8.5 Apa yang diubah putaran 2 terhadap peta jalan putaran 1

1. **Keamanan naik ke depan.** Putaran 1 hanya punya P0-1 untuk keamanan. Kini P0-A..P0-E menjadi pekerjaan pertama karena terbukti dinamis dan bisa dieksploitasi tanpa akses khusus (S-01) atau dengan akses owner (S-02..S-04).
2. **P0 baru:**
   - P0-F memperluas P0-4/P0-8 menjadi semua transisi uang + `Idempotency-Key`.
   - P0-G memperluas P0-11.
   - P0-H menambah penahan KPR.
   - P0-L menambah deteksi kerusakan.
3. **P0-7 (E-01)** tetap P0, tetapi alasannya bergeser dari konkurensi ke konfigurasi dan constraint.
4. **Platform (replica set)** dimajukan menjadi T0, paralel dengan P0. Dalam putaran 1 transaksi diasumsikan bagian P0-4/P1-2, padahal tidak mungkin di standalone (DE R4).
5. **P1-9 (`scoped`)** sebagian ditarik ke P0-C, yaitu handler by-id yang terbukti. Sisanya menjadi P2-D, atau P0 bila KP-01 = multi-org per DB.
6. **P1-8 (E-23)** disempitkan ke jalur "Semua Data"; jalur master cukup memperbaiki label.
7. **P0-5/P0-6** sebaiknya langsung memakai model `tax_events`/`value_date` (R1) agar tidak dibangun dua kali. Namun berhenti menghapus `tax_records` tidak boleh menunggu itu.

### 8.6 Cara memverifikasi setiap langkah

- **Konkurensi:** `asyncio.gather` 5–10 permintaan identik ke setiap endpoint uang dan transisi status. Harapan: tepat 1 efek (1 kuitansi, 1 jurnal, 1 `payments_out`), sisanya 409 atau respons idempoten yang sama. Alat: `nonhappy-tools` R4.
- **Injeksi kegagalan:** gagal di setiap langkah alur multi-dokumen. Harapan: tidak ada setengah data, atau ada status langkah yang bisa dilanjutkan.
- **Lintas tenant:** setiap probe T-xx R3 (`sec-tools/dyn_probe*.py`) menjadi pytest dengan ekspektasi terbalik (403/404/429), lalu dibangkitkan otomatis untuk setiap route ber-path-param.
- **Rekonsiliasi:** cek `final_detect.py` dijadwalkan harian. Target: 0 temuan baru setelah perbaikan data; setiap angka merah menjadi tugas finance.
- **Round-trip:** ekspor → impor tanpa edit di semua jalur menghasilkan 0 perubahan field dan 0 label "update".
- **Gerbang struktural:** readiness merah bila indeks wajib absen; validator `warn` → `dq_findings` → `error` setelah 2 minggu tanpa pelanggaran; uji AST penulis tunggal dan larangan `db` di router.

---

## 9. Keputusan pemilik

★ = rekomendasi. **[HK]** = perlu dikonfirmasi ke konsultan hukum. **[PJ]** = perlu dikonfirmasi ke konsultan pajak/akuntan.

| ID | Keputusan | Rekomendasi ★ | Alasan | Asal |
|---|---|---|---|---|
| KP-01 | Model tenancy produksi | ★ DB per developer sebagai model resmi, `org_id` tetap wajib dan teruji. Bila multi-org per DB direncanakan, P2-D dan S-03 penuh naik ke P0 | Kode mendukung multi-org; deploy per domain; severity S-02..S-05 bergantung padanya | K-09, K-R1-1, R3 §0.4 |
| KP-02 | Pindah ke replica set | ★ Ya, satu anggota sekarang; tiga anggota saat ≥2 developer aktif | Transaksi, *retryable writes*, dan *change streams* mustahil di standalone | K-R1-2 |
| KP-03 | Koreksi historis GL (jurnal ganda, denda, pajak, force delete) | ★ Jurnal koreksi di periode berjalan + catatan **[PJ]** | Periode tertutup tidak dibuka ulang; jejak tetap utuh | K-11 |
| KP-04 | Nomor dokumen kembar yang sudah terbit | ★ Nomor baru untuk dokumen yang lebih akhir + catatan audit | Syarat indeks unik | K-03 |
| KP-05 | SPR/SPKT tercetak dengan luas "belum ditetapkan" | ★ Terbitkan ulang yang belum ditandatangani + addendum untuk yang sudah **[HK]** | Dokumen yang diteken pembeli salah | K-01 |
| KP-06 | Jalur legal lama | ★ Migrasi ke kontrak + alihkan endpoint | Menutup E-06 dan 4 definisi gerbang | K-02 |
| KP-07 | Reservasi kedaluwarsa | ★ `cancelled` + `cancel_reason="expired"`, dan titipan BF otomatis menjadi tugas refund/konversi | Lebih sedikit nilai enum; L-12 | K-04, R4-21 |
| KP-08 | Status KYC awal | ★ `draft` | Konsisten dengan kamus | K-05 |
| KP-09 | Kredit sales setelah re-assign lead | ★ Dibagi menurut aturan tertulis (`closed_by` terpisah) | Komisi dapat diaudit | K-06 |
| KP-10 | `force_delete` | ★ Hanya untuk data tanpa transaksi; selebihnya batal/reversal | S-10, E-16, retensi | K-07, R3-10 |
| KP-11 | Refund BF dicatat di mana | ★ `payments_out` | Memisahkan arah uang (E-18) | K-08 |
| KP-12 | Fee/komisi ganda yang sudah dibayar | ★ Potong dari fee berikutnya | Paling sedikit gesekan; perlu data P0-L dulu | K-12 |
| KP-13 | Zona waktu bisnis | ★ Per org/estate, bawaan `Asia/Jakarta`; field baru (bukan `projects.timezone`, yang belum ada) | Proyek di WITA/WIT; R5-15 | K-10, R5-15 |
| KP-14 | `value_date` kuitansi lama | ★ Tanggal transfer dari bukti/mutasi bila ada; selain itu `created_at` WIB + penanda sumber | Cut-off tanpa mengarang data | K-R1-3 |
| KP-15 | Retensi dan purge | ★ Purge hanya sebelum go-live (mode `setup`); setelah itu arsip ≥10 tahun **[HK][PJ]** | UU KUP Ps. 28(11); UU 8/1997 | K-R1-4 |
| KP-16 | Butir pajak dan nomor faktur | ★ Per penerimaan (`tax_events`); NSFP diisi dari Coretax **[PJ]** | Faktur uang muka/PPh final per penerimaan; PER-11/PJ/2025 | K-R1-5 |
| KP-17 | Aturan pembulatan | ★ Half-up ke rupiah untuk turunan pajak/proporsi **[PJ]** | Selisih Rp1 dengan faktur | K-R1-6 |
| KP-18 | Pemegang hak veto struktural | ★ Satu peran "penjaga data" (manusia/konsultan) yang menyetujui ADR dan perubahan skema inti | AP-1: tidak ada peninjau struktural | K-R1-7 |
| KP-19 | Aturan pembatalan (potongan, fase, pihak lalai, 30 hari, denda 1‰/hari, "menunggu jual ulang") | ★ Jadikan PP 12/2021 Ps. 22H/22L sebagai kebijakan bawaan berversi; hentikan bawaan "menunggu jual ulang" **[HK]** | Default 35/50% dari uang diterima berbeda dari PP | R2-04 |
| KP-20 | Prasyarat PPJB tingkat proyek (22I) dan batas 80% dana | ★ Modelkan `ProjectPermit` + laporan keterbangunan kawasan; satu gerbang **[HK]** | 4 definisi gerbang hari ini | R2-15 |
| KP-21 | Kebijakan pengakuan pendapatan | ★ *Point in time* pada BAST (pengalihan pengendalian) dengan tanggal BAST; denda ke pendapatan lain-lain **[PJ]** (akuntan publik) | PSAK 72; L-02, E-03 | R1 #16, R2 INV-08 |
| KP-22 | Pembatalan setelah akad KPR | ★ Hanya lewat langkah penyelesaian bank (pelunasan/roya); dana bank dipisah dari uang pembeli **[HK]** | L-04 | R2-03 |
| KP-23 | Kredensial di riwayat git | ★ Rotasi wajib (itulah perbaikannya). Penulisan ulang riwayat opsional | Riwayat sudah tersebar ke klon | R3-08 |
| KP-24 | Menyimpan iDeb SLIK di CRM | ★ Simpan hanya bila dasar persetujuan jelas; akses terbatas **[HK]** | POJK SLIK | R3 §5 |
| KP-25 | AI dengan data pribadi (transfer lintas negara, consent staf) | ★ Masking berbasis katalog + perjanjian pemrosesan **[HK]** | UU PDP Ps. 56 | R3-14 |
| KP-26 | Operator dan pemilik dana IPL | ★ Buku terpisah (`ledger_books`) apa pun operatornya; developer boleh menjadi operator sementara; rekening atas nama operator **[HK][PJ]** | Dana warga ≠ pendapatan developer; operator berganti | D-01, K-P1 |
| KP-27 | Identitas login | ★ Desain: global per nomor + keanggotaan per org. MVP boleh per org asal aktivasi hanya lewat undangan | Cegah enumerasi lintas tenant | D-02, K-P2 |
| KP-28 | Siapa boleh masuk; siapa pembayar IPL | ★ Pemilik, anggota dewasa, penyewa utama; anak dan ART tanpa akun; `bill_to` = pemilik bawaan **[HK]** | UU PDP Ps. 25; PP 33/2026 | D-03, K-P2 |
| KP-29 | Jalur bayar MVP | ★ Unggah bukti + pencocokan mutasi dulu, lalu PJP berizin (VA berjumlah tetap + QRIS dinamis, SNAP) | Izin ada di penyedia | D-04, K-P3 |
| KP-30 | Urutan alokasi bayar sebagian | ★ Tagihan tertua dulu; pokok sebelum denda; dicantumkan di tata tertib | Ramah konsumen | D-05 |
| KP-31 | Lebih bayar | ★ Kredit household otomatis, bisa direfund, tidak untuk pasar/PPOB | Menghindari unsur uang elektronik **[HK]** | D-06 |
| KP-32 | Awal IPL; unit belum dihuni; BAST batal | ★ Bulan berikutnya setelah BAST lokal; stok belum terjual dibayar developer; BAST batal → void bila belum dihuni | Dasar tagihan kontraktual | D-07, K-P5 |
| KP-33 | Tunggakan saat jual-kembali/waris; garansi | ★ Tunggakan tetap pada `bill_to` lama; surat bebas tunggakan sebelum AJB; garansi mengikuti unit **[HK]** | Utang bersifat personal | D-08, K-P10 |
| KP-34 | CCTV dan retensi data keamanan | ★ Tanpa CCTV di MVP; kelak hanya satpam/pengelola dengan log akses; retensi per koleksi menurut usulan R5 §7 **[HK]** | UU PDP Ps. 16, 17, 34 | D-09, K-P7 |
| KP-35 | Batas kawasan | ★ Entitas `estates` (bawaan = satu proyek) + `cluster_ids` opsional | Operator dan tarif bisa per cluster | D-10, K-P4 |
| KP-36 | Perutean tiket | ★ `complaints` diperluas (`responsible`, `estate_id`) + `warranty_claims` | Hindari kosakata ketiga | D-11, K-P6 |
| KP-37 | Pasar, PPOB, poin, dompet | ★ Tidak di MVP; P2 lewat *split settlement* PJP; tanpa dompet; poin tidak bisa diuangkan **[HK][PJ]** | PBI 23/6/2021; PMK 37/2025 | D-12, K-P8 |
| KP-38 | Satpam alih daya | ★ `users` + `vendor_party_id`, akses hanya saat shift, perjanjian prosesor | UU PDP Ps. 51 | D-13 |
| KP-39 | Polling/iuran | ★ Konsultatif di aplikasi; keputusan berlaku lewat notulen yang diunggah **[HK]** | Iuran tapak = musyawarah; rusun = rapat PPPSRS | D-14 |
| KP-40 | DPIA dan DPO | ★ DPIA sebelum go-live fitur keamanan/tagihan; tunjuk DPO **[HK]** | UU PDP Ps. 34, 53; PP 33/2026 | D-15 |
| KP-41 | Mitra mandiri | ★ Boleh daftar sendiri dengan `pending_review`; kunci unik telepon E.164 + NIK terenkripsi; poin tidak bisa diuangkan (lihat KP-37) | Dedup identitas; S-15 | K-P9 |

---

## 10. Lampiran

### 10.1 Register sistem eksisting (L-xx) dan rujukan silang

| ID | Judul | Sev | Verifikasi | ID asal | Langkah |
|---|---|---|---|---|---|
| L-01 | Uang keluar/masuk ganda karena klik ganda, retry, atau paralel: tanpa `Idempotency-Key`, transisi uang tanpa CAS, akumulator ditulis ulang | **Kritis** | **TK** `finance_ap.py:33-42,81-91`; `finance_commission.py:62-75`; `marketing_fee.py:191,203`; tidak ada `Idempotency-Key` di kode non-uji. **DE** R4 1a–1n | R4-01, R4-02, R4-03, R4-06, R4-08, R4-23, R1-11 | P0-F |
| L-02 | Pengakuan pendapatan tanpa penjaga: deal batal, tanpa handover, tanpa pelunasan; tanggal = saat klik; unit diupdate tanpa org; non-atomik | **Kritis** | **TK** `routers/ar_router.py:222-230`; `finance_engine.py:741-775` | R2-01, R1-12 | P0-G |
| L-03 | `legal_advance` tidak memeriksa status kontrak/deal; AJB menimpa `sold_by_deal` tanpa CAS, meng-emit `deal.sold`, dan memicu fee mitra | **Kritis** | **TK** `contracts_engine.py:630-664,709-722` | R2-02 | P0-G |
| L-04 | Pembatalan tidak mengenal KPR: `received` dari saldo liabilitas campuran; `financing_apps` tidak ditutup | **Kritis** (dampak **DG**) | **TK** `cancellation_engine.py:107-111`; tidak ada referensi KPR/financing di modul. Nominal refund yang memasukkan uang bank: DG | R2-03 | P0-H (sementara), P1-D |
| L-05 | Unit bisa memiliki >1 deal aktif: booking tanpa CAS, sweeper by-id, re-reserve, batas per lead dihitung sebelum insert | Tinggi | **TK** `deals_router.py:404-436`; `engine_sweepers.py:13-26`. **DE** R4-22, R4-09, R4-11 | R2-12, R2-13, R4-09, R4-11, R4-22 | P1-B |
| L-06 | Hapus paksa/master melepas unit milik deal lain dan menghapus deal yang punya jejak uang | Tinggi | **TK** `force_delete.py:108-116`; ST `master_delete.py` (R2) | R2-10, R2-11, R2-32 | P0-K |
| L-07 | BAST: tiga konsep; gerbang membaca filter salah; terbit tanpa pembeli; tanpa unik terbit; batal menebak status unit | Tinggi | **TK** `contracts_engine.py:404-406`; `handover_engine.py:310-313,402-406`; ST R2-06 | R2-05, R2-06, R2-26, R5-06 | P0-H, P1-B |
| L-08 | Pembayaran dan jadwal ke AR batal: `_allocate` tidak melewati item batal; `_recalc_invoice` menimpa status; jadwal tanpa penjaga | Tinggi | **TK** `finance_engine.py:423-499`; `routers/ar_router.py:164-180` | R2-07, R2-08 | P0-G |
| L-09 | Pembatalan tanpa validasi ulang/CAS saat `decide`, tanpa kaskade/kompensasi; jalan buntu untuk deal booked | Tinggi | ST (R2); **DE** R4-18 | R2-14, R2-19, R4-18 | P1-C, P1-D |
| L-10 | Aturan pembatalan dan prasyarat PPJB/AJB berbeda dari PP 12/2021 **[HK]** | Tinggi | **TK** `settings_store.py:220-230` (35/50%, `refund_requires_resale=True`) | R2-04, R2-15 | P1-D, KP-19/20 |
| L-11 | Komisi `paid` bisa di-approve ulang; tanpa `cancelled`/clawback; akrual ganda | Tinggi | **TK** `finance_commission.py:62-75`; DE R4-02 | R2-09 | P0-F, P1-D |
| L-12 | Titipan BF yatim saat reservasi kedaluwarsa; `pay` BF tanpa cek status deal; unik hanya di kode | Tinggi | **DE** R4-21, R4-08; ST R2-20 | R4-21, R2-20 | P1-B, KP-07 |
| L-13 | Tanggal bisnis tidak dimodelkan: kuitansi tanpa tanggal transaksi; nomor dari jam UTC; jatuh tempo dari tanggal dasar UTC | Tinggi | **TK** `models.py:373-383`; DE R4-31 | R1-01, R1-02, R4-31, R5-15 (bagian backend) | P1-E |
| L-14 | Pajak dicatat per deal, bukan per *tax point*; nomor faktur internal mirip NSFP **[PJ]** | Tinggi | ST (R1) | R1-04, R1-03 | P1-L |
| L-15 | Fingerprint impor mutasi bank membuang transfer sah identik; impor paralel → 500 | Tinggi | **TK** `bank_import.py:123-129` (tanpa nomor urut baris); **DE** R4-15 | R4-15 | P1-G |
| L-16 | Kegagalan di tengah alur meninggalkan setengah data (kuitansi, konversi, pembatalan) | Tinggi | **DE** R4-16, R4-17, R4-10 | R4-10, R4-16, R4-17 | P1-C |
| L-17 | Platform: Mongo standalone, tanpa auth, log dibuang, backup 14 hari tanpa `--oplog`; scheduler tanpa *leader lock* | Tinggi | **TK** `deploy/docker-compose.yml:5`; `deploy/compose.instance.yml:8`. **DE** R4 (transaksi ditolak di standalone) | R1-08, R4-41 | T0 |
| L-18 | Rekonsiliasi bawaan buta terhadap sebagian besar kerusakan (AR vs kuitansi, AP/komisi/fee vs uang keluar, `source_event` kembar) | Tinggi | **DE** R4-40 | R4-40 | P0-L |
| L-19 | Retensi: purge menghapus semua; backup 14 hari; tidak memenuhi kewajiban simpan 10 tahun **[HK][PJ]** | Tinggi | ST (R1) | R1-06 | P1-K, KP-15 |
| L-20 | Re-impor ekspor basi menimpa revisi yang lebih baru tanpa peringatan | Tinggi | **DE** R4-36 | R4-36 | P1-G |
| L-21 | Dispatcher: retry per event menjalankan ulang handler yang sudah sukses; kegagalan senyap | Sedang | DE R4-19; ST R1-09 | R1-09, R4-19 | P1-H |
| L-22 | Jurnal tanpa status/pembalik generik; migrasi menulis ulang baris | Sedang | ST (R2) | R2-24 | P2-B |
| L-23 | Validasi domain: nominal ekstrem/overflow, `amount: 0` membayar penuh, retensi >100%, skema 99% dinormalisasi diam-diam, harga negatif, digit full-width | Sedang | **TK** `marketing_fee.py:191`; DE R4 | R4-27, R4-28, R4-29, R4-31 (skema), R4-32, R4-37 | P0-F (`amount`), P1-G |
| L-24 | Impor dry-run ≠ commit (duplikat intra-batch → 500, sebagian tertulis) | Sedang | DE R4-38, R4-39 | R4-38, R4-39 | P1-G |
| L-25 | Pengingat WA ganda saat run bersamaan; percakapan ganda dari redelivery WA; retry capture ganda | Sedang | DE R4-24, R4-14, R4-25 | R4-14, R4-24, R4-25 | P1-H |
| L-26 | Kegagalan membuat indeks unik hanya di-log, sehingga constraint *drift* antar-instance tidak terlihat | Sedang | ST (R1) | R1-07 | P1-I |
| L-27 | `contracts.legal_stage` = tahap terakhir dicatat; makna `won` bertentangan; `booking → lost` dengan deal aktif | Sedang | ST (R2) | R2-17, R2-18 | P2-A |
| L-28 | PO dibatalkan walau ada GRN/bill; AP tanpa `rejected/void`; tautan PO-bill non-atomik | Sedang | ST (R2) | R2-25 | P2-A |
| L-29 | Konversi menggabungkan ke customer lewat NIK/telepon dan menimpa identitas | Sedang | **DG** (R2) | R2-28 | P1-J |
| L-30 | Dua model tenancy tanpa ADR | Sedang | ST (R1) | R1-14 | KP-01, P2-G |
| L-31 | Kontrak data hanya prosa (registri mencakup 20% koleksi); tanpa CI | Sedang | **TK** (`.github/` tidak ada); ST R1 | R1-10, R1-15 | P1-A |

**Rujukan silang lain:**
- S-xx → asal: lihat kolom "ID asal" di §5.2.
- H-xx → asal: lihat §7.2.
- Akar gabungan → asal: lihat §2.3.
- Keputusan → asal: lihat kolom "Asal" di §9.

### 10.2 Indeks balik: ID sumber → ID gabungan

- **R1:** 01, 02 → L-13 · 03, 04 → L-14 · 05 → S-04 · 06 → L-19 · 07 → L-26 · 08 → L-17 · 09 → L-21 · 10, 15 → L-31 · 11 → L-01 · 12 → L-02 · 13 → E-45 · 14 → L-30.
- **R2:** 01 → L-02 · 02 → L-03 · 03 → L-04 · 04, 15 → L-10 · 05, 06, 26 → L-07 · 07, 08 → L-08 · 09 → L-11 · 10, 11, 32 → L-06 · 12, 13 → L-05 · 14, 19 → L-09 · 16 → E-13 · 17, 18 → L-27 · 20 → L-12 · 21 → E-12 · 22 → E-28 · 23 → E-18 · 24 → L-22 · 25 → L-28 · 27 → E-41 · 28 → L-29 · 29 → E-27 · 30 → E-35 · 31 → S-05.
- **R3:** 01..18 → S-01..S-18 (urutan sama); 14 (artefak AI) dan 18 (activity) sebagian juga → S-05.
- **R4:** 01, 02, 03, 06, 08, 23 → L-01 · 04, 05 → E-17/L-01 · 07 → E-02 · 09, 11, 22 → L-05 · 10, 16, 17 → L-16 · 12 → E-14 · 13 → E-14/E-15 · 14, 24, 25 → L-25 · 15 → L-15 · 18 → L-09 · 19 → L-21 · 20 → E-04 · 21 → L-12 · 26 → E-05 · 27, 28, 29, 31, 32, 37 → L-23 · 30 → E-45 · 33 → E-06 · 34 → E-09 · 35 → E-16 · 36 → L-20 · 38, 39 → L-24 · 40 → L-18 · 41 → L-17 · D1 → E-01 (dipersempit) · D2 → §6.4 konflik 1 · D3 → E-23 (dipersempit).
- **R5:** 01 → H-01 · 02 → H-02 · 03 → H-03 · 05 → H-04 · 04, 10, 13 → S-01 · 06 → L-07 · 07 → H-05 · 08 → H-06 · 09 → H-07 · 11 → H-08 · 12 → H-09 · 14 → H-10 · 17 → H-11 · 21 → H-12 · 15 → H-13 (+L-13) · 16 → H-14 · 18 → H-15 · 19 → H-16 · 20 → H-17.

### 10.3 Sumber (gabungan dari R1–R5)

Rincian URL ada di masing-masing laporan: R1 §12, R2 §8, R3 §9, R5 §9. **Sumber sekunder** (berita/ulasan) ditandai dan **perlu dikonfirmasi** ke teks resmi.

**Regulasi Indonesia (primer):**
- PP 12/2021 (perubahan PP 14/2016), Ps. 22, 22A–22M: JDIH Kemenkeu; BPK
- UU 1/2011 PKP; UU 20/2011 Rusun; PP 13/2021; Permen PUPR 14/2021; Permen PKP 4/2025; Permendagri 18/2018
- UU 27/2022 PDP: wikisource, JDIH Komdigi, JDIH Kemenkeu
- UU KUP (UU 28/2007 s.t.d.t.d. UU HPP) Ps. 28(11); UU 8/1997 Dokumen Perusahaan
- PP 34/2016 (PPh final pengalihan tanah/bangunan); PMK 131/2024 (PPN 12% × 11/12); PMK 6/PMK.03/2021; PMK 37/2025; PER-11/PJ/2025 dan Coretaxpedia NSFP
- PBI 23/6/PBI/2021 (PJP; Ps. 2, 4, 11, 12, 156–162); PBI 22/23/PBI/2020; PADG 23/15/PADG/2021 (SNAP); halaman QRIS BI
- POJK 18/POJK.03/2017 jo. POJK 64/POJK.03/2020 jo. POJK 11/2024 (SLIK)
- UU 2/2017 Jasa Konstruksi
- DSAK IAI ED PSAK 72; IFRS 15; IFRIC agenda decision Maret 2018 (kontrak real estat)

**Sekunder, perlu dikonfirmasi:**
- PP 33/2026 (tanggal berlaku 16 Januari 2027, ketentuan data anak): Katadata, Veritask
- Permendagri 15/2026 (penyerahan PSU): hanya cuplikan mesin pencari; teks penuh tidak terunduh
- ND-4/PJ/PJ.02/2025 (PPN/PPh pengelolaan rusun): DDTC
- PPN IPL apartemen: Okezone, DDTC
- MDR QRIS tidak dibebankan ke konsumen: Liputan6
- Ulasan Hukumonline: pembatalan PPJB/DP, akta PPAT, Pasal 17 UU PDP (data visual), DPIA, uang elektronik, Pasal 56 (transfer lintas negara), iuran RT, jangka simpan dokumen perusahaan
- Ulasan DDTC tentang retensi 10 tahun, faktur uang muka, NSFP; IKPI tentang format NSFP
- Bisnis.com (PSAK 72 real estat, PwC); KPMG India (revenue real estate)
- Permen PUPR 11/PRT/M/2019: tidak berhasil diunduh; status keberlakuan perlu verifikasi
- Halaman DJP "faktur uang muka di Coretax": terindeks, tetapi 404 saat diperiksa

**Standar teknis:**
- MongoDB Manual: Transactions, Convert Standalone to Replica Set, Retryable Writes, Change Streams, Schema Validation/`$jsonSchema`/Validation Level, Partial Indexes, TTL Indexes, Model Monetary Data, Write Concern, mongodump, Collection-Level Access Control
- Idempotensi: IETF draft-ietf-httpapi-idempotency-key-header (draft, belum RFC); Stripe Idempotent Requests; Xendit (retry webhook)
- Pola: microservices.io Transactional Outbox dan Idempotent Consumer; Fowler (Optimistic Offline Lock, Event Sourcing, DDD Aggregate); PostgreSQL Constraints (aksi referensial)
- Buku besar: Modern Treasury (immutability, scaling); ERPNext Immutable Ledger; Square Books
- Keamanan: OWASP API Security Top 10 2023 (API1–API10); OWASP ASVS 4.0.3 (V2, V3, V4, V5, V6, V7, V8, V12, V14); OWASP Cheat Sheets (Multi-Tenant, Logging, Mass Assignment); OWASP WSTG-INPV-05.6; OWASP CSV Injection; NIST SP 800-63B; NIST SP 800-57 Pt.1 Rev.5
- Waktu dan mutu data: Jon Skeet "Storing UTC is not a silver bullet"; ISO 8601; Python `zoneinfo`, `decimal`, `round()`; UK Government Data Quality Framework; IBM data quality dimensions

### 10.4 Batasan audit putaran 2

- Baca-saja terhadap repo. Tidak ada DB produksi atau instance produksi yang diperiksa.
- Eksperimen R3/R4 dijalankan in-process pada DB uji dengan seed aplikasi. Angka rupiah di §6 berasal dari data eksperimen.
- Status hukum dan pajak tidak diputuskan di sini. Semua butir [HK]/[PJ] menunggu konsultan.
- Belum diuji, tetap dugaan:
  - nominal L-04,
  - L-29,
  - BAST ganda tanpa `client_ref` sama,
  - dampak `force_delete` atas unit milik deal lain,
  - apakah produksi memakai sandi atau OTP bawaan (S-08).
- Konsolidasi ini tidak menjalankan suite uji aplikasi dan tidak membuat atau menghapus DB.

### 10.5 Laporan rinci (relatif dari `docs/audit/`)

- R1, akar masalah dan standar (5-whys, angka kunci, matriks 19 baris, arsitektur target, migrasi T0–T5): [`skema-2026-12/round2/R1-akar-penyebab-standar.md`](skema-2026-12/round2/R1-akar-penyebab-standar.md)
- R2, relasi dan siklus hidup (ER aktual/ideal, mesin status, INV-01..21, PP 12/2021): [`skema-2026-12/round2/R2-relasi-siklus-hidup.md`](skema-2026-12/round2/R2-relasi-siklus-hidup.md)
- R3, keamanan data (18 temuan, probe dinamis T01–T28, inventaris PII): [`skema-2026-12/round2/R3-keamanan-data.md`](skema-2026-12/round2/R3-keamanan-data.md)
- R4, jalur tidak bahagia (43 eksperimen, FMEA R4-01..41, AK-1..5): [`skema-2026-12/round2/R4-non-happy-path.md`](skema-2026-12/round2/R4-non-happy-path.md)
- R5, prototipe ideal (regulasi, model, N-01..N-26, I-01..I-17, D-01..D-15): [`skema-2026-12/round2/R5-prototipe-ideal.md`](skema-2026-12/round2/R5-prototipe-ideal.md)
- Putaran 1: [`2026-12-12-audit-skema-data.md`](2026-12-12-audit-skema-data.md); rincian di [`skema-2026-12/A1-sales-crm.md`](skema-2026-12/A1-sales-crm.md), [`skema-2026-12/A2-keuangan-konstruksi.md`](skema-2026-12/A2-keuangan-konstruksi.md), [`skema-2026-12/B-profil-empiris.md`](skema-2026-12/B-profil-empiris.md), [`skema-2026-12/C-prototipe-penghuni.md`](skema-2026-12/C-prototipe-penghuni.md)
- Skrip uji dan probe (bila ikut disalin): `skema-2026-12/round2/tools/`, `sec-tools/`, `nonhappy-tools/`
