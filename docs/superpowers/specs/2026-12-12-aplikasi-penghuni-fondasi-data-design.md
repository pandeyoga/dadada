# Aplikasi penghuni: fondasi data, API, dan aturan pengembangan — desain

**Tanggal:** 2026-12-12

**Dasar:**
- R5 [`R5-prototipe-ideal.md`](../../audit/skema-2026-12/round2/R5-prototipe-ideal.md): model target (§2, §6), jalur tidak bahagia N-01..N-26, otorisasi (§4), invarian I-01..I-17, keputusan D-01..D-15.
- Audit konsolidasi [`2026-12-12-audit-skema-lanjutan.md`](../../audit/2026-12-12-audit-skema-lanjutan.md): akar AP/AD/AT, S-01..S-18, INV-01..21, langkah P0/P1/T0 (§8), KP-01..KP-41.
- R1 [`R1-akar-penyebab-standar.md`](../../audit/skema-2026-12/round2/R1-akar-penyebab-standar.md) §9–§10: arsitektur target, konvensi waktu dan uang, migrasi T0–T5.
- C [`C-prototipe-penghuni.md`](../../audit/skema-2026-12/C-prototipe-penghuni.md): pemetaan prototipe (§3.1) dan rancangan koleksi awal (§4).
- Spesifikasi prototipe [`2026-11-25-aplikasi-penghuni-prototype-design.md`](2026-11-25-aplikasi-penghuni-prototype-design.md).
- Keamanan P0 [`2026-12-12-keamanan-p0-design.md`](2026-12-12-keamanan-p0-design.md): OTP, kode login dari staf, `DEMO_MODE`.

**Status:** draf desain untuk ditinjau. Keputusan pemilik (§4.1) mengikat. Keputusan desain (§4.2) bisa dikoreksi pemilik.

**Singkatan path:** `B/` = `backend/`, `F/` = `frontend/src/`, `P/` = `frontend/src/prototype/`.

---

## 1. Maksud, tujuan, dan batas hasil

### 1.1 Maksud dan alasan

Prototipe aplikasi penghuni saat ini sepenuhnya berjalan di peramban. Semua data tersimpan di localStorage `rdg_proto_state` (`P/services/store.js`), dan klien yang menentukan kebenaran: `verifyOtp` menerima 6 digit apa pun, `confirmPayment` menandai lunas di klien, kode tamu dan PIN dibuat dengan `Math.random` (`P/services/api/security.js:49`, `:74`; juga `P/services/api/payments.js:32`), dan gerbang dibuka berdasarkan geofence di klien (`openGate`, `P/services/api/security.js:108-121`). Itu cukup untuk presentasi, tetapi tidak bisa dipakai warga sungguhan.

Audit juga menunjukkan bahwa masalah backend lama berasal dari **proses**, bukan dari bug satu per satu: 0 CI dan 0 ADR; 821 dari 854 penulisan memakai dict rakitan tangan; 348 tempat memakai `ORG_ID` bawaan; 88 handler by-id tidak memfilter org; `db` dipanggil langsung dari 119 router; CAS hanya ada pada 24 dari 187 transisi status; MongoDB berjalan tanpa replica set. Bila aplikasi penghuni dibangun dengan cara yang sama, semua masalah itu akan muncul lagi, kali ini ditambah uang IPL warga.

Desain ini menetapkan empat hal:
1. fondasi data yang wajib dipakai semua kode baru;
2. modul `estate` beserta API-nya;
3. penyambungan prototipe ke API dengan sakelar live/demo;
4. aturan dan gerbang otomatis supaya pengembangan berikutnya tetap aman.

### 1.2 Tujuan

| # | Tujuan | Bukti selesai |
|---|---|---|
| T1 | Warga sungguhan bisa: login dengan nomor HP; diundang ke rumah tangga; melihat dan membayar IPL lewat unggah bukti transfer; menerima kuitansi; membuat undangan tamu; mengirim SOS; membaca pengumuman; mengirim keluhan | Uji ujung-ke-ujung pada instance pilot (§12.3, F6) |
| T2 | Satpam bisa memverifikasi tamu, mencatat kejadian gerbang, serta menerima dan menutup SOS saat bertugas | Uji guard + uji konkurensi SOS |
| T3 | Pengelola bisa: menyiapkan kawasan; menerbitkan tagihan; memverifikasi bukti bayar; mengelola refund dan pengeluaran *maker-checker*; melihat buku kas yang diturunkan dari ledger | Rekonsiliasi I-07..I-10 nol temuan |
| T4 | Mode **Pembeli** dan **Mitra** di prototipe memakai data asli dari endpoint yang sudah ada | Peta fungsi §7.5–§7.6 lengkap |
| T5 | Semua kode baru memakai lapisan data `platform_data` (§5.3). Pelanggaran ditolak CI | Gerbang G1–G20 hijau |
| T6 | Pelanggaran legacy tidak bertambah (ratchet) | `quality/ratchet-baseline.json` hanya bisa turun |
| T7 | Presentasi demo tetap jalan pada host demo | Launcher `/app/demo` utuh di `demo.`/`trial.`/localhost |
| T8 | Instance yang menyalakan estate berjalan di atas replica set satu node, dengan backup `--oplog` yang teruji restore. Instance yang belum T0 tetap berjalan normal tanpa estate (DD-25) | Runbook §9 dijalankan per instance; restore diuji; uji legacy hijau di mongo standalone |

### 1.3 Bukan tujuan

- **Gateway pembayaran** (VA/QRIS/e-wallet): `payment_intents`, `payment_provider_events`, webhook PJP, rekonsiliasi settlement. Masuk P1 (R5 §6.5 langkah 4). Koleksi dan kontraknya tidak dibuat sekarang.
- **Tetap demo:** dompet/top-up (perlu izin uang elektronik BI), marketplace dan jasa (perlu PJP berlisensi untuk pemisahan dana), PPOB, poin, CCTV, kunci pintu, buka gerbang jarak jauh.
- **Perbaikan menyeluruh modul legacy.** Legacy hanya dijaga supaya tidak memburuk (ratchet), ditambah daftar tertutup perubahan di §5.4.
- **Peralihan kepemilikan otomatis** (jual kembali, waris) serta status `in_succession`/`pending_transfer`. Di MVP, peralihan dicatat manual oleh pengelola dengan bukti.
- **Ditunda ke P1 atau lebih:** denda dan *write-off*; tagihan air (demo); unit stok developer yang belum terjual; multi-org per instance; aplikasi native (tetap web/PWA); integrasi ke GL developer; penggantian `portal_users` dan `token_version` sesi staf (P1-F).

### 1.4 Anti-tujuan: tetap dianggap gagal meski "jalan"

Fitur yang berfungsi tetapi menghidupkan lagi salah satu kelas masalah di bawah ini dianggap **gagal**. CI menolaknya.

| Kelas masalah (audit) | Muncul lagi bila… | Ditutup oleh |
|---|---|---|
| Kebocoran lintas tenant/BOLA (88 handler by-id; S-01, S-05) | Ada query tanpa `org_id`/`estate_id`, atau id dari body menentukan scope | `TenantRepo` (§5.3), G1, G10, 404 untuk milik orang lain |
| Dict rakitan tangan (821/854), field liar | Dokumen ditulis tanpa model, atau body request di-`$set` mentah | `CollectionSpec` + `$jsonSchema` strict, G5, G8, `extra="forbid"` |
| Status ditulis di banyak tempat, CAS 24/187 | Field status di-`$set` di luar modul pemiliknya | `transitions.py`, G4 |
| Uang setengah tertulis (INV-xx) | Penulisan uang tanpa transaksi | `tx.py` *fail closed*, G9, uji injeksi kegagalan |
| Efek samping hilang atau ganda (`emit` tanpa outbox; dispatcher tanpa lease `B/engine.py:638-653`) | Ada WA/notifikasi/event di luar transaksi | `outbox.py` + `pd_event_consumptions` |
| Tanggal bisnis memakai UTC (`B/handover_engine.py:67-68`) | Ada `utcnow().date()`/`date.today()` di domain | `bizdate.py`, G11 |
| Rahasia bawaan dan `random` (S-01, S-08; `B/notifications.py:44-45`) | Ada nilai bawaan rahasia, atau `random`/`Math.random` untuk kode | G6, G7, G12 |
| Indeks gagal diam-diam (`B/indexes.py` hanya mencatat log) | Indeks unik bisnis hilang tanpa ada yang tahu | Registry + `/api/estate/ready` merah → tulis estate 503 (DD-26) |
| Modul baru merusak modul lama | Estate membuat legacy gagal start, gagal healthcheck, menghentikan rollout, atau mengubah jalur BAST | DD-25: estate opsional per instance; hook legacy tidak pernah melempar galat; uji legacy di mongo standalone (§10.6) |
| Data estate tertimpa/terhapus alat data legacy | Backup/restore/impor/purge/force-delete legacy menyentuh koleksi estate atau menghapus rekaman yang dirujuk estate | DD-27, G20 |
| Prototipe jadi sumber kebenaran; tes mengunci perilaku demo (RC-5) | Logika uang/keamanan di klien live, atau tes live mengharapkan perilaku demo | G15, reklasifikasi tes (§8.6) |
| Nomor dokumen ganda atau bolong | Penomoran di luar transaksi | `numbering.py` di dalam transaksi |
| Duplikasi OTP/kode login | Modul estate membuat OTP sendiri | Adapter ke modul P0 (§5.7) |

---

## 2. Batasan

### 2.1 Regulasi (R5 §1, §7)

| Aturan | Akibat pada desain |
|---|---|
| PBI 23/6/2021 (uang elektronik, PJP) | Tidak ada saldo dompet. Kelebihan bayar menjadi **kredit rumah tangga yang bisa direfund** (D-04), dan tidak bisa ditransfer antar-rumah tangga (I-08) |
| UU PDP 27/2022, PP 33/2026 (berlaku 16 Jan 2027) | Anak tidak punya akun bawaan; persetujuan wali (`consent_records`); DTO minimal per audiens (R5 §4.3); `access_audit_logs`; `data_subject_requests`; DPIA sebelum go-live; notifikasi insiden 3×24 jam (prosedur di runbook) |
| UU 1/2011 (PSU, pengelola kawasan) | Buku IPL terpisah per operator (`ledger_books`); `operator_terms` mencatat dasar pengelolaan |
| PPN | Diatur per operator dan buku (DD-32): `tax_category` di setiap komponen tarif; setelan buku `is_pkp`, `price_includes_ppn`, tarif, dan metode DPP (bawaan PMK 131/2024 "DPP nilai lain 11/12", final menurut akuntan). Bukan PKP → tidak ada baris PPN. Tagihan yang ditandai sudah dilaporkan (`tax_reported_at`) tidak boleh di-void (N-22) |
| Retensi (D-09) | Log gerbang/tamu 90 hari setelah selesai; SOS 2 tahun; anggota penyewa 1 tahun; audit 2 tahun; dokumen uang sesuai kewajiban pembukuan (*legal hold*) |

### 2.2 Platform

- **Versi:** Python 3.11, FastAPI 0.110.1, pydantic 2.13.5, motor 3.3.1/pymongo 4.6.3 (sudah mendukung sesi dan transaksi), mongo:7.
- **Proses:** satu worker uvicorn; APScheduler sudah ada.
- **Instance:** satu org per instance (`deploy/add_instance.sh`, `deploy/compose.instance.yml`).
- **Kondisi hari ini:** MongoDB berjalan **tanpa** replica set dan log dibuang ke `/dev/null` (`deploy/compose.instance.yml:8`, `deploy/docker-compose.yml:5`); backup `mongodump --db` tanpa `--oplog`, disimpan 14 hari; bila backup gagal, update tetap jalan (`deploy/update.sh:40`).
- **Frontend:** CRA/craco; sudah memasang axios, `@tanstack/react-query`, dan eslint 9.
- **Repo:** belum ada CI, `.github`, pre-commit, CLAUDE.md/AGENTS.md, maupun `docs/adr`. Sudah ada `scripts/run_all_gates.sh` (±45 gerbang) dan `scripts/validate_compliance.py` (batas ukuran berkas).

### 2.3 Kompatibilitas data dan instance

- Data yang ada tetap menjadi sumber kebenaran untuk perannya masing-masing: `portal_users`, `customers`, `deals`, `units`, `unit_handovers`, `complaints`, `warranty_claims`, `files`, `agents`, `leads`, `marketing_fees`. Modul estate membacanya **hanya** lewat adapter (§5.4).
- **Portal pembeli `/api/portal/*` tidak berubah perilaku**, kecuali perbaikan dari P0.
- **Estate opsional per instance (DD-25).** T0 bukan prasyarat rilis. Instance tanpa replica set tetap berjalan normal untuk semua fitur legacy, termasuk penerbitan BAST. Di instance itu `estate.enabled` mati dan rute estate menjawab 503. Healthcheck container dan `update.sh` tetap memakai liveness legacy `/api/health`.
- **Alat data legacy tidak menyentuh estate (DD-27).** Backup, restore, impor/ekspor "Semua Data", purge, dan force-delete legacy mengecualikan semua koleksi `estate_*`, `pd_*`, dan koleksi milik estate lain (daftar dari registry), sejalan dengan daftar pengecualian P0 D8. Purge/force-delete unit, pelanggan, proyek, dan BAST yang dirujuk estate ditolak 409.
- Koleksi baru tidak boleh bertabrakan nama dengan 193 koleksi legacy. Tabrakan yang sudah ditemukan: `audit_logs`, `counters`, `migration_runs`, `tasks`, `notifications`, `files`, `complaints`. Karena itu koleksi platform memakai awalan `pd_`.

### 2.4 Demo tetap jalan

- Launcher `/app/demo` (persona, simulasi BAST, reset) dan data contoh di localStorage tetap ada.
- Keduanya hanya muncul bila server mengizinkan (§8.2) **dan** host-nya host prototipe (`P/lib/host.js`, diperiksa di `P/PrototypeApp.js:114,127`).
- Data demo dan data live tidak pernah bercampur.

### 2.5 Ketergantungan pada keamanan P0

Desain ini **memakai ulang** hasil P0 (OTP CSPRNG + HMAC dengan batas laju dan respons seragam; kode login sekali-pakai dari staf; `DEMO_MODE` mati secara bawaan; tanpa rahasia bawaan) dan tidak membuat OTP sendiri. Saat ini P0 belum ada di kode (HEAD `510c1aa`), jadi F2 baru boleh dimulai setelah P0 digabung (§13).

---

## 3. Pendekatan

| | A. Modul baru di backend yang ada (**dipilih**) | B. Layanan terpisah | C. Menambah ke modul legacy |
|---|---|---|---|
| Bentuk | Paket `B/estate/*` di atas lapisan data baru `B/platform_data/*`; satu deploy | Repo/layanan dan DB sendiri | Fitur ditempel ke router/engine lama |
| Data bersama (login, unit, BAST) | Dibaca lewat adapter sempit di proses yang sama | Perlu sinkronisasi auth/unit/BAST antar-layanan | Langsung |
| Transaksi uang | Transaksi multi-dokumen di DB yang sama | Tidak ada transaksi lintas DB; perlu saga | Mungkin, tetapi pola lama tetap menang |
| Mengulang masalah audit | Dicegah gerbang batas (G2, G3, G19) | Kecil, tetapi menambah masalah integrasi | **Ya.** Mewarisi AP/AD/AT |
| Biaya | Dasar | ±1,5× waktu, deploy ganda | Terlihat murah, mahal kemudian |
| Keputusan | Dipilih | Ditolak: biaya sinkronisasi dan tanpa transaksi lintas DB | Ditolak: mengulang temuan audit |

Risiko utama A adalah kode estate "bocor" ke legacy atau sebaliknya. Penutupnya: adapter dengan daftar izin (G19); G2 (estate tidak mengimpor legacy) dan G3 (legacy hanya mengimpor `estate/public_api.py`); daftar tertutup perubahan legacy (§5.4).

---

## 4. Keputusan

### 4.1 Keputusan pemilik (mengikat)

| # | Keputusan |
|---|---|
| PK-01 | Pendekatan A. Lapisan data baru wajib untuk semua kode baru: repository tenant dengan `org_id` otomatis, model skema yang sekaligus menghasilkan validator `$jsonSchema`, registry indeks wajib, transisi CAS dengan versi dan riwayat, penyimpanan kunci idempotensi, outbox transaksional + dispatcher, transaksi untuk uang (*fail closed* tanpa replica set), rupiah integer, tanggal bisnis di zona IANA kawasan, dan penomoran unik |
| PK-02 | Login, unit, BAST (`unit_handovers`), dan pelanggan dipakai ulang lewat adapter sempit. Gerbang otomatis melarang modul baru menyentuh kode/koleksi legacy secara langsung. Satu deploy |
| PK-03 | Cakupan live MVP: login OTP + perangkat; rumah tangga dan anggota (berbasis undangan, login dengan HP; anak dan ART tanpa akun bawaan); tagihan IPL dengan ledger double-entry kawasan sendiri; bayar dengan unggah bukti transfer yang diverifikasi pengelola; kuitansi; buku kas pengelola; undangan tamu, kejadian gerbang, SOS, aplikasi satpam; pengumuman, notifikasi, keluhan; mode Pembeli ke `/api/portal`; portal Mitra ke data mitra/komisi yang ada |
| PK-04 | Tetap demo dengan label "demo" yang terlihat: dompet/top-up, marketplace dan jasa, CCTV, kunci pintu, buka gerbang jarak jauh, PPOB, poin |
| PK-05 | Rekomendasi R5 berlaku: buku IPL terpisah apa pun operatornya (D-01/D-02); tanpa dompet, kelebihan bayar menjadi kredit yang bisa direfund (D-04); satu login per nomor HP, aktif lewat undangan; anak dan ART tanpa akun bawaan; tagihan atas nama pemilik, bisa dialihkan ke penyewa dengan persetujuan pemilik (D-03); metode pertama adalah unggah bukti transfer; tanpa CCTV |
| PK-06 | Login tanpa WA resmi memakai kode sekali-pakai dari staf (dibangun di P0). Desain ini memakai ulang, tidak menduplikasi |
| PK-07 | `DEMO_MODE` mati secara bawaan. Prototipe tetap punya sakelar demo/live |
| PK-08 | Setiap instance produksi pindah ke replica set satu node: backup dulu, downtime singkat, `rs.initiate` otomatis dan idempoten, `MONGO_URL` dengan `replicaSet`, log tidak ke `/dev/null`, backup dengan `--oplog`. Tes dan CI juga memakai replica set. Waktunya per instance, sebelum estate dinyalakan di instance itu (DD-25) |
| PK-09 | Aturan: CLAUDE.md + AGENTS.md, `docs/engineering`, ADR, gerbang otomatis (CI GitHub Actions + pre-commit + skrip) dengan ratchet untuk legacy |

### 4.2 Keputusan desain (bisa dikoreksi)

| # | Keputusan | Alasan |
|---|---|---|
| DD-01 | Koleksi platform memakai awalan `pd_`. Koleksi estate memakai nama R5, **kecuali** nama generik yang bisa disangka milik keuangan developer: `estate_payments`, `estate_payment_allocations`, `estate_refunds`, `estate_expenses`, `estate_payment_proofs` | Tabrakan nama legacy (§2.3); mencegah satu konsep di dua tempat |
| DD-02 | **Semua** penulisan estate (bukan hanya uang) berjalan di dalam transaksi. Tanpa replica set, semua rute tulis estate menjawab 503 dan estate tetap mati di instance itu (DD-25). Legacy tidak terpengaruh | Outbox harus atomik dengan perubahan. Satu aturan lebih mudah diaudit daripada dua |
| DD-03 | `*_at` disimpan sebagai BSON Date UTC (R5 memakai string ISO) | Indeks TTL hanya bekerja pada Date. R1 §9.4 meminta satu format |
| DD-04 | Penomoran dokumen estate memakai `pd_doc_counters` di dalam transaksi (tanpa celah), bukan `B/sequences.py` | `next_seq` legacy tidak menerima sesi |
| DD-05 | OTP tetap disimpan di koleksi milik P0 (`portal_otps`, sudah HMAC). Penggantian ke `otp_challenges` (R5) ditunda; adapter menyembunyikan detail ini. P0 menambah parameter `purpose` (`login`/`step_up`) | Tidak menduplikasi P0 |
| DD-06 | Identitas login = `portal_users` legacy (satu per `(org_id, phone)`, `B/indexes.py:60`). Token aplikasi penghuni bertipe baru `resident_app`, berlaku 15 menit, dengan refresh berputar per perangkat (`app_devices`) | R5 §4.6; token portal lama 12 jam tanpa pencabutan |
| DD-07 | Otorisasi warga dievaluasi dari DB setiap permintaan (keanggotaan + izin + masa berlaku). Token hanya membawa identitas | R5 §4.1 |
| DD-08 | Satpam dan pengelola memakai login staf legacy + `estate_staff_assignments`. Akun satpam = user legacy dengan peran kustom tanpa izin legacy | Tidak menambah RBAC legacy; hak estate terpisah |
| DD-09 | Pendapatan IPL diakui saat tagihan terbit (akrual): Dr Piutang / Cr Pendapatan. Persetujuan tertulis akuntan (bagan akun, pengakuan pendapatan, PPN, saldo awal) adalah bagian dari definisi selesai F3 | Piutang terlihat; I-10 bisa diperiksa |
| DD-10 | `estate_payments.status` hanya `recorded`/`reversal_requested`/`reversed`. Rincian dialokasikan/dikreditkan/direfund disimpan sebagai jumlah dan diperiksa I-07 | Status tunggal lebih sederhana daripada 6 status R5 tanpa gateway |
| DD-11 | Alokasi selalu ke tagihan tertua dulu (D-05). Warga tidak memilih tagihan. Bukti bayar hanya membawa catatan tagihan yang dimaksud | Satu aturan, sesuai D-05 |
| DD-12 | Koreksi tagihan: bila `paid_amount = 0` dan PPN belum dilaporkan, void lalu terbitkan ulang. Selain itu, nota kredit (`estate_credit_notes`, *maker-checker*, menunjuk `adjusts_bill_id`) menjadi kredit rumah tangga yang langsung dipakai ke tagihan tertua. Tagihan `kind=penyesuaian` (tambah tagih) masuk P1 | N-22; tidak ada edit nominal; tagihan tidak pernah bernilai negatif |
| DD-13 | Bill run berupa job yang bisa dilanjutkan, dengan satu transaksi per tagihan. Keunikan dijaga indeks `(book_id, kind, period)` dan `(household_id, kind, period)` | Gagal di tengah tidak menghasilkan tagihan ganda |
| DD-14 | Check-in tamu hanya daring (verifikasi lalu check-in). Kejadian gerbang manual boleh luring, idempoten per `(device_id, device_seq)`. QR bertanda tangan untuk verifikasi luring: P1 | N-12 dipersempit untuk MVP |
| DD-15 | Kode tamu hanya ditampilkan sekali saat dibuat. "Bagikan ulang" = putar kode (kode lama dicabut) | I-13: tidak ada kode polos tersimpan |
| DD-16 | SOS: penerimaan dengan CAS (yang kalah 409). Eskalasi lewat outbox tertunda `sos.escalation_due` (60 detik). Bila tidak ada satpam bertugas, eskalasi langsung. Daftar eskalasi dan perilaku *fail-visible*: DD-30 | N-23 |
| DD-17 | Keluhan dibuat dan dibaca lewat adapter. Modul keluhan legacy tetap satu-satunya penulis `complaints` | Tidak ada dua penulis |
| DD-18 | Garansi dan dokumen rumah hanya untuk pembeli asli lewat `/api/portal/*`. Pemilik hasil jual kembali: P1 | R5 §4.1 catatan; C-B01 |
| DD-19 | Mitra = nomor login cocok dengan `agents.phone` + agen aktif + `partner_portal_access` aktif (milik estate). Akses hanya diberikan staf (DD-29). Tidak menulis `agents.portal`. Rute `/api/partner/v1` | Data mitra yang ada tetap milik legacy |
| DD-20 | Demo tambahan di luar PK-04: acara/grup/polling komunitas, renovasi, fasilitas, patroli, energi, tagihan air, promo/referral pembeli, vendor pengelola, pembayaran komisi | Tidak ada data/aturan sumber; dicatat sebagai P1 |
| DD-21 | Enkripsi field (Fernet) untuk rekening refund dan nomor HP tamu, dengan kunci env terpisah dari kunci token | I-13, R5 §4.3 |
| DD-22 | Pengaturan kawasan disimpan di `estates.settings` (tervalidasi skema), bukan di `settings_store` | Koleksi tunggal, ikut validator |
| DD-23 | Handover yang unitnya belum tercakup kawasan mana pun (`estate_scopes`, DD-33) dicatat di `estate_pending_links`, lalu diproses ulang saat cakupan dibuat. Job `handover_reconcile` juga menangkap event BAST yang terlewat oleh hook legacy (DD-25) dan mengisi BAST lama saat estate dinyalakan | Event tidak hilang; jalur legacy tetap satu |
| DD-24 | Jejak status: `history[]` di dokumen (20 terakhir) + `pd_state_transitions` *append-only* | I-17, R5 §6.3 |
| DD-25 | **Estate tidak pernah merusak legacy; T0 bukan prasyarat rilis.** Healthcheck container dan `update.sh` tetap memakai liveness legacy `/api/health`. Kesiapan estate ada di endpoint terpisah `/api/estate/ready` yang tidak pernah menggagalkan container atau menghentikan rollout. Tanpa replica set, rute tulis estate menjawab 503 dan estate mati untuk instance itu; legacy, termasuk penerbitan BAST, tetap berjalan tanpa perubahan. Perubahan legacy #2 **tidak** membungkus `issue()`/`cancel()` dalam transaksi: setelah tulisnya sendiri, legacy memanggil `estate.public_api.record_handover_event(handover, state)`, yang mencatat event secara idempoten (`dedup_key` = id handover + state), tidak pernah melempar galat ke legacy, dan tidak melakukan apa-apa bila estate mati. Event yang terlewat ditangkap `handover_reconcile` (DD-23). T0 wajib per instance hanya sebelum estate dinyalakan di sana. Flag `estate.enabled` per instance (`pd_instance_flags`) hanya bisa dinyalakan saat `/api/estate/ready` hijau. *Keputusan desain, bisa dikoreksi.* | Modul baru tidak boleh menjadi titik gagal modul lama; instance pelanggan bisa diperbarui tanpa jendela pemeliharaan |
| DD-26 | **Kesiapan yang memblokir tulis estate hanya dua:** replica set/transaksi tidak tersedia, atau indeks/validator wajib hilang. Lag outbox, event *dead-letter* (`dead`), dan kegagalan WA hanya memicu peringatan (penghitung di dasbor pengelola + tugas untuk pengelola) dan tidak pernah memblokir SOS, pembayaran, atau rute lain. Event outbox masuk *dead-letter* setelah N kali gagal (bawaan 10). *Keputusan desain, bisa dikoreksi.* | Kanal notifikasi yang mati tidak boleh mematikan layanan keselamatan dan uang |
| DD-27 | **Alat data legacy mengecualikan estate.** Backup, restore, impor/ekspor "Semua Data", purge, dan force-delete legacy (`B/data_mgmt_backup.py`, `B/data_mgmt_full_*`, `B/data_mgmt_import.py`, `B/data_mgmt_purge.py`, `B/force_delete.py`) mengecualikan semua koleksi `estate_*`, `pd_*`, dan koleksi milik estate lain, dengan daftar dari `estate.public_api.owned_collections()`. Ini sejalan dengan daftar pengecualian P0 D8. Purge/force-delete `units`, `customers`, `projects`, dan `unit_handovers` ditolak 409 bila `estate.public_api.is_referenced(kind, id)` benar. Data estate hanya dibackup oleh `mongodump --oplog` (§9.4). *Keputusan desain, bisa dikoreksi.* | Restore atau purge legacy tidak boleh memutus ledger atau rumah tangga |
| DD-28 | **Onboarding kawasan yang sudah berpenghuni.** Setup kawasan punya `go_live_period`. Rumah tangga dari BAST lama mendapat `ipl_start_period = max(aturan D-07, go_live_period)`; tidak ada tagihan sebelum go-live. Rumah tangga hasil isi-ulang (*backfill*) **tidak** otomatis diundang; pengelola mengirim undangan per batch. Saldo awal per rumah tangga (tunggakan dan titipan) diimpor dari CSV: laporan *dry-run* dulu, lalu *maker-checker*, lalu posting `opening_balance` dengan `source_event` sendiri (tunggakan: Dr Piutang IPL / Cr Saldo awal; titipan: Dr Saldo awal / Cr Titipan warga). Saldo awal ikut I-10. *Keputusan desain, bisa dikoreksi.* | Kawasan pilot sudah dihuni; tagihan mundur dan undangan massal tak terkendali harus dicegah |
| DD-29 | **Tanpa pendaftaran mandiri.** OTP hanya dikirim ke identitas `portal_users` yang sudah ada (respons tetap seragam). Identitas baru hanya lahir dari undangan: undangan rumah tangga, atau staf memberi akses portal mitra. Untuk agen yang cocok dengan `agents.phone`, pemberian akses membuat baris `portal_users`. Layar pendaftaran mitra hanya mengirim catatan `partner_applications` tanpa login; staf menyetujui, dan persetujuan itulah yang mengirim undangan. Pembeli yang belum punya `portal_users` mendapat identitas lewat alur portal lama (tidak berubah) atau lewat undangan rumah tangga setelah BAST. *Keputusan desain, bisa dikoreksi.* | Mencegah akun liar dan enumerasi; satu jalan masuk |
| DD-30 | **Eskalasi SOS** (keselamatan jiwa; lihat §14). Setiap kawasan punya daftar eskalasi yang bisa diatur: pengelola siaga + nomor darurat kawasan. Setup kawasan tidak bisa selesai tanpa minimal satu kontak. Bila tidak ada satpam bertugas, atau tidak ada yang menerima dalam 60 detik, eskalasi ke daftar itu lewat WA + in-app. Aplikasi warga *fail-visible*: bila belum ada satpam yang menerima dalam 60 detik, atau kanal WA tersimulasi/gagal, aplikasi langsung menampilkan "belum ada petugas merespons" dengan tombol telepon ke pos/satpam, nomor darurat kawasan, dan 112. Pengiriman eskalasi saat WA dalam mode simulasi dicatat **tidak terkirim**, tidak pernah sukses. *Keputusan desain, bisa dikoreksi.* | Kegagalan kanal tidak boleh tersembunyi pada situasi darurat |
| DD-31 | ***Step-up* tanpa WA resmi** (lihat §14). Kode dari staf boleh memenuhi `purpose=step_up` hanya dengan alasan wajib, entri audit, dan notifikasi ke semua anggota berperan pemilik di rumah tangga itu. Mengubah tujuan refund juga butuh persetujuan pengelola (*maker-checker*, penyetuju ≠ penerbit kode) dan masa tunggu 24 jam sebelum tujuan baru bisa dipakai. *Keputusan desain, bisa dikoreksi.* | Kode staf adalah jalur pengambilalihan paling mudah; uang keluar perlu rem tambahan |
| DD-32 | **PPN bisa diatur per operator dan buku.** Setiap komponen tarif punya `tax_category`. Setelan buku: `is_pkp`, `price_includes_ppn` (bool), tarif (basis poin), dan metode DPP (bawaan PMK 131/2024 "DPP nilai lain 11/12", final menurut akuntan). Bukan PKP → tidak ada baris PPN. Endpoint pengelola menandai tagihan/periode sudah dilaporkan pajak (mengisi `tax_reported_at`) dengan *maker-checker*. *Keputusan desain, bisa dikoreksi.* | Status PKP operator berbeda-beda dan bisa berubah |
| DD-33 | **Cakupan kawasan mengikuti R5 D-10:** satu kawasan = satu proyek, opsional sebagian cluster. Pemetaan di `estate_scopes {estate_id, project_id, cluster_id \| null}` dengan indeks unik, sehingga setiap cluster (atau satu proyek utuh) masuk paling banyak satu kawasan aktif. Rute BAST → rumah tangga memakai pemetaan ini. Kawasan lintas proyek: P1. *Keputusan desain, bisa dikoreksi.* | Operator dan tarif bisa berbeda per cluster |
| DD-34 | **Pertanyaan pemilik bukan penghambat desain.** Operator pilot, rekening penampung, dan status PKP diisi di layar setup kawasan. `CODEOWNERS` memakai akun GitHub pemilik repo sampai penjaga data ditunjuk. Urutan T0 dan jendela pemeliharaan dipilih per instance di runbook. *Keputusan desain, bisa dikoreksi.* | Desain tidak menunggu data operasional |

---

## 5. Arsitektur

### 5.1 Lapisan

```
Klien (prototipe live)  ─►  B/estate/api/*_v1.py   (FastAPI router: DTO masuk/keluar, authN/authZ, Idempotency-Key)
                                 │ hanya memanggil
                                 ▼
                         B/estate/<konteks>/service.py   (aturan domain, satu-satunya penulis status)
                                 │ hanya memakai
                ┌────────────────┼────────────────────────┐
                ▼                ▼                        ▼
   B/platform_data/*       B/estate/adapters/*      platform_data.outbox ─► dispatcher ─► handler (WA, notifikasi, household)
   (repo, tx, schema,      (satu-satunya jalan
    transitions, …)         ke kode/koleksi legacy)
                ▼
   MongoDB 7 replica set (validator strict, indeks unik parsial, TTL)
```

### 5.2 Tata letak paket

| Path | Isi |
|---|---|
| `B/platform_data/` | Primitif bersama (§5.3). Tidak mengimpor `estate` atau legacy apa pun, kecuali `db.py` untuk klien Mongo |
| `B/platform_data/testing/` | Pembangun dunia uji, *route walker* lintas tenant, *failpoint* |
| `B/estate/identity/` | Kawasan, cakupan (`estate_scopes`), operator, buku, staf kawasan, daftar eskalasi, orang, kepemilikan, rumah tangga, anggota, hunian, persetujuan, perangkat, sesi aplikasi, batch undangan |
| `B/estate/billing/` | Tarif, bill run, tagihan, nota kredit, penandaan lapor pajak |
| `B/estate/payments/` | Bukti bayar, pembayaran, alokasi, kredit, kuitansi, tujuan refund, refund, pembalikan |
| `B/estate/ledger/` | Bagan akun, entri jurnal, kunci periode, pengeluaran, impor saldo awal, laporan kas |
| `B/estate/security/` | Pos, sif, perangkat gerbang, undangan tamu, kejadian gerbang, SOS |
| `B/estate/communication/` | Pengumuman, notifikasi warga, fan-out WA, keluhan (lewat adapter) |
| `B/estate/partner_portal/` | Akses mitra, pendaftaran, tampilan baca |
| `B/estate/compliance/` | `access_audit_logs`, `data_subject_requests`, penyapu retensi |
| `B/estate/adapters/` | `identity.py`, `staff_auth.py`, `units.py`, `handover.py`, `customers.py`, `complaints.py`, `files.py`, `wa.py`, `partners.py`, `ALLOWLIST` |
| `B/estate/api/` | `resident_v1.py`, `guard_v1.py`, `manager_v1.py`, `partner_v1.py`, `deps.py` (authN/authZ), `errors.py` |
| `B/estate/jobs.py` | Pendaftaran job: dispatcher, penyapu, rekonsiliasi, retensi |
| `B/estate/public_api.py` | Satu-satunya permukaan estate yang boleh diimpor legacy: `register(app)`, `ready()`, `record_handover_event(handover, state)` (DD-25), `owned_collections()` dan `is_referenced(kind, id)` (DD-27). Semua fungsi menangkap galatnya sendiri dan tidak pernah membuat legacy gagal; `is_referenced` gagal-tertutup (galat → dianggap dirujuk) karena dipakai sebelum menghapus |

Setiap paket konteks berisi `models.py` (model + `CollectionSpec`), `service.py` (penulis), `queries.py` (baca), dan `design_card.md`. Batas ukuran mengikuti `scripts/validate_compliance.py` (py ≤ 800 baris).

### 5.3 Primitif lapisan data dan kontraknya

| Primitif | Kontrak |
|---|---|
| `schema.py` — `CollectionSpec` | Mendeklarasikan: nama, model pydantic (`extra="forbid"`, strict), modul pemilik, field status beserta tabel transisi sahnya, indeks, kebijakan retensi, `money: bool`, dan path kartu desain. Validator `$jsonSchema` diturunkan dari model (`additionalProperties: false`, `validationLevel: strict`, `validationAction: error`) dan dipasang dengan `create`/`collMod` saat startup. Skema hasil dibandingkan dengan snapshot (G16). Koleksi tanpa spec tidak bisa diakses repo |
| `repo.py` — `TenantRepo` | Dibuat lewat `scoped(ctx)` dengan `ctx = {org_id, estate_id?, actor}`. Setiap find/update/delete otomatis menambah `org_id`, dan `estate_id` untuk koleksi berscope kawasan. `get(id)` mengembalikan `None` bila bukan milik scope, dan router menjawab 404. `insert(model)` hanya menerima instance model; mengisi `id` (uuid4), `org_id`, `version=1`, `created_at`/`created_by`. `patch(id, fields)` hanya untuk field yang diizinkan spec. Menolak menulis field status (wajib lewat `transitions`). Menolak koleksi `money` tanpa `session`. Tidak pernah mengembalikan `_id` |
| `transitions.py` | `transition(repo, id, field, from_states, to_state, expected_version, actor, reason, set_fields, session)`. Transisi yang tidak ada di tabel spec ditolak sebelum menyentuh DB. Bentuk update: `{"id", "org_id", field: {"$in": from}, "version": v}` → `$set` + `$inc version` + `$push history` (`$slice -20`), ditambah insert `pd_state_transitions` di sesi yang sama. `matched_count = 0` → baca ulang: tidak ada → 404, ada → 409 `state_conflict` |
| `idempotency.py` | Koleksi `pd_idempotency_keys`, unik `(org_id, actor_key, route, key)`, TTL 24 jam. Kunci tidak ada → 428 `idempotency_key_required`. Kunci sama dan hash body sama: bila selesai, respons tersimpan diputar ulang; bila sedang berjalan dengan lease aktif, 409 `request_in_progress`. Hash body berbeda → 422 `idempotency_key_reused`. Penandaan selesai ditulis **di dalam** transaksi bisnis yang sama. Lease 60 detik memungkinkan percobaan ulang setelah crash |
| `outbox.py` | `publish(session, topic, aggregate, payload, dedup_key, available_at=None)` menulis ke `pd_outbox_events` di dalam transaksi pemanggil; `dedup_key` unik. Dispatcher mengklaim event dengan `find_one_and_update` (`status=pending`, `available_at ≤ now`, lease habis) → `lease_until = now + 30 s`, `attempts + 1`. Setiap handler mencatat `pd_event_consumptions` unik `(event_id, handler)` di transaksinya sendiri. Gagal → *backoff* eksponensial (5 s × 2ⁿ, maks 1 jam). Setelah N kali (bawaan 10) → `dead` (*dead-letter*): penghitung di dasbor pengelola + tugas pengelola, tetapi **tidak** memengaruhi kesiapan atau rute apa pun (DD-26). Event `dead` bisa dicoba ulang manual. Job berjalan tiap 2 detik dan dibangunkan setelah `publish`. `record_handover_event` (DD-25) menulis event sebagai satu upsert dokumen tunggal berdasarkan `dedup_key`, tanpa transaksi legacy |
| `tx.py` | `run_in_transaction(fn)` memakai `start_session` + `with_transaction` (coba ulang otomatis untuk `TransientTransactionError`/`UnknownTransactionCommitResult`), `readConcern: snapshot`, `writeConcern: majority`. Startup memeriksa `hello.setName`. Bila tidak ada, `TX_AVAILABLE=false`, semua tulis estate → 503 `replica_set_required`, job estate tidak berjalan, dan startup legacy tetap lanjut normal. **Tidak ada** jalur cadangan tanpa transaksi |
| `money.py` | Tipe `Rupiah` = int; float dan Decimal pecahan ditolak di validasi. Persen dalam basis poin; pembulatan `Decimal ROUND_HALF_UP` (KP-17). Fungsi alokasi tertua-dulu yang murni (diuji property-based) |
| `bizdate.py` | `estate_today(estate)`, `period_of(date)`, `due_date_for(period, settings)`, `now_utc()`. `*_at` = Date UTC; `*_date` = `YYYY-MM-DD` lokal kawasan; `period` = `YYYY-MM`, dihitung saat menulis (R1 §9.4, I-14) |
| `numbering.py` | `next_number(session, scope, doc_type, business_date)` di `pd_doc_counters`, unik `(org_id, scope, doc_type, year)`, `$inc` di dalam transaksi. Format: `TGH-IPL/{estate}/{YYYY}/{000001}`, `KWT-IPL/…`, `NK-IPL/…` (nota kredit), `KAS/…` (pengeluaran), `RF/…` (refund) |
| `indexes.py` + `readiness.py` | Startup membuat semua indeks yang terdaftar (galat dicatat, tidak menghentikan startup legacy). `verify()` membandingkan `list_indexes` dengan registry (kunci, `unique`, `partialFilterExpression`, TTL). `/api/estate/ready` menjawab 503 + daftar masalah **hanya** bila: replica set/transaksi tidak tersedia, atau indeks/validator wajib hilang atau menyimpang (DD-26). Selama tidak siap, rute tulis estate menjawab 503 `estate_not_ready`; legacy tetap melayani. Lag outbox, event `dead`, kegagalan WA, dan temuan DQ dilaporkan di bagian `warnings` tanpa mengubah status. `/api/health` tetap liveness legacy untuk healthcheck container dan `update.sh` (DD-25) |
| `flags.py` | `pd_instance_flags` (satu dokumen per instance): `estate.enabled`, `enabled_by`, `enabled_at`. Hanya bisa dinyalakan peran org `owner` saat `/api/estate/ready` hijau. Selama mati, semua rute estate menjawab 503 `estate_disabled`, job estate tidak berjalan, dan hook legacy tidak melakukan apa-apa |
| `invariants.py` | Pemeriksa I-xx terdaftar; berjalan tiap malam dan atas permintaan; hasil ke `pd_dq_findings`. Temuan kritis uang (I-07, I-09, I-10) mengirim peringatan ke pengelola keuangan |
| `testing/` | `world()` membuat org A dan B lengkap (kawasan, rumah tangga, staf, perangkat). *Route walker* untuk G10. `failpoint(name)` aktif hanya di env tes, ditambah `configureFailPoint failCommand` Mongo |

Koleksi platform: `pd_idempotency_keys`, `pd_outbox_events`, `pd_event_consumptions`, `pd_state_transitions`, `pd_doc_counters`, `pd_dq_findings`, `pd_migration_runs`, `pd_rate_counters`, `pd_instance_flags`.

### 5.4 Adapter dan batas legacy

| Adapter | Membaca/menulis legacy | Fungsi yang disediakan |
|---|---|---|
| `identity` | baca `portal_users`, `customers`, `leads`, `deals`; tulis `portal_users` (hanya saat undangan rumah tangga dibuat atau staf memberi akses mitra; DD-29); panggil modul OTP P0 | `otp_issue(phone, purpose)` (hanya bila `portal_users` ada), `otp_verify(phone, code, purpose)` (OTP atau kode staf), `buyer_eligible(phone)`, `find_login(phone)`, `ensure_login_for_invite(phone, name)`, `mint_buyer_token(portal_user_id)`, `issue_staff_code(phone, staff, purpose, reason)` |
| `staff_auth` | `B/security.py`, `B/rbac.py` | `current_staff(request) → {user_id, org_id, roles}`, `has_org_role(user, "owner"/"admin")` |
| `units` | baca `units`, `projects` | `get_unit` (termasuk `project_id`, `cluster_id` bila ada), `list_units(project_id, cluster_id?)`, `unit_code` |
| `handover` | baca `unit_handovers` | `active_handover(unit_id)`, `handovers_for_unit` |
| `customers` | baca `customers`, `deals` | `buyer_party(deal_id) → {name, phone_e164, customer_id}` |
| `complaints` | panggil fungsi layanan `B/complaint_intake.py` (perubahan #3) | `create`, `list_for_household`, `get`, `assign`, `confirm` |
| `files` | `B/storage.py` (`files`) | `save(owner_type="estate_payment_proof", …)`, `open(file_id)` |
| `wa` | `B/wa_gateway.py` | `send_template(code, phone, params)` (hanya dipanggil handler outbox) |
| `partners` | baca `agents`, `leads`, `marketing_fees`, proyeksi showroom | `agent_by_phone`, `leads_for_agent`, `fees_for_agent`, `catalog` |

Setiap adapter hanya boleh mengimpor modul dan koleksi yang tercantum di `adapters/ALLOWLIST` (G19). Kode estate di luar `adapters/` tidak boleh mengimpor legacy apa pun (G2).

**Daftar tertutup perubahan legacy.** Perubahan di luar daftar ini butuh ADR baru.

1. **`B/server.py`:** `estate.public_api.register(app)` (di dalam `try`; galat dicatat, tidak menghentikan startup), rute `/api/estate/ready`, dan pendaftaran job. Healthcheck tetap `/api/health`.
2. **`B/handover_engine.py`** (jalur legacy tetap satu, **tanpa** transaksi; DD-25): setelah `issue()`/`cancel()` selesai menulis, panggil `estate.public_api.record_handover_event(handover, state)`, yang idempoten dan tidak pernah melempar galat. `cancel()` memakai CAS dengan prasyarat status (sekarang tanpa prasyarat, `:402-405`). `today_str()` memakai tanggal lokal (`:67-68`). Indeks unik parsial `(org_id, unit_id)` bila `state = issued` (sekarang cek-lalu-insert, `:310-313`, `:354`) hanya dipasang setelah laporan duplikat bersih; kegagalannya dicatat dan tidak menghentikan legacy. `handover_reconcile` menangkap event yang terlewat dan mengisi BAST lama.
3. **Modul keluhan:** `complaints` menerima `estate_id`, `household_id`, `responsible` (`developer`/`pengelola`), `reporter_person_id`, `rating`, dan menyediakan fungsi layanan `create`/`assign`/`confirm` yang bisa dipanggil tanpa HTTP.
4. **Modul OTP P0:** menyediakan API fungsi `issue_challenge(phone, purpose)`, `verify_challenge(phone, code, purpose)`, dan `issue_staff_code(phone, staff, purpose, reason)`. Kode staf ber-`purpose=step_up` wajib membawa alasan (DD-31). `wa_gateway` melaporkan apakah pengiriman nyata atau simulasi, supaya eskalasi tersimulasi dicatat tidak terkirim (DD-30).
5. **Template WA baru:** `estate_invite`, `estate_bill_issued`, `estate_payment_verified`, `estate_payment_rejected`, `estate_sos_escalation`, `estate_reminder`, `estate_step_up_notice`.
6. **Berkas deploy** (§9): replica set dan backup `--oplog`. Healthcheck dan `update.sh` tidak diubah ke kesiapan estate (DD-25).
7. **Gerbang host frontend** di `P/PrototypeApp.js:114,127` (§8.2). `App.js:64` hanya impor *lazy*, dan rute `/app/*` di `App.js:149` tidak memeriksa host, jadi perubahannya di `PrototypeApp.js`.
8. **Alat data legacy** (DD-27): `B/data_mgmt_backup.py`, `B/data_mgmt_full_*`, `B/data_mgmt_import.py`, `B/data_mgmt_purge.py` mengecualikan `estate.public_api.owned_collections()` (ditambah awalan `estate_*`/`pd_*` sebagai pengaman); purge dan `B/force_delete.py` (dipakai `customers_router`, `deals_router`, dst.) menolak 409 untuk `units`/`customers`/`projects`/`unit_handovers` yang dirujuk estate. Purge massal ditolak seluruhnya bila ada satu saja rekaman yang dirujuk; pratinjau purge menampilkannya.

### 5.5 Router dan konvensi API

- **Prefix:** `/api/resident/v1`, `/api/guard/v1`, `/api/manager/v1`, `/api/partner/v1`. Versi naik hanya bila ada perubahan yang tidak kompatibel.
- **Scope di path:** `/households/{hid}/…`, `/estates/{eid}/…`. Body tidak bisa memilih scope (`extra="forbid"`; R5 §4.2). Milik orang lain atau tidak ada → **404** (bukan 403).
- **DTO:** model keluar terpisah per audiens (R5 §4.3), mis. satpam melihat nama tamu + blok, tanpa nomor HP warga. Tidak ada `_id`, hash, atau field `*_enc`.
- **Galat:** `application/problem+json` dengan `code` stabil (mis. `state_conflict`, `idempotency_key_required`, `replica_set_required`, `estate_not_ready`, `estate_disabled`, `rate_limited`, `step_up_required`) dan pesan Indonesia. Validasi → 400, sama dengan konvensi `B/server.py`.
- **Penomoran halaman:** kursor (`?cursor=`, `limit ≤ 100`).
- **OpenAPI:** dokumen rute estate dibuat saat build dan di-snapshot (G17). Docs tetap mati di produksi.

### 5.6 Topik outbox

| Topik | Produsen | Konsumen (handler) | `dedup_key` |
|---|---|---|---|
| `handover.issued` | `public_api.record_handover_event`, dipanggil legacy setelah tulisnya (perubahan #2), dan `handover_reconcile` | `identity.on_handover_issued`: cari kawasan lewat `estate_scopes` (tidak ada → `estate_pending_links`); orang, kepemilikan, rumah tangga `pending_activation` dengan `ipl_start_period` menurut DD-28; undangan pemilik hanya bila BAST terbit setelah estate menyala (hasil *backfill* menunggu batch pengelola) | `handover:{handover_id}:issued` |
| `handover.cancelled` | `public_api.record_handover_event`, `handover_reconcile` | `identity.on_handover_cancelled` (N-15) | `handover:{handover_id}:cancelled` |
| `member.invited` | identity | `communication.send_invite` (WA + in-app) | `member.invited:{member_id}:{invite_version}` |
| `household.activated` / `household.suspended` | identity | `billing.on_household_*`, `security.revoke_passes`, notifikasi | `household.{event}:{id}:{version}` |
| `bill.issued` | billing | notifikasi + WA tagihan | `bill.issued:{bill_id}` |
| `payment.recorded` / `payment.reversed` | payments | notifikasi, kuitansi PDF, WA | `payment.{event}:{payment_id}` |
| `proof.rejected` | payments | notifikasi + WA berisi alasan | `proof.rejected:{proof_id}` |
| `refund.*` | payments | notifikasi | `refund.{status}:{refund_id}` |
| `sos.sent` | security | fan-out in-app ke satpam bertugas; tanpa satpam bertugas → eskalasi langsung; selain itu jadwalkan `sos.escalation_due` (+60 s) | `sos.sent:{sos_id}` |
| `sos.escalation_due` | security (tertunda) | bila status masih `sent`: kirim ke daftar eskalasi kawasan lewat WA + in-app; hasil per kontak dicatat (`sent`/`failed`/`not_delivered_simulated`) (DD-30) | `sos.escalation:{sos_id}:{n}` |
| `step_up.staff_code_used` | identity | notifikasi in-app + WA ke semua anggota pemilik rumah tangga (DD-31) | `step_up:{challenge_id}` |
| `announcement.published` | communication | fan-out `resident_notifications` | `announcement:{id}` |

Semua handler idempoten lewat `pd_event_consumptions`. Event lama `events`/`emit()` di `B/engine.py` tidak dipakai oleh estate. Event yang masuk *dead-letter* tidak memblokir apa pun (DD-26). Pengecualian keselamatan: status SOS di aplikasi warga tidak bergantung pada outbox, karena `response_state` dihitung saat dibaca (§7.2).

### 5.7 AuthN dan AuthZ

| Aktor | Login | Token/sesi | AuthZ per permintaan |
|---|---|---|---|
| Warga | `POST /resident/v1/auth/otp/request` → `/verify`. OTP hanya dikirim ke `portal_users` yang sudah ada; identitas lahir dari undangan (DD-29). Kodenya OTP WA **atau** kode sekali-pakai dari staf (PK-06), lewat adapter `identity` | JWT `resident_app` 15 menit (`sub`, `org_id`, `did`), ditandatangani kunci env `APP_TOKEN_SECRET` (tanpa nilai bawaan; start ditolak di produksi). Refresh opak berputar di cookie HttpOnly/Secure/SameSite=Strict (path `/api/resident/v1/auth`), hash di `app_devices`. Refresh dipakai ulang → perangkat dicabut. Tidak aktif 30 hari → kedaluwarsa | `require_member(hid, permission)`: anggota `active`, `valid_from ≤ hari ini ≤ valid_until`, izin ⊆ batas peran (R5 §4.1), rumah tangga tidak `ended` |
| Warga (*step-up*) | OTP ber-`purpose=step_up`, atau kode staf dengan alasan wajib + audit + notifikasi ke semua anggota pemilik (DD-31) | Klaim `step_up_at` dan `step_up_method` (`otp`/`staff_code`) di catatan perangkat, berlaku 5 menit | Wajib untuk: tambah/cabut anggota, ubah `bill_to`, tujuan refund, ganti nomor. Tujuan refund baru juga butuh persetujuan pengelola (penyetuju ≠ penerbit kode) + masa tunggu 24 jam |
| Pembeli (mode Pembeli) | Akun yang sama; `POST /auth/buyer-token` hanya bila `buyer_eligible` | Token portal legacy (12 jam, tanpa pencabutan sampai P1-F; keterbatasan diterima) | Logika `/api/portal/*` yang ada |
| Satpam | Login staf legacy | JWT staf + `X-Device-Token` (perangkat gerbang terpasang) | `require_on_duty(eid)`: assignment `satpam` aktif + sif `on_duty` di jendela `starts_at − 15 m … ends_at + 15 m` + perangkat tidak dicabut |
| Pengelola | Login staf legacy | JWT staf | `require_estate_role(eid, role)`. Uang → `pengelola_finance`. Penyetuju ≠ pembuat (*maker-checker*). Setup kawasan → peran org `owner`/`admin` (adapter `staff_auth`) |
| Perangkat gerbang | Kode pasang sekali-pakai dari pengelola (10 menit, hash) | Token perangkat opak (hash di `gate_devices`) | `revoked_at = null`; `device_seq` naik |
| Mitra | Login warga yang sama (OTP). Identitas `portal_users` dibuat saat staf memberi akses atau menyetujui pendaftaran (DD-29) | JWT `resident_app` | Akses aktif + agen aktif + nomor cocok `agents.phone` |

**Batas laju** (R5 §4.5) untuk OTP dijalankan modul P0. Batas estate: undangan anggota tertunda ≤ 10 per rumah tangga; undangan tamu aktif ≤ 20 per rumah tangga dengan jendela ≤ 24 jam; SOS aktif 1 per rumah tangga; verifikasi tamu ≤ 30/menit/perangkat; pengingat tagihan 1 per rumah tangga per 3 hari. Limiter disimpan di Mongo (`pd_rate_counters`, TTL), karena hanya ada satu worker sekarang dan jumlah worker bisa bertambah kelak.

### 5.8 Job terjadwal (`B/estate/jobs.py`, APScheduler)

Semua job hanya berjalan bila `estate.enabled` menyala dan transaksi tersedia.

| Job | Jadwal | Fungsi |
|---|---|---|
| `outbox_dispatch` | 2 detik + dibangunkan | §5.3 |
| `handover_reconcile` | 15 menit + sekali saat estate dinyalakan | BAST `issued`/`cancelled` di unit yang tercakup `estate_scopes` tanpa event → catat event (idempoten, DD-23/DD-25); juga memproses ulang `estate_pending_links` setelah cakupan berubah |
| `outbox_alerts` | 1 menit | Lag > 60 detik atau event `dead` → penghitung dasbor + tugas pengelola (DD-26) |
| `member_validity_sweep` | 15 menit | Undangan > 72 jam → `expired`; `valid_until` lewat → `expired` (zona kawasan) beserta pencabutan undangan tamu buatan anggota itu (N-18) |
| `guest_pass_sweep` | 5 menit | Tutup undangan tamu yang `valid_until` sudah lewat |
| `bill_run_resume` | 5 menit | Lanjutkan bill run `issuing` yang terhenti |
| `invariants_nightly` | 02:30 waktu kawasan | I-01..I-24 → `pd_dq_findings` |
| `retention_purge` | Harian | Mengisi `purge_after`; TTL menghapus. Dokumen uang ditandai *legal hold* |

---

## 6. Model data MVP

### 6.1 Konvensi umum

- **Field wajib di setiap dokumen estate:** `id` (uuid4 str), `org_id`, `version` (int), `created_at`, `created_by` (`{type, id}`), `updated_at`.
- **Field tambahan:** `estate_id` untuk koleksi berscope kawasan (I-03). `household_id` + `unit_id` untuk dokumen milik rumah tangga, dan keduanya harus cocok dengan rumah tangganya. `book_id` untuk semua dokumen uang.
- **Uang:** `int` rupiah (`long` di BSON). Tidak ada float.
- **Rahasia/PII sensitif:** `*_hmac`, `*_hash`, `*_enc` + `*_masked`. Tidak ada field bernama `code`/`pin`/`otp` yang berisi nilai polos (I-13).
- **Kartu desain** per koleksi di `design_card.md` (R5 §5.2): pemilik, penulis status, invarian, indeks, retensi, PII, dan uji wajib.

### 6.2 Koleksi

Semua indeks diawali `org_id`, tetapi tabel di bawah menuliskannya tanpa `org_id`. Pengecualian: hash token (`token_hash`, `refresh_hash`, `invite.token_hash`) dan `dedup_key`, yang unik global.

**A. Kawasan, operator, buku, staf**

| Koleksi | Field kunci | Indeks unik/parsial | Catatan |
|---|---|---|---|
| `estates` | `project_id`, `code`, `name`, `kind`, `timezone` (IANA, bawaan `Asia/Jakarta`), `status` (`setup`/`active`/`archived`), `go_live_period` (DD-28), `escalation_contacts[]{id, name, phone_e164, kind: on_call_manager/estate_emergency, user_id?, order}` (DD-30), `settings` (batas, aturan jatuh tempo, nomor darurat, retensi) | `(code)`; `(project_id)` | `setup→active` ditolak tanpa operator, buku, `go_live_period`, dan ≥ 1 kontak eskalasi. `settings` tervalidasi skema (DD-22) |
| `estate_scopes` | `estate_id`, `project_id`, `cluster_id?` (`null` = proyek utuh), `cluster_key` (= `cluster_id` atau `"*"`), `status` (`active`/`ended`), `valid_from`, `valid_to?` | parsial `(project_id, cluster_key)` bila `status = active` | DD-33. Bentrok proyek-utuh vs cluster dicegah penulis: transaksi menaikkan `version` dokumen kunci per proyek (`estate_scope_locks`, unik `(project_id)`), sehingga dua penulisan bersamaan saling konflik |
| `estate_operators` | `kind`, `legal_name`, `tax_profile{is_pkp, pkp_since?, npwp_masked, npwp_enc?}`, `bank_accounts[]{id, bank_code, number_masked, number_enc, holder_name, purpose}` | `(kind)` | Rekening `collection` ditampilkan ke warga (masked dan lengkap hanya untuk instruksi transfer). `tax_profile.is_pkp` menjadi nilai awal setelan pajak buku |
| `operator_terms` | `estate_id`, `operator_id`, `book_id`, `valid_from`, `valid_to?`, `scope_services[]`, `basis_doc{type, ref, file_id}` | parsial `(estate_id)` bila `valid_to = null` | Satu operator aktif per kawasan |
| `ledger_books` | `operator_id`, `estate_id`, `code`, `currency='IDR'`, `period_locked_until?`, `tax_settings{is_pkp, price_includes_ppn, ppn_rate_bp, dpp_method (bawaan `nilai_lain_11_12`), effective_from}`, `status` | `(code)` | Buku IPL terpisah (D-01/D-02). Perubahan `tax_settings` berlaku mulai periode berikutnya (DD-32) |
| `estate_staff_assignments` | `estate_id`, `user_id`, `roles[]` (`satpam`/`pengelola_admin`/`pengelola_finance`/`teknisi_kawasan`), `valid_from`, `valid_until?`, `status` | parsial `(estate_id, user_id)` bila `status=active` | |
| `security_posts` | `estate_id`, `name`, `phone_e164` (nomor pos, boleh publik ke warga) | `(estate_id, name)` | |
| `security_shifts` | `estate_id`, `post_id`, `user_id`, `starts_at`, `ends_at`, `status` (`planned`/`on_duty`/`ended`/`missed`), `checked_in_at?` | `(estate_id, status, starts_at)` | `require_on_duty` |

**B. Identitas, kepemilikan, rumah tangga** (R5 §6.1-B)

| Koleksi | Field kunci | Indeks unik/parsial | Catatan |
|---|---|---|---|
| `persons` | `full_name`, `phone_e164?`, `email?`, `is_minor`, `birth_year?`, `guardian_person_ids[]`, `customer_id?`, `portal_user_id?`, `deceased_at?`, `merged_into?` | parsial `(phone_e164)` bila string dan `merged_into = null`; `(customer_id)` *sparse* | Validator: `is_minor ⇒ guardian_person_ids` tidak kosong (I-04/I-05) |
| `unit_ownerships` | `unit_id`, `estate_id`, `basis` (`bast_developer`/`ajb_resale`/`waris`/`hibah`/`lelang`/`koreksi`), `handover_id?`, `deal_id?`, `parties[]{person_id, role, share_pct?}`, `valid_from`, `valid_to?`, `status`, `evidence_file_ids[]`, `verified_by_user_id?` | parsial `(unit_id)` bila `status ∈ {active, disputed}`; `(handover_id)` *sparse* unik | `basis ≠ bast_developer` ⇒ bukti wajib + verifikasi pengelola |
| `households` | `estate_id`, `unit_id`, `unit_code`, `ownership_id`, `status` (`pending_activation`/`active`/`suspended`/`ended`), `occupancy`, `bill_to{type, person_id, name_snapshot}`, `bill_to_consent{by_person_id, at, evidence_file_id?}?`, `ipl_start_period`, `onboarding{source: bast_live/bast_backfill/manual, invite_batch_id?}`, `emergency_contacts[]` (≤ 10), `started_on`, `ended_on?`, `status_reason`, `status_event_id` | parsial `(unit_id)` bila `status ≠ ended`; `(estate_id, status)` | `ipl_start_period ≥ estates.go_live_period` (DD-28). `in_succession`/`pending_transfer`: P1 |
| `invite_batches` | `estate_id`, `household_ids[]`, `requested_by`, `status` (`draft`/`sending`/`sent`), `sent_count` | `(estate_id, status)` | Undangan rumah tangga hasil *backfill* hanya lewat batch (DD-28) |
| `household_members` | `household_id`, `estate_id`, `unit_id`, `person_id`, `role` (R5 §4.1), `resides`, `permissions[]`, `valid_from`, `valid_until?`, `lease_ref?`, `invite{status, token_hash, expires_at, invited_by_member_id, accepted_at?}`, `status` (`invited`/`active`/`revoked`/`expired`), `revoked_*`, `purge_after?` | parsial `(household_id, person_id)` bila `status ∈ {invited, active}`; `(person_id, status)`; `invite.token_hash` unik *sparse*; TTL `purge_after` | `tenant_*`/`helper` wajib `valid_until` |
| `occupancy_periods` | `household_id`, `unit_id`, `occupant_type`, `from`, `to?` | parsial `(unit_id)` bila `to = null` | |
| `consent_records` | `person_id`, `given_by_person_id`, `purpose`, `text_version`, `action`, `channel`, `evidence{ip_hash, device_id, file_id?}`, `at` | `(person_id, purpose, at)` | *Append-only* |
| `app_devices` | `portal_user_id`, `device_id`, `platform`, `name`, `refresh_hash`, `refresh_family`, `step_up_at?`, `last_seen_at`, `idle_expires_at`, `revoked_at?`, `revoked_by?` | `(portal_user_id, device_id)` unik; `(refresh_hash)` unik | |
| `estate_pending_links` | `handover_id`, `unit_id`, `project_id`, `cluster_id?`, `reason` (`no_scope`/`no_party_phone`/`conflict`), `resolved_at?` | `(handover_id)` unik | DD-23 |

**C. Tagihan dan uang** (R5 §6.1-C, dipersempit)

| Koleksi | Field kunci | Indeks unik/parsial | Catatan |
|---|---|---|---|
| `ipl_tariffs` | `book_id`, `estate_id`, `cluster_id?`, `unit_type_code?`, `components[]{code, label, basis, rate:int, tax_category}` (`tax_category` wajib), `effective_from` (period), `effective_to?`, `approval_ref{type, file_id}`, `approved_by` | `(book_id, effective_from)` | Tidak tumpang-tindih (cek di penulis). `rate` ditafsirkan sesuai `price_includes_ppn` buku (DD-32) |
| `bill_runs` | `book_id`, `estate_id`, `kind='ipl'`, `period`, `status` (`draft`/`issuing`/`issued`/`cancelled`), `planned_count`, `issued_count`, `total`, `issued_by` | parsial `(book_id, kind, period)` bila `status ≠ cancelled` | DD-13 |
| `resident_bills` | Sesuai R5: `book_id`, `estate_id`, `unit_id`, `household_id`, `number`, `kind` (`ipl`/`saldo_awal`), `period`, `bill_to`, `run_id?`, `tariff_id?`, `opening_import_id?`, `lines[]{code, label, amount, tax_category, dpp, ppn}`, `total`, `paid_amount`, `status` (`issued`/`partially_paid`/`paid`/`void`), `due_date`, `tax_reported_at?`, `tax_report_id?`, `void_*` | `(number)`; parsial `(household_id, kind, period)` bila `kind ∈ {ipl, saldo_awal}` dan `status ≠ void`; `(book_id, period, status)`; `(household_id, status, due_date)` | "Terlambat" diturunkan (R5 §2.6b). `kind=saldo_awal` = tunggakan sebelum go-live dari impor CSV (DD-28), tanpa PPN. Tidak ada `ipl` dengan `period < ipl_start_period`. `draft`/`written_off`/`denda`/`air`/`penyesuaian`: P1 |
| `estate_tax_reports` | `book_id`, `period`, `bill_ids[]` (kosong = seluruh periode), `tax_invoice_refs[]`, `requested_by`, `approved_by ≠ requested_by`, `status` (`submitted`/`approved`/`rejected`) | `(book_id, period, status)` | Saat disetujui, billing mengisi `resident_bills.tax_reported_at` (DD-32) |
| `estate_opening_balance_imports` | `book_id`, `estate_id`, `file_id`, `as_of_period`, `rows[]{household_id, unit_code, arrears_amount, credit_amount, note}`, `dry_run_report{matched, unmatched[], totals}`, `requested_by`, `approved_by ≠ requested_by`, `status` (`draft`/`validated`/`submitted`/`approved`/`posted`/`rejected`) | `(book_id, status)`; parsial `(book_id)` bila `status = posted` (sekali per buku) | DD-28. Posting per rumah tangga dalam satu transaksi masing-masing, idempoten lewat `source_event` |
| `estate_credit_notes` | `book_id`, `number` (`NK-IPL`), `household_id`, `adjusts_bill_id`, `amount > 0`, `tax_amount`, `reason`, `requested_by`, `approved_by ≠ requested_by`, `status` (`submitted`/`approved`/`rejected`), `credit_entry_id?`, `ledger_entry_id?` | `(number)` unik; `(adjusts_bill_id)` | Σ nota disetujui per tagihan ≤ `total` tagihan |
| `estate_payment_proofs` | `book_id`, `household_id`, `submitted_by_member_id`, `file_id`, `file_sha256`, `claimed_amount`, `claimed_paid_on`, `sender_name`, `to_account_id`, `note_bill_ids[]`, `status` (`submitted`/`verified`/`rejected`/`withdrawn`), `reject_reason?`, `payment_id?` | parsial `(book_id, file_sha256)` bila `status ≠ withdrawn`; `(household_id, status)` | Bukti = klaim, bukan uang (`B/payment_intake.py`) |
| `estate_payments` | `book_id`, `estate_id`, `household_id`, `source` (`manual_proof`/`office_entry`), `proof_id?`, `channel` (`bank_transfer`/`cash`), `bank_account_id`, `gross_amount`, `received_on` (date), `recorded_at`, `payer{name}`, `allocated_amount`, `credited_amount`, `refunded_amount`, `status` (`recorded`/`reversal_requested`/`reversed`), `reversal{requested_by, approved_by, reason}?`, `receipt_id`, `ledger_entry_ids[]` | `(proof_id)` unik *sparse*; `(household_id, received_on)` | DD-10. Fakta tidak ditolak |
| `estate_payment_allocations` | `payment_id?` / `credit_entry_id?` (salah satu wajib), `bill_id`, `amount > 0`, `component='principal'`, `reversed_at?` | `(bill_id)`; `(payment_id)` | |
| `household_credit_accounts` | `household_id`, `book_id`, `balance ≥ 0`, `seq` | `(household_id, book_id)` unik | CAS `seq` (I-08) |
| `household_credit_entries` | `household_id`, `book_id`, `seq`, `delta ≠ 0`, `reason` (`opening_balance`/`overpayment`/`late_payment`/`credit_note`/`void_reallocation`/`applied_to_bill`/`refund`/`refund_failed_return`/`payment_reversal`), `ref{type, id}` | `(household_id, book_id, seq)` unik | *Append-only* |
| `estate_receipts` | `book_id`, `number`, `payment_id`, `household_id`, `unit_id`, `amount`, `allocations_snapshot[]`, `credited_amount`, `status` (`issued`/`cancelled_by_reversal`), `pdf_file_id?` | `(number)`; `(payment_id)` unik | |
| `household_refund_destinations` | `household_id`, `book_id`, `bank_code`, `number_enc`, `number_masked`, `holder_name`, `requested_by_member_id`, `step_up_method` (`otp`/`staff_code`), `staff_code_issued_by?`, `approved_by?` (≠ penerbit kode staf), `approved_at?`, `usable_from?` (= `approved_at` + 24 jam), `status` (`pending_approval`/`active`/`rejected`/`replaced`) | parsial `(household_id, book_id)` bila `status = active` | DD-31. Tujuan baru menggantikan yang lama hanya setelah disetujui |
| `estate_refunds` | `book_id`, `household_id`, `amount`, `reason`, `destination_id`, `destination_snapshot{bank_code, number_masked, holder_name}`, `requested_by`, `approved_by ≠ requested_by`, `status` (`requested`/`approved`/`paid`/`failed`/`rejected`), `evidence_file_id?` | `(household_id, status)` | Dana dari kredit, bukan dari satu pembayaran. Ditolak bila tujuan tidak `active` atau `usable_from > now` |
| `estate_accounts` | `book_id`, `code`, `name`, `class`, `subtype`, `is_active` | `(book_id, code)` unik | Diisi dari templat (§6.5) |
| `estate_ledger_entries` | `book_id`, `number`, `entry_date`, `period`, `original_date?`, `source_event`, `lines[]{account_id, debit, credit, household_id?}`, `reverses_entry_id?`, `reversed_by_entry_id?`, `memo`, `posted_by` | `(book_id, source_event)` unik; `(book_id, period)`; `(book_id, "lines.account_id", entry_date)` | *Append-only*; seimbang (I-09) |
| `estate_expenses` | `book_id`, `number`, `category`, `amount`, `paid_on`, `pay_from_account_id`, `vendor_name`, `file_ids[]` (≥ 1), `requested_by`, `approved_by ≠ requested_by`, `status` (`submitted`/`approved`/`rejected`/`reversed`), `ledger_entry_id?` | `(book_id, status)`; `(number)` unik | *Maker-checker* |

**D. Keamanan** (R5 §6.1-D + C §4.3)

| Koleksi | Field kunci | Indeks unik/parsial | Catatan |
|---|---|---|---|
| `guest_passes` | `estate_id`, `household_id`, `unit_id`, `created_by_member_id`, `guest_name`, `guest_phone_enc?`, `purpose`, `valid_from`, `valid_until`, `max_uses` (bawaan 1), `use_count`, `code_hmac`, `code_hint` (2 karakter terakhir), `status` (`active`/`revoked`/`closed`), `anomaly[]`, `purge_after?` | parsial `(estate_id, code_hmac)` bila `status = active`; `(household_id, status)`; TTL `purge_after` | Kode 6 karakter dari alfabet tanpa huruf/angka mirip, CSPRNG (DD-15) |
| `gate_devices` | `estate_id`, `post_id`, `kind='guard_phone'`, `token_hash`, `paired_by`, `last_seq`, `last_sync_at`, `clock_offset_ms`, `revoked_at?` | `(token_hash)` unik; `(estate_id)` | |
| `gate_events` | `estate_id`, `post_id`, `device_id`, `device_seq`, `client_event_id`, `kind` (`guest_check_in`/`walk_in`/`delivery`/`vehicle_note`), `guest_pass_id?`, `household_id?`, `guest_name?`, `reason?`, `device_time`, `received_at`, `recorded_by_user_id`, `anomaly[]`, `purge_after` | `(device_id, device_seq)` unik; `(client_event_id)` unik; `(household_id, received_at)` | Retensi 90 hari (D-09) |
| `sos_events` | `estate_id`, `household_id`, `unit_code`, `type` (`kemalingan`/`kebakaran`/`medis`/`lainnya`), `sent_by_member_id`, `status` (`sent`/`accepted`/`resolved`/`cancelled`/`false_alarm`), `accepted_by_user_id?`, `on_duty_snapshot[]`, `guard_channel` (`in_app`/`wa_real`/`wa_simulated`/`wa_failed`), `escalations[]{at, contact_id, channel, result: sent/failed/not_delivered_simulated}`, `resolution_note?`, `purge_after` | parsial `(household_id)` bila `status ∈ {sent, accepted}` (I-16); `(estate_id, status, created_at)` | Tanpa detail medis. `response_state` (`waiting`/`accepted`/`no_responder`) diturunkan saat dibaca (DD-30) |

**E. Komunikasi**

| Koleksi | Field kunci | Indeks | Catatan |
|---|---|---|---|
| `estate_announcements` | `estate_id`, `title`, `body`, `audience{scope: all/cluster/role, values[]}`, `status` (`draft`/`published`/`withdrawn`), `published_at?`, `expires_at?`, `author_user_id` | `(estate_id, status, published_at)` | Pengganti `audienceFor`/`isForMode` di klien |
| `resident_notifications` | `portal_user_id`, `household_id?`, `kind`, `title`, `body`, `ref{type, id}`, `read_at?`, `purge_after` | `(portal_user_id, read_at, created_at)`; TTL | Fan-out per izin saat event diproses |
| `complaints` (legacy, diperluas) | + `estate_id`, `household_id`, `responsible`, `reporter_person_id`, `rating?` | legacy | Penulis tunggal: modul legacy (DD-17) |

**F. Kepatuhan dan mitra**

| Koleksi | Field kunci | Indeks | Catatan |
|---|---|---|---|
| `access_audit_logs` | `actor{type, id}`, `action` (`reveal_phone`/`export`/`view_receipt_other`/`staff_login_code`), `target{type, id}`, `reason`, `at`, `ip_hash`, `purge_after` | `(target.id, at)`; TTL (2 tahun) | *Append-only* |
| `data_subject_requests` | `person_id`, `type`, `status`, `due_at`, `handled_by`, `outcome`, `legal_hold_refs[]` | `(status, due_at)` | Registri PDP lain berupa dokumen organisasi sampai P1 |
| `partner_portal_access` | `agent_id`, `portal_user_id`, `status` (`active`/`revoked`), `granted_by`, `granted_at` | parsial `(agent_id)` bila `active`; parsial `(portal_user_id)` bila `active` | |
| `partner_applications` | `full_name`, `phone_e164`, `bank{bank_code, number_enc, number_masked, holder_name}`, `ip_hash`, `status` (`submitted`/`approved`/`rejected`), `linked_agent_id?`, `decided_by?` | parsial `(phone_e164)` bila `submitted` | Tanpa sandi dan tanpa login (DD-29). Persetujuan menautkan/membuat agen, memberi akses, membuat `portal_users`, dan mengirim undangan |

**Tidak dibuat di MVP:** `payment_intents`, `payment_provider_events`, `clearance_letters`, `operator_handovers`, `polls*`, `facilities*`, `renovations`, `patrol_*`, `processing_activities`/`vendor_processors`/`breach_incidents` (dokumen organisasi dulu).

### 6.3 Invarian

| ID | Invarian (asal) | Ditegakkan oleh | Diperiksa |
|---|---|---|---|
| I-01 | ≤ 1 kepemilikan aktif/sengketa, ≤ 1 rumah tangga tidak-berakhir, ≤ 1 hunian terbuka per unit (R5) | Indeks unik parsial | Malam |
| I-02 | `households.ownership_id` aktif dan unitnya cocok (R5) | Penulis identity | Malam |
| I-03 | Dokumen estate membawa `org_id` + `estate_id`; `household_id`/`unit_id` cocok (R5) | Validator + `TenantRepo` | Malam |
| I-04 | Izin anggota ⊆ batas peran; `minor` tanpa akun kecuali ada persetujuan wali (R5) | Penulis identity | Malam |
| I-05 | `persons.customer_id` hanya untuk pihak `customers` (R5, C-B01) | Penulis identity | Malam |
| I-06 | `paid_amount` = Σ alokasi aktif ≤ `total`; status diturunkan dari `paid_amount` (R5) | Penulis billing (CAS `version`) | Malam + uji properti |
| I-07 | `gross_amount` = `allocated_amount` + `credited_amount` + `refunded_amount`, dan sama dengan Σ alokasi + Σ entri kredit asal pembayaran (R5, disesuaikan) | Penulis payments | Malam |
| I-08 | Saldo kredit ≥ 0 per buku; hanya untuk rumah tangga dan buku yang sama; `balance` = Σ `delta` (R5) | CAS `seq` | Malam |
| I-09 | Setiap entri seimbang; `source_event` unik per buku; tidak ada tulisan ke periode terkunci; koreksi hanya lewat pembalikan (R5) | Indeks + penulis ledger | Malam |
| I-10 | Saldo akun 1201 = Σ sisa tagihan terbuka (termasuk `saldo_awal`); saldo 2101 = Σ saldo kredit (termasuk entri `opening_balance`) (R5, DD-28) | — | Malam (kritis) |
| I-13 | Tidak ada kode/OTP/PIN/token polos; rekening terenkripsi + masked (R5) | Validator (field terlarang) + G7 | Tinjauan |
| I-14 | `period`/`*_date` dalam zona kawasan; `*_at` Date UTC (R5) | Validator pola + `bizdate` + G11 | Uji |
| I-15 | `valid_until − valid_from` ≤ batas; `use_count ≤ max_uses` kecuali ada `anomaly` (R5) | Penulis security | Malam |
| I-16 | ≤ 1 SOS `sent`/`accepted` per rumah tangga (R5) | Indeks unik parsial | — |
| I-17 | Setiap transisi punya riwayat dengan aktor (R5) | `transitions.py` | Malam |
| I-18 | Bukti `verified` ⇔ ada `estate_payments` dengan `proof_id` itu (baru) | Satu transaksi | Malam |
| I-19 | Setiap pembayaran `recorded` punya tepat satu kuitansi `issued`; setiap `reversed` punya kuitansi `cancelled_by_reversal` (baru) | Satu transaksi | Malam |
| I-20 | Setiap tagihan/pembayaran/nota kredit/pemakaian kredit/refund/pengeluaran punya entri ledger dengan `source_event` yang cocok, dan sebaliknya (baru) | Satu transaksi | Malam (kritis) |
| I-21 | Setiap BAST `issued` di unit yang tercakup `estate_scopes` aktif memiliki rumah tangga atau `estate_pending_links` (baru) | Hook legacy + `handover_reconcile` | 15 menit |
| I-22 | Tidak ada tagihan `ipl` dengan `period < households.ipl_start_period`, dan `ipl_start_period ≥ estates.go_live_period` (baru, DD-28) | Penulis billing/identity | Malam |
| I-23 | Setiap cluster atau proyek utuh ada di paling banyak satu `estate_scopes` aktif (baru, DD-33) | Indeks + kunci per proyek | Malam |
| I-24 | Refund hanya ke tujuan `active` dengan `usable_from ≤` waktu persetujuan refund; kawasan `active` punya ≥ 1 kontak eskalasi (baru, DD-30/DD-31) | Penulis payments/identity | Malam |

I-11 dan I-12 (intent/PJP) berlaku saat gateway masuk (P1).

### 6.4 Mesin status dan penulis tunggal

| Entitas.field | Penulis tunggal | Transisi sah | Pemicu |
|---|---|---|---|
| `unit_ownerships.status` | `estate/identity/service.py` | `pending_verification→active`, `active→ended`, `active↔disputed` | `handover.issued`, verifikasi pengelola |
| `households.status` | identity | `pending_activation→active` (pemilik menerima undangan), `pending_activation/active→suspended` (`handover.cancelled`, pengelola), `suspended→active` (BAST terbit ulang untuk pihak sama, pengelola), `*→ended` (kepemilikan berakhir) | outbox, pengelola |
| `household_members.status` | identity | `invited→active/expired`, `invited→revoked`, `active→revoked/expired` | undangan, penyapu, pemilik, pengelola |
| `bill_runs.status` | `estate/billing/service.py` | `draft→issuing→issued`, `draft→cancelled` | pengelola, job |
| `resident_bills.status` | billing | `issued↔partially_paid↔paid` (hanya dari alokasi/pembalikan), `issued→void` (hanya bila `paid_amount=0` dan PPN belum dilaporkan) | payments memanggil fungsi billing di transaksi yang sama |
| `estate_credit_notes.status` | billing | `submitted→approved/rejected` | *maker-checker* |
| `estate_tax_reports.status` (+ `resident_bills.tax_reported_at`) | billing | `submitted→approved/rejected` | *maker-checker* (DD-32) |
| `estates.status` | identity | `setup→active` (syarat DD-30, §6.2), `active→archived` | pengelola org |
| `estate_scopes.status` | identity | `active→ended` | pengelola org (DD-33) |
| `invite_batches.status` | identity | `draft→sending→sent` | pengelola, job |
| `household_refund_destinations.status` | payments | `pending_approval→active/rejected`, `active→replaced` | warga (*step-up*), pengelola (DD-31) |
| `estate_opening_balance_imports.status` | ledger | `draft→validated→submitted→approved→posted`, `submitted→rejected` | pengelola keuangan (*maker-checker*), job posting |
| `estate_payment_proofs.status` | `estate/payments/service.py` | `submitted→verified/rejected/withdrawn` | pengelola, warga |
| `estate_payments.status` | payments | `recorded→reversal_requested→reversed`, `reversal_requested→recorded` (ditolak) | pengelola keuangan (*maker-checker*) |
| `estate_refunds.status` | payments | `requested→approved→paid/failed`, `requested→rejected` | *maker-checker* |
| `estate_expenses.status` | `estate/ledger/service.py` | `submitted→approved/rejected`, `approved→reversed` | *maker-checker* |
| `estate_ledger_entries` | ledger | *append-only* | fungsi `post(session, source_event, lines)` dipanggil penulis lain |
| `guest_passes.status` | `estate/security/service.py` | `active→revoked/closed` (`closed` saat `use_count = max_uses` atau lewat `valid_until`) | warga, satpam, penyapu |
| `sos_events.status` | security | `sent→accepted→resolved/false_alarm`, `sent→cancelled` | warga, satpam |
| `security_shifts.status` | security | `planned→on_duty→ended`, `planned→missed` | satpam, penyapu |

Alokasi mengubah `resident_bills.paid_amount`/`status` lewat **fungsi milik billing** (`billing.apply_allocation(session, bill, amount)`), bukan dengan `$set` dari payments. G4 memeriksa ini.

### 6.5 Aliran uang dan posting ledger

**Bagan akun templat per buku:**

| Kode | Nama | Kode | Nama |
|---|---|---|---|
| 1101 | Bank (per rekening `collection`) | 2103 | PPN keluaran |
| 1102 | Kas tunai | 3101 | Saldo awal |
| 1201 | Piutang IPL | 4101 | Pendapatan IPL |
| 2101 | Titipan warga (kredit) | 4102 | Pendapatan denda (P1) |
| 2102 | Utang refund | 51xx | Beban per kategori (keamanan, kebersihan, sampah, PJU, taman, perbaikan, administrasi, lainnya) |

**Posting.** Setiap baris di tabel ini adalah satu transaksi.

| Peristiwa | Dokumen yang berubah | Jurnal (`source_event`) |
|---|---|---|
| Tagihan terbit | `resident_bills` (+ nomor), `bill_runs.issued_count`, outbox `bill.issued` | Dr 1201 / Cr 4101 (+ Cr 2103 hanya bila buku `is_pkp` dan `tax_category=ppn_service`; DPP dan PPN dihitung menurut `tax_settings` buku, termasuk `price_includes_ppn`) — `bill_issued:{bill_id}` |
| Saldo awal rumah tangga (impor disetujui; DD-28) | tunggakan → `resident_bills` `kind=saldo_awal`; titipan → entri kredit `opening_balance` (+) + CAS akun kredit | Tunggakan: Dr 1201 / Cr 3101; titipan: Dr 3101 / Cr 2101 — `opening_balance:{import_id}:{household_id}` |
| Tandai sudah dilaporkan pajak | `estate_tax_reports` `→approved`; `resident_bills.tax_reported_at` | Tanpa jurnal |
| Bukti diverifikasi (jumlah diterima = X) | proof CAS `submitted→verified`; `estate_payments` (`gross=X`); alokasi tertua-dulu ke tagihan terbuka rumah tangga itu (lewat billing); sisa → `household_credit_entries` `overpayment` + CAS `household_credit_accounts`; kuitansi `KWT-IPL`; outbox `payment.recorded`; kunci idempotensi selesai | Dr 1101 X / Cr 1201 (Σ alokasi) / Cr 2101 (sisa) — `payment:{payment_id}` |
| Pembayaran di kantor | Sama seperti di atas, tanpa proof (`source=office_entry`, tunai → 1102) | Sama |
| Kredit dipakai (otomatis saat tagihan terbit, bila ada saldo) | entri kredit `applied_to_bill` (−), alokasi `credit_entry_id` | Dr 2101 / Cr 1201 — `credit_apply:{entry_id}` |
| Void tagihan (`paid_amount = 0`) | bill CAS → `void` | Pembalikan entri `bill_issued` — `bill_void:{bill_id}` |
| Nota kredit disetujui (DD-12) | `estate_credit_notes` `submitted→approved`; entri kredit `credit_note` (+); kredit langsung dipakai tertua-dulu | Dr 4101 (+ Dr 2103) / Cr 2101 — `credit_note:{id}`; lalu `credit_apply` |
| Pembalikan pembayaran (bukti salah, transfer dibatalkan bank; N-09) | payment `reversal_requested→reversed` (penyetuju ≠ pengaju); alokasi `reversed_at`; tagihan dibuka lagi lewat billing; entri kredit `payment_reversal` (−) sebesar `credited_amount` (bila saldo kurang, sisa menjadi temuan DQ dan tugas pengelola); kuitansi `cancelled_by_reversal`; proof tetap `verified` + catatan | Pembalikan entri `payment:{id}` — `payment_reversal:{id}` |
| Refund disetujui | `estate_refunds` `requested→approved` (hanya ke tujuan `active` yang lewat masa tunggu; DD-31); entri kredit `refund` (−) | Dr 2101 / Cr 2102 — `refund_approved:{id}` |
| Refund dibayar | `approved→paid` + bukti transfer | Dr 2102 / Cr 1101 — `refund_paid:{id}` |
| Refund gagal | `approved→failed`; entri kredit `refund_failed_return` (+) | Dr 2102 / Cr 2101 — `refund_failed:{id}` |
| Pengeluaran disetujui | `estate_expenses` `submitted→approved` | Dr 51xx / Cr 1101 atau 1102 — `expense:{id}` |
| Saldo awal kas/bank (sekali per buku) | — | Dr 1101/1102 / Cr 3101 — `opening:{book_id}` |
| Kunci periode | `ledger_books.period_locked_until` (CAS) | Posting ke periode terkunci → `entry_date` = hari pertama periode terbuka, `original_date` = tanggal asli (R1 §9.4) |

Aturan tambahan:
- **Fakta tidak ditolak.** Bukti untuk tagihan yang sudah lunas atau di-void tetap bisa diverifikasi; uangnya menjadi kredit (`late_payment`).
- **Laporan kas** (`getCashReport`) = mutasi akun 1101/1102 dari ledger, dengan saldo awal. Tidak disimpan terpisah.
- **Laporan piutang** = Σ tagihan terbuka per rumah tangga, termasuk `saldo_awal` (dicocokkan dengan I-10).
- **Saldo awal** wajib melewati laporan *dry-run* (rumah tangga cocok/tidak cocok, total tunggakan dan titipan) sebelum diajukan. Total impor harus sama dengan angka yang disetujui akuntan.

---

## 7. Permukaan API

Kolom **Idem** = `Idempotency-Key` wajib. Kolom **Fungsi prototipe** = fungsi `P/services/api/*` yang dilayani.

### 7.1 Auth dan akun (`/api/resident/v1`)

| Endpoint | AuthZ | Idem | Fungsi prototipe |
|---|---|---|---|
| `GET /app-config` (`demo_allowed`, `estate_enabled`, nomor darurat) | publik | — | `lib/host.js`, launcher (mode demo/live) |
| `POST /auth/otp/request` | publik; batas laju P0; respons seragam; OTP hanya terkirim bila `portal_users` ada (DD-29) | — | `session.requestOtp` |
| `POST /auth/otp/verify` (+ `device{id, platform, name}`) | publik; OTP atau kode staf | — | `session.verifyOtp` |
| `POST /auth/refresh` · `POST /auth/logout` | cookie perangkat | — | `session.logout` |
| `POST /auth/step-up/request` · `/verify` (OTP atau kode staf; DD-31) | akun | — | (baru) |
| `POST /auth/buyer-token` | akun + `buyer_eligible` | — | `session.setPersona('buyer')` |
| `GET /me` (kemampuan: pembeli/warga/mitra; daftar rumah tangga) | akun | — | `session.homePathFor`, `setPersona` |
| `GET /me/devices` · `DELETE /me/devices/{did}` | akun (perangkat sendiri) | — | (baru; `account.listDevices` = IoT, tetap demo) |
| `GET /me/invitations` · `POST /invitations/{iid}/accept` (+ persetujuan) | akun, nomor cocok, token valid | ✓ | `resident.completeOnboarding` (`prepare` = validasi klien) |
| `GET /me/notifications` · `POST /me/notifications/{nid}/read` · `POST /me/notifications/read-all` | akun | — | `account.listNotifications/markRead/markAllRead` |

### 7.2 Warga (`/api/resident/v1/households/{hid}`)

| Endpoint | AuthZ (`require_member`) | Idem | Fungsi prototipe |
|---|---|---|---|
| `GET /home` | anggota | — | `resident.getResidentHome` (iplDue, pengumuman, pos jaga). Kartu pintu/kamera/energi tidak ada di respons → demo |
| `GET /security-contacts` | anggota | — | `resident.guardsOnDutyAt` (nama depan satpam bertugas + nomor pos) |
| `GET /members` | anggota | — | `account.listFamily` |
| `POST /members` (undang) | `members.manage` + *step-up* + batas 10 | ✓ | `account.inviteFamily` |
| `PATCH /members/{mid}` (persempit izin, `valid_until`) | `members.manage` + *step-up* | ✓ | `account.inviteFamily` (opsi akses) |
| `DELETE /members/{mid}` | `members.manage` + *step-up* | ✓ | (baru) |
| `GET/PUT /emergency-contacts` | anggota / `members.manage` | ✓ (PUT) | `sos.listContacts/saveContact/removeContact` |
| `GET /bills` · `GET /bills/{bid}` | `bills.view` | — | `bills.listBills` |
| `GET /payment-instructions` | `bills.view` | — | `payments.PAY_METHODS` (live: transfer + unggah bukti saja) |
| `POST /payment-proofs/files` (gambar/PDF ≤ 8 MB) | `bills.pay` | ✓ | `payments.startPayment` |
| `POST /payment-proofs` · `GET /payment-proofs` · `POST /payment-proofs/{pid}/withdraw` | `bills.pay` / `bills.view` | ✓ | `payments.confirmPayment` (live: "menunggu verifikasi", bukan lunas) |
| `GET /receipts` · `GET /receipts/{rid}` · `GET /receipts/{rid}/pdf` | `bills.view` | — | `bills.listReceipts` |
| `GET /credit` · `POST /refund-requests` (ke tujuan `active` saja) | `bills.view` / `bills.pay` | ✓ | (baru; pengganti top-up) |
| `GET /refund-destinations` · `POST /refund-destinations` | `bills.pay` + *step-up*; tujuan baru menunggu persetujuan pengelola + 24 jam (DD-31) | ✓ | (baru) |
| `GET /guest-passes` · `POST /guest-passes` · `DELETE /guest-passes/{gid}` · `POST /guest-passes/{gid}/rotate` | `guests.invite` + rumah tangga `active` + batas | ✓ | `security.createGuestPass/guestPassStatus/revokeGuestPass` |
| `GET /gate-events` | `guests.invite` | — | `useProto(s.security.gateLog)` |
| `GET /sos/active` · `POST /sos` · `POST /sos/{sid}/cancel` | `sos.send` | ✓ | `sos.activeSos/sendSos/cancelSos`. Respons membawa `response_state` dan `call_options[]` (pos/satpam bertugas, nomor darurat kawasan, 112). `no_responder` bila: tidak ada satpam bertugas, kanal satpam/eskalasi tersimulasi atau gagal, atau 60 detik tanpa penerimaan (DD-30). Aplikasi memeriksa ulang tiap 5 detik selama SOS aktif |
| `GET /announcements` | anggota | — | `community.listAnnouncements`, `account.audienceFor/isForMode` |
| `GET /complaints` · `POST /complaints` · `GET /complaints/{cid}` · `POST /complaints/{cid}/confirm` | anggota | ✓ (POST) | `care.listTickets/createTicket/advanceTicket(view)/confirmTicket`, `tickets.insertTicket` |

### 7.3 Satpam (`/api/guard/v1`)

| Endpoint | AuthZ | Idem | Fungsi prototipe |
|---|---|---|---|
| `GET /me` (assignment, sif hari ini) | staf + assignment `satpam` | — | `guard.GUARD_NAME` |
| `POST /devices/pair` | staf + kode pasang | ✓ | (baru) |
| `POST /estates/{eid}/shifts/{sid}/check-in` · `/check-out` | assignment + perangkat | ✓ | (baru) |
| `POST /estates/{eid}/guest-checks/verify` (`code`) | `require_on_duty`; ≤ 30/menit/perangkat | — | `guard.normalizeCode` + verifikasi |
| `POST /estates/{eid}/guest-checks/check-in` (`pass_id`, `client_event_id`) | `require_on_duty` | ✓ (`client_event_id`) | `guard.checkInGuest` |
| `POST /estates/{eid}/gate-events:sync` (batch `device_seq`) | `require_on_duty` + perangkat | per `(device_id, device_seq)` | `guard.checkInGuest` (tamu tanpa undangan, `GUEST_REASONS`) |
| `GET /estates/{eid}/sos?status=open` | `require_on_duty` | — | layar SOS satpam (`useProto(s.sos)`) |
| `POST /estates/{eid}/sos/{sid}/accept` · `/resolve` (`resolved`/`false_alarm`) | `require_on_duty`; CAS (409 untuk yang kalah) | ✓ | `sos.acceptSos/resolveSos` |

### 7.4 Pengelola (`/api/manager/v1`)

| Endpoint | AuthZ | Idem | Fungsi prototipe |
|---|---|---|---|
| `POST /instance/estate-enable` · `/estate-disable` | peran org `owner`; *enable* ditolak bila `/api/estate/ready` merah (DD-25) | ✓ | (baru) |
| `POST /estates` · `PATCH /estates/{eid}` · cakupan (`estate_scopes`) · operator/terms/buku (+ `tax_settings`)/akun/rekening · `go_live_period` · daftar eskalasi · `POST /estates/{eid}/activate` | peran org `owner`/`admin`; *activate* butuh ≥ 1 kontak eskalasi (DD-28, DD-30, DD-32, DD-33) | ✓ | (baru, layar setup; operator pilot, rekening, dan PKP diisi di sini) |
| `GET /estates/{eid}/pending-links` · `POST /estates/{eid}/invite-batches` · `/invite-batches/{id}/send` | `pengelola_admin` | ✓ | (baru; undangan rumah tangga *backfill*, DD-28) |
| `PUT /estates/{eid}/staff` · `/posts` · `/shifts` | `pengelola_admin` | ✓ | (baru) |
| `POST /estates/{eid}/devices/pairing-codes` · `DELETE /devices/{did}` | `pengelola_admin` | ✓ | (baru) |
| `GET /estates/{eid}/households` · `GET /households/{hid}` | `pengelola_admin` | — | `manager.getManagerSummary` (bagian warga) |
| `POST /households/{hid}/suspend` · `/reinstate` · `PUT /households/{hid}/bill-to` (+ bukti persetujuan pemilik) | `pengelola_admin` | ✓ | (baru) |
| `POST /households/{hid}/members/{mid}/login-code` (`purpose` = `login`/`step_up`; alasan wajib untuk `step_up`) | `pengelola_admin`; dicatat `access_audit_logs`; `step_up` memicu notifikasi ke semua anggota pemilik (DD-31) | ✓ | PK-06 (kode staf P0) |
| `GET /estates/{eid}/refund-destinations?status=pending_approval` · `POST /refund-destinations/{id}/approve\|reject` | `pengelola_finance`; penyetuju ≠ penerbit kode staf | ✓ | (baru, DD-31) |
| `POST /estates/{eid}/ownerships` (dasar manual) · `/{oid}/verify` | `pengelola_admin` (verifikator ≠ pengaju) | ✓ | (baru) |
| `GET/POST /estates/{eid}/tariffs` | `pengelola_finance` | ✓ | (baru) |
| `POST /estates/{eid}/bill-runs` (draf + pratinjau) · `POST /bill-runs/{rid}/issue` · `/cancel` | `pengelola_finance` | ✓ | `manager.issueIplBills` |
| `GET /estates/{eid}/ipl-overview?period=` | `pengelola_*` | — | `manager.listIplPeriods/iplOverview/getIplOverview/periodLabel` |
| `POST /bills/{bid}/void` · `POST /bills/{bid}/credit-notes` · `POST /credit-notes/{id}/approve\|reject` | `pengelola_finance`; penyetuju nota ≠ pengaju | ✓ | (baru) |
| `GET /estates/{eid}/payment-proofs?status=` · `POST /payment-proofs/{pid}/verify` (jumlah diterima, tanggal, rekening) · `/reject` (alasan) | `pengelola_finance` | ✓ | (baru; pasangan `confirmPayment`) |
| `POST /estates/{eid}/office-payments` | `pengelola_finance` | ✓ | (baru) |
| `POST /payments/{pid}/reversal-request` · `/reversal-approve` · `/reversal-reject` | `pengelola_finance`, penyetuju ≠ pengaju | ✓ | (baru) |
| `GET /estates/{eid}/refunds` · `POST /refunds/{id}/approve\|reject\|mark-paid\|mark-failed` | `pengelola_finance`, *maker-checker* | ✓ | (baru) |
| `POST /books/{bk}/expenses` · `/expenses/{id}/approve\|reject\|reverse` | `pengelola_finance`, *maker-checker*, bukti wajib | ✓ | (baru) |
| `GET /books/{bk}/cash-report?from&to` · `/trial-balance` · `/ledger` · `POST /books/{bk}/lock-period` · `/opening-balance` (kas/bank) | `pengelola_finance` | ✓ (POST) | `bills.getCashReport` |
| `POST /books/{bk}/opening-balance-imports` (CSV → *dry-run*) · `/{id}/submit` · `/{id}/approve\|reject` | `pengelola_finance`; penyetuju ≠ pengaju (DD-28) | ✓ | (baru) |
| `POST /books/{bk}/tax-reports` (periode atau daftar tagihan) · `/tax-reports/{id}/approve\|reject` | `pengelola_finance`; penyetuju ≠ pengaju (DD-32) | ✓ | (baru) |
| `GET /estates/{eid}/summary` | `pengelola_*` | — | `manager.getManagerSummary` |
| `POST /estates/{eid}/reminders` | `pengelola_finance`; batas 1/rumah tangga/3 hari | ✓ | `manager.sendIplReminders` |
| `POST /estates/{eid}/announcements` · `/{aid}/publish` · `/withdraw` | `pengelola_admin` | ✓ | `manager.postAnnouncement` |
| `GET /estates/{eid}/complaints` · `POST /complaints/{cid}/assign` | `pengelola_admin`/`teknisi_kawasan` | ✓ | `manager.assignTicket`, `care.advanceTicket` |
| `GET /estates/{eid}/gate-events` · `/sos` (ekspor → `access_audit_logs`) | `pengelola_admin` | — | (baru) |
| `GET /estates/{eid}/health` (penghitung outbox `dead`/lag, kegagalan WA, temuan DQ, tugas) · `POST /outbox/{id}/retry` · `GET/POST /data-subject-requests` | `pengelola_admin` | ✓ (POST) | (baru; hanya peringatan, DD-26) |
| `GET /partner-applications` · `POST /partner-applications/{id}/approve\|reject` · `POST /agents/{aid}/partner-access` · `DELETE /partner-access/{id}` | staf dengan izin legacy `partners:edit` (lewat `staff_auth`) | ✓ | (baru; persetujuan/pemberian akses membuat `portal_users` dan mengirim undangan, DD-29) |

### 7.5 Mitra (`/api/partner/v1`)

| Endpoint | AuthZ | Fungsi prototipe |
|---|---|---|
| `POST /applications` (tanpa login dan tanpa sandi; respons seragam; batas laju per IP dan per nomor) | publik | `partner.checkAccount/checkPersonal/checkBank/registerPartner`. Hasilnya catatan pendaftaran, bukan akun; login baru bisa setelah staf menyetujui (DD-29) |
| `GET /home` | mitra | `partner.getPartnerHome` (tanpa poin/papan peringkat → demo), `partner.STAGES`, `balanceOf` (dari komisi) |
| `GET /catalog` | mitra | `partner.listCatalog` (proyeksi showroom `p28.public_unit`) |
| `GET /share-link` | mitra | `partner.shareLink`. URL dibangun server dari URL publik instance + kode agen. Atribusi `ref` di form showroom: P1 |
| `GET /referrals` | mitra | `partner.listReferrals` (`leads.partner_id`; nama disamarkan, tahap saja) |
| `GET /commissions` | mitra | `partner.getCommission` (`marketing_fees.agent_id`) |
| — | — | `partner.simulateKpr` tetap fungsi murni klien (kalkulator, berlabel "simulasi"); `requestPayout` demo |

Staf memproses pendaftaran dan memberi akses lewat endpoint pengelola di §7.4 (`partner-applications/{id}/approve`, `agents/{aid}/partner-access`). Kedua jalur itu satu-satunya cara identitas mitra lahir (DD-29).

### 7.6 Mode Pembeli → endpoint yang ada

| Fungsi prototipe | Endpoint |
|---|---|
| `buyer.getBuyerHome` | `GET /api/portal/overview` + `/me` |
| `buyer.listInstallments` | `GET /api/portal/payments` |
| `buyer.getProgress` | `GET /api/portal/progress` |
| `buyer.getPlotMap` | `GET /api/portal/site-plan` |
| `buyer.getKpr` | `GET /api/portal/kpr` |
| `buyer.getCancellation` | `GET /api/portal/cancellations` |
| `buyer.listDocuments`, `care.listHomeDocuments` | `GET /api/portal/documents`, `/handovers`, `/handovers/{hid}/pdf`, `/documents/{id}/pdf` |
| `bills.listReceipts` (pembeli) | `GET /api/portal/receipts`, `/receipts/{rid}/pdf` |
| bayar cicilan (bukti) | `POST /api/portal/payments/proof/upload` + `/payments/proof`, `GET /payments/submissions`; booking fee: `/booking-fee/proof` |
| `buyer.listQuestions/askQuestion` | `GET/POST /api/portal/complaints` (kategori dari `/api/portal/reference`) |
| `care.listWarranty/claimWarranty` | `GET /api/portal/warranty`, `POST/GET /api/portal/warranty/claims` |
| `buyer.getReferral/inviteFriend` | tetap demo |

### 7.7 Tetap demo (diberi label, tanpa endpoint)

`bills.getTopUpCatalog/createTopUp/topUpResult`; metode `payments` VA/QRIS/e-wallet/link WA; `security.doorStatus/unlockDoor/lockDoor/createAccessCode/revokeAccessCode/openGate`; bagian pintu/kamera/energi di `resident.getResidentHome`; `account.listDevices/getEnergy`; `guard.logPatrol`; `manager.listVendors/setVendorStatus`; `care.listRenovations/submitRenovation/listFacilities/listFacilityBookings/bookFacility`; `community` acara/grup/polling/produk/keranjang/checkout/pesanan/jasa; `partner.requestPayout`, poin, dan papan peringkat; `buyer.getReferral/inviteFriend`; `session.simulateBast/setLocation` (alat launcher).

---

## 8. Penyambungan frontend

### 8.1 Struktur layanan

| Path | Isi |
|---|---|
| `P/services/demo/*` | Kode `services/api/*` yang sekarang dipindah apa adanya. Fungsi yang menentukan kebenaran di klien diberi nama `demo*` (mis. `demoConfirmPayment`) |
| `P/services/live/*` | Klien `appApi` (axios) per konteks: `auth`, `household`, `billing`, `security`, `communication`, `guard`, `manager`, `partner`, `buyer` (memakai `portalClient`) |
| `P/services/api/*` | Fasad dengan nama fungsi yang sama dengan sekarang; memilih demo atau live berdasarkan mode. Layar tidak tahu sumbernya |
| `P/services/mode.js` | Mode aktif dari `GET /app-config`; disimpan di memori, tidak bisa diubah dari URL di host produksi |

### 8.2 Mode demo/live

- `GET /api/resident/v1/app-config` mengembalikan `demo_allowed = (DEMO_MODE = true) AND (host ∈ host prototipe)`, `estate_enabled`, versi API, nama kawasan, dan nomor darurat.
- `demo_allowed = false` → hanya live: launcher `/app/demo` tidak dirender, `PrototypeApp` hanya memuat rute live. Ini perubahan legacy #7. Gerbang host yang sebenarnya ada di `P/PrototypeApp.js:114` (`isPrototypeHost`) dan `:127` (alihkan ke `/`); `App.js:64` hanya impor *lazy* dan rute `/app/*` di `App.js:149` tidak memeriksa host. Jadi yang diubah adalah `PrototypeApp.js`: host non-demo tidak lagi dialihkan, tetapi mendapat rute live saja.
- `estate_enabled = false` → layar live menampilkan "Aplikasi penghuni belum aktif di kawasan ini". Mode Pembeli tetap bisa dipakai karena tidak bergantung pada estate.
- `demo_allowed = true` → layar awal menawarkan "Demo" (persona, data contoh) atau "Masuk" (live). Pilihan berlaku per tab dan ditandai pita di atas layar.
- Store demo (`rdg_proto_state`) tidak pernah dibaca dalam mode live. Data live tidak pernah ditulis ke localStorage.

### 8.3 Klien API dan sesi

- `appApi`: `baseURL = ${BACKEND_URL}/api`, `withCredentials` untuk cookie refresh. Token akses disimpan di memori (bukan localStorage).
- Saat 401: satu `refresh` bersamaan (*single-flight*, pola `F/services/apiClient.js`), lalu permintaan diulang sekali. Refresh gagal → layar login. Tidak ada respons = jaringan (Fase 35), bukan sesi mati.
- `Idempotency-Key` dibuat per **aksi pengguna** (uuid). Kunci yang sama dipakai ulang saat percobaan ulang otomatis atau manual sampai respons final. Lalu dibuang.
- Layar *step-up* muncul bila galat `step_up_required`, lalu aksi diulang dengan kunci yang sama.
- Mode Pembeli: setelah `POST /auth/buyer-token`, `portalClient` (`sipro_portal_token`) dipakai untuk `/api/portal/*`. Token itu dibuang saat keluar.
- Satpam dan pengelola memakai login staf yang ada (`apiClient`). Ponsel satpam menyimpan token perangkat setelah dipasangkan.

### 8.4 Data, galat, dan luring

- `P/lib/useLoad.js` di mode live diganti kueri react-query dengan kunci per sumber daya. Mutasi meng-*invalidate* kunci terkait.
- Bacaan `useProto(` untuk data (57 titik) diturunkan ke 0 lewat fasad. G15 membekukan jumlahnya dan hanya boleh turun. `useProto` tetap boleh untuk state UI demo.
- **Galat:** `problem+json` dipetakan ke pesan Indonesia per `code`, mis. `state_conflict` → "Data sudah berubah, muat ulang"; `replica_set_required`/`estate_not_ready`/`estate_disabled` → "Layanan sedang pemeliharaan".
- **SOS *fail-visible* (DD-30):** selama SOS aktif, layar memeriksa `response_state`. Bila `no_responder`, langsung tampil "belum ada petugas merespons" dengan tombol telepon ke pos/satpam bertugas, nomor darurat kawasan, dan 112. Tombol itu tetap tampil bila permintaan ke server gagal.
- **Luring:** baca → data cache dengan cap "terakhir diperbarui …"; tulis uang/undangan/keluhan → tombol nonaktif dengan alasan, tanpa antrean diam-diam; SOS luring → tombol `tel:` nomor pos dan nomor darurat dari `app-config` (cache).
- **Satpam luring:** verifikasi tamu tidak bisa (DD-14). Kejadian gerbang manual diantrekan di IndexedDB dengan `device_seq` dan disinkronkan saat daring.

### 8.5 Label demo di mode live

- Layar yang tetap demo (§7.7) tetap bisa dibuka.
- Layar itu menampilkan `DemoBanner` yang tidak bisa ditutup ("Contoh tampilan — belum tersedia").
- Datanya fixture hanya-baca.
- Setiap aksi membuka lembar "Belum tersedia — contoh saja" tanpa memanggil apa pun.

### 8.6 Tes yang mengunci perilaku demo (RC-5)

- `P/__tests__/payments.test.js:55-68` (tolak bayar kedua) dan `P/__tests__/security.test.js:90-104` (geofence gerbang) dipindah ke `__tests__/demo/` dan diberi nama "perilaku demo".
- Tes live menegaskan kebalikannya:
  - pembayaran kedua tidak ditolak, menjadi kredit;
  - gerbang tidak dibuka oleh klien.
- Tes fasad memastikan mode live tidak pernah memanggil `services/demo/*` (G15).

---

## 9. Platform T0 (replica set)

T0 **bukan** prasyarat rilis (DD-25). Versi yang memuat modul estate boleh dipasang di instance mana pun; tanpa replica set, estate tetap mati dan legacy berjalan seperti biasa. T0 wajib per instance hanya sebelum estate dinyalakan di instance itu. Urutan instance dan jendela pemeliharaan dipilih per instance di runbook (DD-34).

### 9.1 Runbook instance yang ada (`docs/engineering/runbooks/t0-replica-set.md`)

1. **Pra-cek.** Ruang disk ≥ 2× ukuran data + oplog. Versi image mongo:7. Jendela pemeliharaan instance ini dipilih dan diumumkan.
2. **Backup wajib berhasil.** `backup.sh` mode penuh. Gagal → runbook berhenti. (Perilaku `deploy/update.sh:40` tidak diubah oleh desain ini.)
3. **Hentikan backend.** Backend berhenti; mongo masih jalan.
4. **Dump akhir.** Dump akhir, uji restore ke DB sementara di mongo terpisah, lalu bandingkan jumlah dokumen per koleksi.
5. **Ubah compose mongo:** `--replSet rs0 --bind_ip_all --oplogSize 1024`; log ke stdout dengan rotasi driver `json-file` (bukan `/dev/null`); healthcheck menjalankan `rs.initiate({_id:'rs0', members:[{_id:0, host:'mongo:27017'}]})` secara idempoten dan baru sehat bila node `PRIMARY` dan bisa ditulis.
6. **Ubah koneksi backend:** `MONGO_URL=mongodb://mongo:27017/?replicaSet=rs0` (`deploy/compose.instance.yml:28`, `deploy/docker-compose.yml:24`).
7. **Nyalakan mongo.** Tunggu sehat, lalu jalankan transaksi uji (insert + abort di koleksi `pd_migration_runs`).
8. **Nyalakan backend.** Tunggu `/api/health` sehat (liveness legacy), lalu periksa `/api/estate/ready` = 200. Catat di `pd_migration_runs`.
9. **Nyalakan estate** (terpisah, boleh hari lain): peran org `owner` menyalakan `estate.enabled`; ditolak bila `/api/estate/ready` merah. `handover_reconcile` lalu mengisi rumah tangga dari BAST lama (DD-28).
10. **Rollback:** matikan `estate.enabled`; hapus `--replSet` dan `replicaSet` dari URL (data tetap terbaca), atau restore arsip langkah 4. Legacy tetap berjalan di kedua kasus.

### 9.2 Instance baru dan update

- `add_instance.sh` langsung membuat replica set. Estate tetap mati sampai dinyalakan.
- Healthcheck container dan `update.sh` (`deploy/update.sh:49`) tetap memakai `/api/health` (liveness legacy). `/api/estate/ready` tidak pernah menggagalkan container atau menghentikan rollout (DD-25).
- `update.sh` **tidak** menolak instance non-replica-set. Di instance itu estate mati dan rute estate menjawab 503.
- Disarankan kemudian (bukan MVP): autentikasi mongo dengan keyFile + pengguna per instance.

### 9.3 Dev, tes, CI

- Pengembang: `docker run mongo:7 --replSet rs0 --setParameter enableTestCommands=1`, lalu `rs.initiate` dengan host `localhost:27017`. README `B/tests_ai/README.md` dan dokumen dev diperbarui.
- `conftest` gagal cepat dengan pesan jelas bila server tidak berupa replica set.
- CI memakai service container yang sama. `enableTestCommands` diperlukan untuk `failCommand`.

### 9.4 Backup

- `mongodump --oplog --archive --gzip` (dump penuh; `--oplog` tidak bisa dipakai bersama `--db`). Restore: `mongorestore --oplogReplay --drop`.
- Retensi bertingkat: 14 harian, 8 mingguan, 6 bulanan.
- Uji restore otomatis mingguan ke DB sementara, dengan laporan jumlah dokumen.
- Data estate **hanya** dibackup lewat `mongodump --oplog` ini. Backup, restore, dan impor/ekspor di dalam aplikasi (P0 D8) mengecualikan semua koleksi estate (DD-27), sehingga restore legacy tidak pernah menimpa ledger atau rumah tangga. Instance yang belum T0 tidak punya data estate.

---

## 10. Aturan dan gerbang

### 10.1 AGENTS.md dan CLAUDE.md (akar repo)

`AGENTS.md` adalah sumber utama; `CLAUDE.md` hanya mengimpor `AGENTS.md` (`@AGENTS.md`) ditambah catatan alat. Garis besar `AGENTS.md`:
1. **Peta repo:** legacy vs `platform_data` vs `estate`; prototipe demo/live.
2. **Aturan keras**, masing-masing dengan rujukan ADR dan gerbangnya: kode baru hanya lewat `platform_data`; router tidak menyentuh `db`; status hanya lewat penulisnya; uang di dalam transaksi + `Idempotency-Key`; rupiah integer; tanggal bisnis di zona kawasan; tanpa rahasia bawaan dan tanpa `random` untuk kode; legacy hanya lewat adapter dan daftar tertutup; estate tidak boleh membuat legacy gagal (startup, healthcheck, rollout, BAST) dan alat data legacy tidak menyentuh koleksi estate; peringatan outbox/WA tidak memblokir rute; 404 untuk milik orang lain; data demo tidak masuk jalur live.
3. **Langkah wajib membuat koleksi/endpoint baru:** kartu desain → `CollectionSpec` → indeks → uji wajib (§10.8) → snapshot skema/OpenAPI.
4. **Cara menjalankan gerbang lokal** (`scripts/gates/run.sh`) dan tes dengan replica set.
5. **Ratchet:** baseline tidak boleh naik; cara menurunkannya.
6. **Hal yang perlu persetujuan penjaga data (KP-18):** koleksi baru, perubahan skema uang, perubahan daftar adapter/legacy.
7. **Larangan bagi agen:** mengubah baseline untuk meloloskan pelanggaran, mematikan gerbang, atau menulis ke koleksi legacy dari estate.

### 10.2 `docs/engineering/`

- `data-layer.md` (kontrak §5.3), `money.md`, `time.md`, `tenancy-and-authz.md`, `outbox-and-idempotency.md`, `testing.md`, `demo-vs-live.md`.
- `design-card-template.md`.
- `runbooks/` (T0, restore, outbox gagal, temuan DQ, insiden data pribadi 3×24 jam).

### 10.3 ADR (`docs/adr/`)

| No | Judul |
|---|---|
| 0001 | Tenancy: `org_id`/`estate_id` otomatis lewat repository; 404 untuk milik orang lain |
| 0002 | Replica set dan transaksi; *fail closed* |
| 0003 | Ledger kawasan double-entry, hanya pembalikan; buku terpisah per operator |
| 0004 | Tanggal bisnis di zona IANA kawasan; `*_at` Date UTC |
| 0005 | Uang: rupiah integer, basis poin, HALF_UP |
| 0006 | Satu penulis per field status; CAS + versi + riwayat |
| 0007 | Skema dulu: `CollectionSpec` → validator, indeks, snapshot |
| 0008 | Batas estate–legacy: adapter, daftar izin, daftar tertutup perubahan |
| 0009 | Idempotensi dan outbox transaksional |
| 0010 | Auth aplikasi penghuni: token `resident_app`, perangkat, *step-up*, reuse P0 |
| 0011 | Demo vs live di prototipe |
| 0012 | Alat data legacy (backup/restore/impor/ekspor/purge/force-delete) mengecualikan koleksi estate; `is_referenced` menolak hapus (DD-27) |
| 0013 | Estate opsional per instance: `estate.enabled`, kesiapan terpisah dari liveness, hook BAST tanpa transaksi legacy (DD-25, DD-26) |

### 10.4 Gerbang otomatis (`scripts/gates/`)

**Mode** menentukan cakupan: **B** = memblokir kode baru (`platform_data`/`estate`/`P/services/live`); **R** = ratchet untuk legacy (tidak boleh naik).

| # | Gerbang | Memeriksa | Cara | Mode |
|---|---|---|---|---|
| G1 | router-no-db | Modul router tidak mengimpor/memakai `db`/`motor`/koleksi | AST | B + R (119 router legacy) |
| G2 | estate-boundary | `estate/*` di luar `adapters/` tidak mengimpor legacy; `platform_data` tidak mengimpor `estate`/legacy | AST impor | B |
| G3 | legacy-touch-estate | Legacy hanya mengimpor `estate.public_api` | AST impor | B |
| G4 | status-single-writer | Field status yang terdaftar hanya ditulis lewat `transitions` di modul pemilik; tidak ada `$set` literal ke field itu | AST + registry | B + R (legacy: 187 transisi) |
| G5 | collection-registry | Setiap nama koleksi di kode baru punya `CollectionSpec`, validator, indeks unik bisnis, kartu desain | AST + impor registry | B |
| G6 | secret-defaults | Tidak ada nilai bawaan untuk env bernama `*SECRET*`/`*KEY*`/`*PASSWORD*`/`*OTP*`/`*PEPPER*`/`*TOKEN*` (kode dan compose) | AST + regex compose | B + R |
| G7 | no-insecure-random | `random` (py) dan `Math.random` (js live) dilarang untuk kode, token, dan id | AST/eslint `no-restricted-properties` | B + R |
| G8 | no-raw-body-set | Body request/dict mentah tidak boleh masuk `$set`/`insert` | AST (aliran sederhana dari parameter handler) | B + R (821 penulisan) |
| G9 | money-idempotency | Rute bertanda `x-money` wajib bergantung pada `require_idempotency` dan punya uji konkurensi bertanda `@pytest.mark.concurrency(route)` | Introspeksi app + koleksi pytest | B |
| G10 | cross-tenant | Setiap rute estate diuji otomatis dengan identitas org B / rumah tangga lain → 404/403 | *Route walker* pytest (`x-authz` per rute) | B |
| G11 | time-money-hygiene | Larangan `datetime.utcnow`, `date.today`, `datetime.now()` tanpa tz, `float` di model uang, `round(` pada uang | AST | B + R |
| G12 | secret-scan | Rahasia ter-commit | gitleaks | B (seluruh repo) |
| G13 | dependency-audit | Kerentanan dependensi | `pip-audit`, `npm audit --omit=dev` (high) | R (pengecualian bertanggal di berkas) |
| G14 | file-size | Batas `validate_compliance.py` | skrip yang ada | B + R |
| G15 | prototype-quarantine | `services/live` tidak mengimpor `services/demo`/`store`; jumlah `useProto(` data tidak naik; tidak ada logika uang di klien live | eslint `no-restricted-imports` + hitungan | B + R (57) |
| G16 | schema-snapshot | `$jsonSchema` + indeks hasil registry = `quality/schema-snapshot.json`; perubahan wajib menyertakan snapshot dan diulas penjaga data | pytest | B |
| G17 | openapi-snapshot | OpenAPI rute estate = snapshot; perubahan yang memutus kompatibilitas ditolak tanpa versi baru | pytest + diff | B |
| G18 | design-card | Setiap `CollectionSpec` punya `design_card.md` lengkap (7 butir R5 §5.2) | skrip | B |
| G19 | adapter-allowlist | Impor dan nama koleksi di `adapters/*` ⊆ `ALLOWLIST` | AST | B |
| G20 | legacy-data-tools-exclusion | Daftar koleksi yang disentuh backup/restore/impor/ekspor/purge legacy tidak beririsan dengan `owned_collections()`; purge/force-delete rekaman yang dirujuk estate → 409 (DD-27) | pytest (registry vs daftar alat data) | B |

### 10.5 Ratchet

- `quality/ratchet-baseline.json` menyimpan jumlah per gerbang per berkas legacy.
- Gerbang gagal bila ada angka yang naik atau ada berkas baru dengan pelanggaran.
- Bila angka turun, baseline wajib diperbarui di PR yang sama.
- Baseline hanya boleh naik lewat PR yang diulas penjaga data dengan alasan tertulis.
- `CODEOWNERS`: `quality/`, `docs/adr/`, `B/platform_data/`, `B/estate/**/models.py`, `B/estate/adapters/`, `B/estate/public_api.py` → penjaga data. Sampai penjaga data ditunjuk, isinya akun GitHub pemilik repo (DD-34).

### 10.6 Job CI (GitHub Actions)

| Job | Isi |
|---|---|
| `static` | ruff, G1–G8, G11, G14, G18, G19 |
| `backend-tests` | service mongo:7 replica set + `enableTestCommands`; pytest unit/integrasi/konkurensi/lintas-tenant/injeksi kegagalan; G9, G10, G16, G20; `tests_ai` legacy |
| `legacy-standalone` | service mongo:7 **tanpa** replica set, estate mati: `tests_ai` legacy (termasuk terbit/batal BAST) harus hijau, startup tidak gagal, `/api/health` sehat, rute estate menjawab 503 (DD-25) |
| `frontend` | eslint (G7, G15), jest (demo + live + fasad), build |
| `security` | gitleaks (G12), pip-audit/npm audit (G13) |
| `contract` | G17; pemeriksaan tipe klien live terhadap OpenAPI |

### 10.7 Pre-commit

ruff, gerbang cepat (G1–G8, G11, G19 pada berkas yang berubah), gitleaks (staged), batas ukuran, eslint pada berkas yang berubah.

### 10.8 Uji wajib per jenis perubahan

| Perubahan | Uji wajib |
|---|---|
| Koleksi baru | Validator menolak field liar/tipe salah; indeks unik menolak duplikat; kartu desain |
| Endpoint baru | Lintas tenant (otomatis G10); BOLA rumah tangga lain → 404; DTO tidak membocorkan field terlarang |
| Transisi status | Semua transisi sah dan tidak sah; dua transisi bersamaan → satu 409 (`asyncio.gather` 5–10×) |
| Endpoint uang | Idempotensi (ulang sama → respons sama; body beda → 422); konkurensi; injeksi kegagalan di tengah transaksi → tidak ada sisa (§8.6 audit); invarian I-06..I-10, I-18..I-20 setelah uji |
| Ledger/alokasi | Property-based (hypothesis): jumlah acak pembayaran/void/kredit/pembalikan → ledger seimbang, I-06..I-10 terjaga |
| Handler outbox | Event diproses dua kali → efek sekali; handler gagal → retry, lalu `dead` dengan penghitung dan tugas pengelola, tanpa memblokir rute |
| Perubahan legacy (daftar tertutup §5.4) | Job `legacy-standalone` hijau; hook estate yang melempar galat atau lambat tidak menggagalkan operasi legacy; event terlewat ditangkap rekonsiliasi |
| SOS/eskalasi | Tanpa satpam bertugas, WA tersimulasi, WA gagal, dan 60 detik tanpa penerimaan → `no_responder`; eskalasi tersimulasi tercatat `not_delivered_simulated` |
| Fungsi tanggal | Batas bulan/tahun di zona kawasan (23:30 WIB 31 Jan) |
| Layar live | Galat, luring, *step-up*; tanpa impor demo |

---

## 11. Jalur tidak bahagia wajib di MVP

| ID | Situasi | Perilaku yang diharapkan |
|---|---|---|
| N-05 | Bayar sebagian | Alokasi tertua-dulu; tagihan `partially_paid`; kuitansi sebesar yang diterima |
| N-06 | Lebih bayar | Sisa → kredit `overpayment`; otomatis dipakai saat tagihan berikut terbit; bisa direfund |
| N-03 (adaptasi) | Bukti untuk tagihan yang sudah lunas/di-void | Tetap diverifikasi; seluruhnya menjadi kredit `late_payment` |
| N-08 | Salah transfer/minta refund | Refund dari kredit, *maker-checker*; hanya ke tujuan `active` (tujuan baru: *step-up* + persetujuan pengelola + masa tunggu 24 jam, DD-31); kuitansi asli tidak dihapus |
| N-09 | Verifikasi keliru/transfer dibatalkan bank | Pembalikan *maker-checker*; tagihan dibuka lagi; kuitansi dicap batal; kredit dikurangi; kekurangan → temuan DQ |
| N-10 | Pembayar pihak ketiga | Diterima; `payer.name` = nama pengirim; kuitansi atas nama rumah tangga |
| N-15 | BAST dibatalkan | Rumah tangga `suspended`; anggota non-pemilik dicabut; undangan tamu dicabut; tagihan: void otomatis bila belum pernah aktif (D-07), selain itu antrean keputusan pengelola |
| N-16 | Jual kembali | Manual: pengelola mencatat kepemilikan baru dengan bukti → rumah tangga lama `ended`, baru `pending_activation`; tunggakan tetap atas `bill_to` lama (D-08); pemilik baru tidak melihat data lama |
| N-17 | Pemilik wafat | MVP: pengelola menandai `persons.deceased_at`, mencabut perangkat, mengalihkan `bill_to` dengan bukti; `in_succession`: P1 |
| N-18 | Masa sewa habis | Penyapu mencabut tepat waktu (zona kawasan) beserta undangan tamu buatan penyewa |
| N-19 | HP hilang/ganti nomor | Cabut perangkat sendiri, oleh pemilik, atau oleh pengelola; ganti nomor lewat pengelola + kode staf (alasan wajib, audit, notifikasi ke semua pemilik; DD-31); refresh dipakai ulang → perangkat dicabut |
| N-20 | Anggota ganda | `persons` dedup per nomor; tanpa nomor tidak didedup otomatis; penggabungan lewat pengelola (`merged_into`) |
| N-21 | Batas bulan/zona | `period`/`due_date` di zona kawasan; tanggal terima dari bukti/rekening, bukan jam server |
| N-22 | Salah tagih/tarif berubah | DD-12; PPN yang sudah dilaporkan tidak bisa di-void |
| N-23 | SOS ganda/tanpa satpam/salah tekan | CAS terima (409 untuk yang kalah); tanpa satpam bertugas atau 60 detik tanpa penerimaan → eskalasi ke daftar kawasan lewat WA + in-app, dan aplikasi warga langsung menampilkan tombol telepon (DD-30); batal oleh warga; `false_alarm` oleh satpam |
| N-24 | Undangan ke nomor salah | Token sekali pakai (hash), 72 jam, bisa dibatalkan; penerima hanya melihat blok sebelum menerima |
| N-26 | Hapus data vs kewajiban simpan | Log keamanan dihapus/dianonimkan sesuai retensi; dokumen uang *legal hold* |
| M-01 | Bukti diunggah dua kali / satu transfer untuk dua klaim | Indeks `file_sha256` → 409 dengan tautan ke bukti pertama; pengelola melihat peringatan jumlah/tanggal kembar |
| M-02 | Klik ganda/jaringan putus saat kirim | Kunci idempotensi sama → satu efek, respons diputar ulang |
| M-03 | Dua pengelola memverifikasi bukti yang sama | CAS: satu berhasil, satu 409 |
| M-04 | Bill run mati di tengah | Dilanjutkan job; indeks unik mencegah ganda; jumlah dicocokkan |
| M-05 | Replica set/primary hilang, atau instance belum T0 | Tulis estate 503, `/api/estate/ready` merah, baca tetap jalan bila bisa; healthcheck container, rollout, dan legacy (termasuk BAST) tidak terpengaruh (DD-25) |
| M-06 | WA mati / outbox tertinggal | Outbox retry dengan *backoff*, lalu *dead-letter*; penghitung dasbor + tugas pengelola; tidak memblokir pembayaran, SOS, atau rute lain (DD-26). SOS tetap *fail-visible* di aplikasi warga |
| M-07 | BAST untuk unit yang belum tercakup kawasan | `estate_pending_links` (`no_scope`); diproses saat cakupan dibuat (DD-23, DD-33) |
| M-08 | WA resmi belum aktif | Login: kode sekali-pakai dari staf di layar OTP yang sama. *Step-up*: kode staf dengan alasan, audit, dan notifikasi ke pemilik (DD-31). Eskalasi SOS tersimulasi dicatat tidak terkirim (DD-30) |
| M-09 | Satpam luring | Verifikasi tamu tidak tersedia; kejadian manual diantrekan; telepon ke rumah lewat pos |
| M-10 | Warga luring saat SOS | Tombol telepon pos/darurat; tidak ada antrean diam-diam |
| M-11 | Posting ke periode terkunci | `entry_date` di periode terbuka + `original_date` |
| M-12 | Token kedaluwarsa di tengah unggah | Refresh *single-flight*; aksi diulang dengan kunci sama |
| M-13 | Hook BAST legacy gagal, lambat, atau estate mati saat BAST terbit | BAST legacy tetap sukses; hook tidak melempar galat; `handover_reconcile` mencatat event yang terlewat (DD-25) |
| M-14 | Purge/force-delete atau restore legacy pada data yang dirujuk estate | Purge/force-delete → 409 dengan daftar rujukan; restore/impor legacy tidak menyentuh koleksi estate (DD-27) |
| M-15 | Kawasan sudah dihuni saat estate dinyalakan | Rumah tangga dari BAST lama tanpa undangan otomatis; tidak ada tagihan sebelum `go_live_period`; tunggakan/titipan masuk lewat impor saldo awal dengan *dry-run* dan *maker-checker* (DD-28) |
| M-16 | Nomor tak dikenal meminta OTP / pendaftaran mitra palsu | Respons seragam, OTP tidak dikirim; pendaftaran mitra hanya catatan sampai staf menyetujui (DD-29) |
| M-17 | Permintaan ganti tujuan refund oleh pengambil alih akun | Tujuan baru menunggu persetujuan pengelola + 24 jam; semua pemilik mendapat notifikasi; refund ke tujuan lama tetap mungkin selama masa tunggu (DD-31) |

---

## 12. Strategi uji

### 12.1 Tingkat

1. **Unit murni:** `money`, `bizdate`, alokasi, validasi izin peran (+ property-based).
2. **Integrasi repo/DB** (replica set nyata): validator, indeks, transisi, idempotensi, outbox, transaksi.
3. **API in-process** (`httpx.ASGITransport`, pola `B/tests_ai/conftest.py`): alur per aktor, DTO, galat.
4. **Lintas tenant otomatis** (G10) dan BOLA rumah tangga.
5. **Konkurensi:** `asyncio.gather` 5–10× pada verifikasi bukti, terima SOS, bill run, refresh token, undangan.
6. **Injeksi kegagalan:** `failCommand` dan *failpoint* kode setelah alokasi, sebelum kuitansi, sebelum outbox → transaksi batal utuh.
7. **Rekonsiliasi:** pemeriksa invarian dijalankan di akhir setiap uji integrasi uang.
8. **Frontend:** jest untuk fasad, layar live (galat/luring), dan reklasifikasi tes demo.
9. **Ujung-ke-ujung pilot:** skrip manual + daftar periksa pada instance *staging* hasil salinan.

### 12.2 Harness dan data

- `platform_data/testing/world.py` membuat org A dan B, kawasan, operator, buku dengan bagan akun, unit dari `units` uji, BAST lewat `handover_engine` asli (sekaligus menguji outbox), staf, sif, dan perangkat.
- Database uji per sesi; nama acak per worker xdist; dihapus di akhir.
- Tidak ada data uji di koleksi produksi. Seed demo backend tidak dipakai jalur live.

### 12.3 Bukti sebelum fase dinyatakan selesai

| Fase | Harus terbukti |
|---|---|
| F1 | Repo menolak query tanpa scope; validator menolak field liar; indeks hilang → `/api/estate/ready` merah dan tulis estate 503; outbox `dead` tidak memblokir rute; transaksi gagal → tidak ada sisa; outbox sekali-efek; gerbang G1–G20 berjalan di CI dengan baseline; job `legacy-standalone` hijau (legacy utuh tanpa replica set, estate mati); alat data legacy mengecualikan estate (G20); T0 di dev/CI |
| F2 | BAST → rumah tangga lewat `estate_scopes` (termasuk BAST lama lewat rekonsiliasi, tanpa undangan otomatis; batch undangan); hook BAST legacy tanpa transaksi dan tanpa galat; login OTP/kode staf hanya untuk identitas yang ada; *step-up* dengan kode staf + notifikasi pemilik; refresh berputar + deteksi pakai ulang; lintas tenant/BOLA semua rute; pembatalan BAST → `suspended` |
| F3 | Semua posting §6.5 (termasuk saldo awal) + property-based; I-06..I-10, I-18..I-24 nol temuan; impor saldo awal dengan *dry-run* dan *maker-checker*; PPN per `tax_settings` (PKP/non-PKP, harga termasuk/tidak termasuk PPN) dan penandaan lapor pajak; tujuan refund dengan masa tunggu; konkurensi verifikasi; idempotensi; bill run dilanjutkan setelah crash; laporan kas = ledger; **persetujuan tertulis akuntan** atas bagan akun, pengakuan pendapatan, metode DPP, dan saldo awal pilot |
| F4 | Verifikasi/check-in tamu daring; sinkron kejadian luring idempoten; SOS CAS + eskalasi tertunda ke daftar kawasan; `no_responder` dan tombol telepon pada semua kondisi DD-30; eskalasi tersimulasi tercatat tidak terkirim; setup kawasan ditolak tanpa kontak eskalasi; `require_on_duty` |
| F5 | Fan-out notifikasi sesuai izin; keluhan lewat adapter tampil di layar staf legacy; pengumuman per audiens |
| F6 | Peta fungsi §7 lengkap (tidak ada fungsi live yang memanggil demo); `useProto` data = 0; label demo di semua layar §7.7; pendaftaran mitra → persetujuan staf → undangan; uji pilot; DPIA, retensi, dan runbook insiden siap |

---

## 13. Tahapan

Setiap fase menghasilkan perangkat lunak yang berjalan dan bisa didemokan.

| Fase | Isi | Hasil yang berjalan | Bergantung pada |
|---|---|---|---|
| **F1** Fondasi | `platform_data` lengkap; kerangka `estate` (+ `public_api`, `/api/estate/ready`, `estate.enabled`); perubahan legacy #1 dan #8 (alat data legacy mengecualikan estate, sebelum ada data estate apa pun); T0 di dev/CI dan compose instance baru; CI GitHub Actions termasuk `legacy-standalone`; pre-commit; AGENTS.md/CLAUDE.md; `docs/engineering`; ADR 0001–0013; G1–G20 + baseline ratchet | CI hijau; versi bisa dirilis ke semua instance tanpa T0 (estate mati); contoh koleksi `estates` lewat repo | Tidak ada (paralel dengan P0) |
| **F2** Identitas dan rumah tangga | Koleksi A+B (termasuk `estate_scopes`, batch undangan); adapter `identity`/`staff_auth`/`units`/`handover`/`customers`; perubahan legacy #2 dan #4; auth warga + perangkat + *step-up*; undangan; layar setup kawasan (operator, rekening, PKP, `go_live_period`, daftar eskalasi); sakelar live/demo + `app-config` di prototipe (perubahan #7); login live | Warga diundang, login, melihat rumah tangga dan anggota | P0 digabung (OTP, kode staf, `DEMO_MODE`); F1. T0 + `estate.enabled` hanya di instance yang dipakai untuk uji/pilot |
| **F3** Tagihan, ledger, pembayaran manual | Koleksi C; tarif + `tax_settings`; bill run; bukti → pembayaran → alokasi → kuitansi → ledger; kredit; tujuan refund + refund; pembalikan; pengeluaran; impor saldo awal; penandaan lapor pajak; buku kas; layar warga dan pengelola | Siklus IPL penuh pada instance *staging* | F2. Selesai hanya dengan persetujuan tertulis akuntan (DD-09, DD-28) |
| **F4** Keamanan dan satpam | Koleksi D; pos, sif, perangkat; undangan tamu; aplikasi satpam; SOS + eskalasi ke daftar kawasan + layar *fail-visible* | Tamu masuk dengan kode; SOS diterima satpam; tanpa respons → tombol telepon | F2 |
| **F5** Komunikasi | Koleksi E; perubahan legacy #3 dan #5; notifikasi; pengumuman; keluhan | Pengumuman sampai; keluhan tampil di layar staf | F2 (F3/F4 untuk notifikasinya) |
| **F6** Pembeli, mitra, go-live | Mode Pembeli (`buyer-token` + `/api/portal/*`); portal Mitra (pendaftaran → persetujuan staf → undangan); label demo lengkap; `useProto` data → 0; retensi; `data_subject_requests`; DPIA; pilot satu kawasan: T0 di instance pilot → `estate.enabled` → *backfill* → impor saldo awal → batch undangan | Aplikasi live untuk satu kawasan; instance lain tetap legacy saja; demo tetap di host demo | F2–F5; mode Pembeli bisa dimajukan setelah F2 |

---

## 14. Diserahkan ke builder dan pertanyaan terbuka

**Diputuskan builder** (dicatat di kartu desain/ADR, tanpa perlu pemilik): nama berkas dan fungsi di dalam paket; implementasi limiter; detail format nomor dokumen; teks pesan galat dan WA; tata letak layar pengelola; pustaka property-based (hypothesis); detail IndexedDB antrean satpam; bentuk `design_card.md`; teknik AST untuk G8 (boleh mulai konservatif lalu dipertajam); daftar kategori beban 51xx final bersama akuntan.

**Dipastikan builder lebih dulu di F2:**
- `get_portal_user` legacy menolak token selain bertipe `portal`, sehingga token `resident_app` tidak bisa dipakai di `/api/portal/*`;
- respons `/api/portal/*` untuk akun warga yang bukan pembeli tidak bocor atau membuat akun.

**Masukan setup dan operasional** (bukan penghambat desain; DD-34):
1. **Kawasan pilot:** badan operator, rekening penampung IPL, dan status PKP diisi di layar setup kawasan (§7.4). Metode DPP dan saldo awal dikonfirmasi akuntan sebagai bagian dari selesainya F3.
2. **Penjaga data** (KP-18): `CODEOWNERS` memakai akun GitHub pemilik repo sampai penjaga data ditunjuk.
3. **Urutan T0 dan jendela pemeliharaan** dipilih per instance di runbook (§9.1). Instance yang belum T0 tetap berjalan tanpa estate.

**Perlu dicek ulang pemilik** (keputusan desain yang menyangkut keselamatan dan uang; berlaku kecuali pemilik mengubahnya):
1. **Eskalasi SOS (DD-30).** Batas 60 detik; daftar eskalasi wajib minimal satu kontak; WA + in-app; aplikasi warga langsung menampilkan tombol telepon ke pos/satpam, nomor darurat kawasan, dan 112 saat belum ada respons atau kanal WA tersimulasi/gagal. Pemilik sebaiknya memastikan siapa yang siaga dan bahwa 60 detik sesuai praktik lapangan.
2. ***Step-up* dengan kode staf (DD-31).** Kode staf boleh menggantikan OTP untuk tindakan sensitif, dengan alasan wajib, audit, dan notifikasi ke semua pemilik. Ganti tujuan refund juga butuh persetujuan pengelola lain dan masa tunggu 24 jam. Pemilik sebaiknya memastikan rem ini cukup (atau terlalu ketat) untuk staf di lapangan.
