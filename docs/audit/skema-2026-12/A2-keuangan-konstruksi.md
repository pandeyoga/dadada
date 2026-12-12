# Audit Skema Data — A2: Keuangan, Akuntansi, Konstruksi & Pengadaan

**Produk:** Estora (ERP/CRM developer properti — FastAPI + MongoDB/motor, frontend React)
**Lingkup:** backend `/home/user/dadada/backend` — GL & CoA, jurnal, periode & closing; AR (invoice, kuitansi, denda, PDC, SP); AP (tagihan, pembayaran vendor); kas & bank (impor, match, rekonsiliasi, voucher, kunci periode, kas kecil, fund request); pajak (tax_engine, PPh potong, faktur); aset tetap, pinjaman, anggaran/RAB, pengakuan pendapatan & HPP, komisi sisi keuangan; konstruksi (build_*, SPK, klaim subkon, upah, opname, stok/material); pengadaan (PO, vendor).
**Sifat audit:** read-only — tidak ada file repo yang diubah, test suite tidak dijalankan. Semua bukti diambil dari pembacaan kode dan skrip Python/grep read-only.
**Tanggal:** 2026-12-12

---

## Ringkasan

| Severity | Jumlah |
|---|---|
| Kritis | 4 |
| Tinggi | 7 |
| Sedang | 8 |
| Rendah | 5 |
| **Total** | **24** |

**Lima temuan teratas**
1. **K1** — Jurnal GL bisa terposting ganda. Idempotensi `post_journal` berupa *check-then-insert* di atas indeks `(org_id, source_event)` yang tidak unik, dispatcher event tidak meng-*claim* event secara atomik, dan transisi status (approve AP, approve/bayar komisi, klaim subkon) tidak bersyarat.
2. **K2** — Denda keterlambatan disimpan sebagai item AR biasa. Pembayarannya mengkredit 2-1400 lalu diakui lagi sebagai 4-1100 saat BAST, sementara 1-1300 tidak pernah terhapus. Akibatnya pendapatan dan piutang dobel, dan rekonsiliasi tidak memeriksa 1-1300.
3. **K3** — `create_ar_for_deal` versi *replace* menjalankan `tax_records.delete_many` tanpa filter status. Catatan pajak yang sudah dilaporkan atau disetor (dan sudah berjurnal) terhapus, lalu dibuat ulang sebagai `pending` dengan id baru. Hasilnya: akrual dan setoran ganda.
4. **K4** — Ada tiga definisi "periode" (WIB via `period_of`, prefix UTC `str[:7]`, dan rentang string UTC), dan tanggal jurnal manual tidak divalidasi. Akibatnya periode yang sudah ditutup masih bisa berubah isi laporannya, dan format tanggal tak lazim lolos dari kedua kunci.
5. **T3** — Koleksi `receipts` mencampur uang masuk dan keluar (refund booking fee berjumlah positif) serta kuitansi `void`, sementara hampir semua pembacanya tidak memfilter. Cash-in, total portal, margin, dan laporan kuitansi jadi terlalu besar.

---

## Metodologi

Enam pendekatan dipakai. Setiap temuan mencantumkan pendekatan yang menemukannya.

| # | Pendekatan | Cara kerja |
|---|---|---|
| P1 | Model vs jalur tulis | Membandingkan Pydantic model, `reference_groups.py` (enum), dan `memory/FIELD_MAP.md` dengan dict literal yang benar-benar di-`insert_one` / `update_one`. |
| P2 | Invarian akuntansi sebagai skema | Memeriksa debit = kredit, arah saldo, pembulatan, kunci periode, kunci idempotensi, dan keunikan penomoran. Kunci yang hanya dijaga kode aplikasi dianggap tidak dijaga. |
| P3 | Jalur baca vs jalur tulis | Untuk setiap field yang dibaca laporan atau metrik, menelusuri apakah ada penulisnya dan apakah nama, tipe, dan semantiknya cocok. |
| P4 | Integritas referensial & denormalisasi | Memeriksa apa yang terjadi pada anak dokumen saat delete/void/reversal, daftar koleksi yang dirawat manual, dan join by name. |
| P5 | Multi-tenancy & identitas | Memeriksa `org_id` pada query, `id` vs `_id`, unique index (`indexes.py`, `seed_indexes.py`), dan penomoran (`numbering.py`). |
| P6 | Spot-check kontrak frontend | Memeriksa komponen React yang mengirim atau menampilkan field yang dipersoalkan. |

Konvensi: **[dugaan]** berarti mekanismenya terkonfirmasi di kode, tetapi frekuensi atau kemunculannya di data produksi belum bisa dipastikan dari kode saja (misalnya bergantung pada jumlah worker atau pada data riil).

Fakta lintas-modul yang dipakai berulang (sudah diverifikasi):
- **Tidak ada transaksi MongoDB.** Tidak ditemukan satu pun penggunaan `start_session` / `with_transaction` di backend.
- **Pydantic hanya untuk request.** Tidak ada skema penyimpanan; dokumen ditulis sebagai dict literal dari banyak modul.
- **Uang disimpan sebagai `int` IDR**, dibulatkan dengan `round()` Python (*banker's rounding*).
- **`journal_entries.date` adalah string dengan format campuran**: `YYYY-MM-DD`, ISO `+00:00`, ISO `.000Z`, dan `YYYY-12-31T23:59:59+00:00`.
- **Dispatcher event** (`engine.dispatch_pending`) berjalan setiap 8 detik via APScheduler (`max_instances=1`) dan juga dipanggil *inline* di sekitar 28 tempat.

---

## Temuan Kritis

### K1 — Jurnal GL dapat terposting ganda (idempotensi tidak dijamin skema)
- **Koleksi/field:** `journal_entries.source_event`, `events.status`, status pada `ap_invoices`, `commissions`, `subcon_claims`, `asset_depreciations`, `loans`, `marketing_fees`.
- **Pendekatan:** P2, P5.
- **Bukti:**
  - `gl_engine.py:127-129`: `post_journal` melakukan `find_one({"org_id", "source_event"})`, lalu `insert_one` di L182. Ini *check-then-insert* tanpa jaminan atomik.
  - `seed_indexes.py:128`: `journal_entries.create_index([("org_id",1),("source_event",1)])` dibuat **tanpa `unique=True`**. Yang unik hanya `entry_no` (`indexes.py`, UNIQUE_INDEXES).
  - `engine.py:638-653`: `dispatch_pending` membaca event `pending`, menjalankan handler, lalu baru men-set `dispatched`. Tidak ada *claim* atomik (`find_one_and_update` ke `processing`). Fungsi ini dipanggil dari scheduler dan juga inline di sekitar 28 tempat, sehingga dua pemanggil bisa memproses event yang sama bersamaan.
  - Kunci idempotensi GL adalah `ev:<event_id>` (`gl_engine.py:284, 298, 362, 383, 397, 409, 437`), yaitu id **event**, bukan kunci bisnis. Dua event berbeda untuk transisi bisnis yang sama tetap menghasilkan dua jurnal.
  - Transisi status tanpa filter status asal:
    - `finance_ap.py:41` `approve_ap_bill` melakukan update by `id` lalu emit `ap.approved`.
    - `finance_commission.py:69` (approve) dan `:92` (pay) melakukan update by `id` lalu emit.
    - `routers/subcon_claims_router.py:303-410`: approval klaim berjalan multi-langkah (buat bill, potongan, approve, GL, retensi, baru status klaim) tanpa guard status atomik.
    - Dua klik atau dua request paralel menghasilkan dua event, lalu dua jurnal.
  - Kunci idempotensi yang dibangkitkan baru setiap kali:
    - `loans.py` `pay_installment` memakai `loan.pay:{payment_id}` dengan `payment_id = new_id()`.
    - `marketing_fee.py` memakai `mfee.pay:{payment_id}` dengan pola yang sama.
    - Kunci seperti ini tidak pernah bisa mendeteksi retry.
  - `fixed_assets.py:189-207` `run_depreciation`: cek `exists` (L189), lalu `post_journal` (L198), lalu `insert_one` ke `asset_depreciations` (L207). Unique index `uq_asset_depr` (`indexes.py:66`) baru menolak **setelah** jurnal terposting. Pada balapan, jurnal kedua tetap tertulis walaupun insert baris penyusutannya gagal.
- **AKIBAT:** Beban, utang, kas, atau pendapatan tercatat dua kali. Saldo GL tidak lagi sama dengan subledger (AP, komisi, pinjaman), dan `finance_audit.reconcile` akan melaporkan selisih tanpa menunjukkan sebabnya. Retry dispatcher setelah error parsial (handler kedua gagal setelah handler pertama sudah posting) juga mengulang handler pertama. Ini aman hanya jika kunci `ev:` benar-benar unik di DB, dan saat ini tidak demikian. **[dugaan]** Frekuensi di produksi bergantung pada jumlah worker uvicorn dan pada perilaku klik ganda. Mekanismenya sendiri pasti ada.
- **PENYEBAB:** Idempotensi diperlakukan sebagai logika aplikasi, bukan constraint DB. Tidak ada transaksi, transisi status tidak memakai *compare-and-set*, dan kunci idempotensi dibentuk dari id teknis (event atau UUID baru), bukan dari kunci bisnis.
- **Perbaikan:**
  1. Buat unique partial index `journal_entries (org_id, source_event)` dengan `partialFilterExpression: {source_event: {$type: "string"}}`, lalu tangkap `DuplicateKeyError` di `post_journal` sebagai "sudah ada".
  2. Ganti `ev:<id>` dengan kunci bisnis, misalnya `ap.approve:<bill_id>`, `ap.pay:<payment_id dari klien>`, `com.approve:<id>`, `revrec:<rr_id>`, `depr:<asset_id>:<period>`.
  3. Dispatcher meng-*claim* event dengan `find_one_and_update({"id", "status":"pending"}, {"$set":{"status":"processing","claimed_at":...}})`.
  4. Semua transisi status menjadi `update_one({"id", "status": <asal>}, ...)` dan emit hanya bila `modified_count == 1`.
  5. Pembayaran pinjaman dan fee menerima *idempotency key* dari klien.
  6. Penyusutan meng-insert baris `asset_depreciations` dahulu (unique), baru posting jurnal.

### K2 — Denda keterlambatan merusak AR dan menggandakan pendapatan
- **Koleksi/field:** `ar_invoices.items[].is_penalty`, `ar_invoices.total`, `journal_entries` (akun 1-1300, 2-1400, 4-1100, 4-1400), `revenue_recognitions.revenue`.
- **Pendekatan:** P2, P3.
- **Bukti:**
  - `late_fee_engine.py:50-51`: `AKUN_PIUTANG = "1-1300"`, `AKUN_PENDAPATAN_DENDA = "4-1400"`. Penerapan denda memposting Dr 1-1300 / Cr 4-1400, lalu menyisipkan item `is_penalty: True` ke `ar_invoices.items` (L308). `_recalc` (L373-382) membuat `total = sum(items)`, jadi denda ikut masuk ke total.
  - `finance_engine.py` `apply_receipt` (L513-580) mengalokasikan kuitansi ke item mana pun, termasuk item denda, lalu emit `payment.received`. `gl_engine._gl_payment_received` memposting Dr Bank / Cr **2-1400** untuk seluruh jumlah teralokasi. Tidak ada cabang khusus denda, sehingga 1-1300 tidak pernah dikredit.
  - `finance_engine.py:753` `recognize_revenue`: `price = inv.total` (sudah termasuk denda). `gl_engine._gl_revenue_recognized` (L419-426) mengkredit **4-1100** sebesar `revenue` dan menghapus 2-1400 sebesar `contract_liability_cleared`.
  - Selain `arrears_engine` dan `late_fee_report`, tidak ada modul lain yang menangani `is_penalty`.
  - `finance_audit.reconcile` memeriksa 2-1100, 2-1200, 2-1400, 2-1450, 2-1600, dan TB. **Tidak ada pemeriksaan 1-1300.**
  - Jalur *replace* AR (`finance_engine.py:347` yang menyusun `items = scheme + addon`, dipanggil dari `ar_router.py:173`, `customer_convert.py:216`, `contracts_engine.py:613`, `payment_scheme_engine.py:363`) membangun ulang `items` hanya dari skema dan addon. Item denda dan item *shortfall* KPR (`kpr_plafon.py:152`) **hilang**, sementara jurnal 1-1300/4-1400-nya tetap ada.
- **AKIBAT:**
  - Denda yang dibayar tercatat sebagai pendapatan **dua kali**: sekali di 4-1400 saat ditagih, dan sekali lagi di 4-1100 saat BAST.
  - 1-1300 Piutang Usaha menggelembung permanen sebesar seluruh denda yang pernah ditagih.
  - Setelah AR di-replace, denda hilang dari subledger tetapi masih ada di GL, dan pemeriksaan rekonsiliasi tidak menangkapnya.
  - Aging dan tagihan pelanggan juga berubah tanpa jejak.
- **PENYEBAB:** Satu array tertanam (`ar_invoices.items`) dimiliki bersama oleh beberapa modul (jadwal bayar, denda, KPR shortfall, pembatalan) tanpa kepemilikan atau tipe item yang dikenali di semua jalur. Akun piutang denda (1-1300) dan akun uang muka (2-1400) tidak dipetakan per jenis item. Invarian "Σ item denda belum lunas = saldo 1-1300" tidak pernah didefinisikan.
- **Perbaikan:**
  1. Simpan denda di koleksi sendiri (`ar_penalties`), atau beri item `kind: "penalty"` yang dikecualikan dari `recognize_revenue` dan dipertahankan oleh jalur replace (merge berdasarkan `kind`).
  2. `_gl_payment_received` memecah alokasi: porsi denda dikredit ke 1-1300, porsi angsuran ke 2-1400.
  3. Tambahkan pemeriksaan 1-1300 di `finance_audit.reconcile`.
  4. Buat skrip koreksi untuk 1-1300 dan 4-1100 historis.

### K3 — Replace AR menghapus catatan pajak yang sudah dilaporkan/disetor
- **Koleksi/field:** `tax_records` (`status`, `id`, `period`), `journal_entries.source_event = tax.accrue:<id> / tax.setor:<id>`.
- **Pendekatan:** P2, P4.
- **Bukti:**
  - `finance_engine.py:390`: `await db.tax_records.delete_many({"org_id": org_id, "deal_id": deal_id})`, **tanpa filter status**. L391-394 kemudian meng-insert ulang record `pending` dengan `id` baru.
  - `gl_engine.py:456-485`: akrual dan setoran pajak idempoten per **id record** (`tax.accrue:<id>`, `tax.setor:<id>`). Karena id-nya baru, record yang sama secara bisnis bisa diakrualkan dan disetor ulang.
  - `tax_engine.py:40, 62, 98`: periode pajak diambil dari `period_of(created_at)`, sehingga record baru pindah ke masa pajak tanggal *replace*.
  - Pemanggil replace sama dengan K2 (perubahan skema bayar, konversi customer, kontrak, endpoint AR).
  - `routers/tax_router.py:58-100` `update_record` mengizinkan transisi status bebas (mis. `paid` → `pending`) dan mengakrualkan saat status `reported`/`paid`.
- **AKIBAT:**
  - Jurnal akrual dan setoran lama menjadi yatim (record sumbernya hilang).
  - Record baru memicu akrual kedua: utang PPN/PPh dobel dan beban pajak dobel.
  - SPT masa yang sudah dilaporkan tidak lagi bisa direkonsiliasi ke `tax_records`.
  - Risiko kepatuhan pajak, karena bukti setor tidak lagi terhubung ke record mana pun.
- **PENYEBAB:** Pola "hapus semua lalu tulis ulang" pada data turunan, padahal data itu punya siklus hidup sendiri (pending, reported, paid) dan sudah dirujuk jurnal. Tidak ada aturan *immutable after reported*, dan tidak ada FK balik dari jurnal ke record.
- **Perbaikan:**
  1. Replace hanya menghapus record `status: "pending"` yang belum berjurnal. Record yang sudah `reported`/`paid` dipertahankan, dan selisihnya dibuat sebagai record koreksi (`kind: "adjustment"`).
  2. Gunakan kunci alami `(org_id, deal_id, ar_item_id, tax_type)` dengan unique index.
  3. Batasi transisi status di `tax_router` dengan state machine (`pending → reported → paid`, dan reversal hanya via dokumen koreksi).
  4. Ambil periode pajak dari tanggal faktur atau tanggal item, bukan dari `created_at`.

### K4 — Tiga definisi "periode" sehingga periode tertutup tetap bisa berubah
- **Koleksi/field:** `journal_entries.date` (string campuran), `gl_periods`, `cash_period_locks`, `accounting_periods`.
- **Pendekatan:** P2, P1, P6.
- **Bukti:**
  - `core_utils.py:57-74` `period_of` mengonversi timestamp ke **WIB**. Dipakai oleh `gl_periods.py:36-38` `resolve_post_date`: posting otomatis digeser, posting manual ditolak.
  - `cash_period_lock.py:47` membandingkan `str(date_str)[:7] <= locks[c]`, yaitu prefix **UTC mentah**.
  - `gl_reports.py:81-88` `_date_query` memakai `$gte`/`$lt` **string**. `closing_engine.py:58` (`_in_period` dengan `str[:7]`), L78, L361 (`_year_range` UTC), dan L397 (`m = str(je.get("date"))[:7]`) juga UTC.
  - `closing_engine.py:478-481, 512-515`: jurnal tutup buku diberi tanggal `"{year}-12-31T23:59:59+00:00"` dengan `allow_closed`. Menurut `period_of` (WIB), tanggal itu jatuh di **Januari tahun berikutnya**.
  - `routers/gl_router.py:76-87`: `create_journal` meneruskan `payload.date` (`Optional[str]` tanpa validasi, `models_procurement.py:197`) ke `post_journal`. Frontend `components/gl/AddJournalDialog.js:57` mengirim `new Date(date).toISOString()` (UTC), sehingga input tanggal 1 pukul 00:00 WIB tersimpan sebagai tanggal hari sebelumnya di UTC.
  - Skrip verifikasi (read-only) atas fungsi-fungsi di atas:

    | nilai `date` | `period_of` | prefix kunci kas | masuk laporan Agustus (rentang string) | masuk laporan Desember |
    |---|---|---|---|---|
    | `2026-08-31T20:00:00+00:00` | 2026-09 | 2026-08 | ya | — |
    | `2026-12-31T23:59:59+00:00` | 2027-01 | — | — | ya |
    | `2026/08/31` | None (lolos kunci GL) | — | tidak | **ya** (karena "/" > "-") |
    | `31-08-2026` | None | — | tidak di laporan mana pun | — |

  - `gl_engine.py:173`: `entry_no` mengambil tahun dari `ts[:4]` (waktu pembuatan), bukan dari tanggal jurnal.
- **AKIBAT:**
  - Posting otomatis antara 00:00 dan 07:00 WIB pada tanggal 1 lolos dari kunci GL (karena WIB = bulan baru), tetapi tercatat dengan tanggal UTC bulan lalu. Laporan bulan lalu yang sudah ditutup berubah.
  - Kunci kas dan kunci GL saling tidak setuju untuk transaksi yang sama.
  - Jurnal tutup buku menurut kunci GL tergolong periode tahun berikutnya.
  - Tanggal berformat non-ISO lolos dari kedua kunci dan muncul di bulan yang salah, atau hilang dari semua laporan, sehingga TB tidak lagi sama dengan Σ laporan bulanan.
- **PENYEBAB:** `date` disimpan sebagai string bebas, bukan BSON `Date` atau `YYYY-MM-DD` tervalidasi. Tidak ada satu fungsi "periode akuntansi" yang dipakai bersama oleh posting, kunci, laporan, dan closing. Zona waktu bisnis (WIB) hanya diterapkan di sebagian jalur.
- **Perbaikan:**
  1. Tetapkan dua field: `date` sebagai tanggal akuntansi `YYYY-MM-DD` (zona WIB, divalidasi regex di `post_journal`, dengan model `date` pada request) dan `posted_at` sebagai timestamp UTC.
  2. Tambahkan field turunan `period: "YYYY-MM"` yang diisi `post_journal` dan dipakai oleh kunci GL, kunci kas, laporan, dan closing. Beri index `(org_id, period)`.
  3. Jurnal tutup buku memakai `date: "YYYY-12-31"`.
  4. Migrasi: normalisasi semua `date` historis dan laporkan yang tidak bisa di-parse.
  5. `entry_no` mengambil tahun dari `date`.

---

## Temuan Tinggi

### T1 — `force_delete` merusak buku besar dan meninggalkan yatim
- **Koleksi/field:** `journal_entries`, `payments_out.bill_id`, `contract_liabilities.applied`, `cash_vouchers`, `customer_deposits`, `receipts.status`.
- **Pendekatan:** P4.
- **Bukti:**
  - `force_delete.py:21-26` `DEAL_CHILD_COLLECTIONS` memuat nama koleksi yang **tidak ada**: `late_fees`, `refund_debts`, `pdc_cheques` (yang asli `pdc_instruments`), `kpr_disbursements`, `kpr_stages`, `contract_documents`. Daftar ini juga melewatkan `faktur_pajak`, `withholding_docs`, `cash_vouchers`, dan `bank_matches`.
  - `force_delete.py:87`: *hard delete* `journal_entries` milik deal, termasuk yang berada di periode tertutup. Tidak ada reversal dan tidak ada cek periode.
  - `force_delete.py:90`: menghapus `payments_out` berdasarkan `ap_invoice_id`, padahal field aslinya `bill_id` (lihat `finance_ap.py`, `gl_project_cash.py`). Pembayaran AP tidak terhapus dan menjadi yatim.
  - `force_delete.py:133-179` `delete_receipt`:
    - tidak mengurangi `contract_liabilities.applied`;
    - menghapus jurnal hanya by `source_id = receipt id` / regex `source_event` (L177), padahal jurnal deposit ber-`source_id` = id deposit;
    - tidak memeriksa `status: "void"`, sehingga alokasi yang sudah dibalik oleh `bank_match.void_receipt` (`bank_match.py:275-330`) dibalik **sekali lagi**;
    - `cash_vouchers` milik jurnal yang dihapus tertinggal.
  - Diekspos lewat `routers/ar_router.py:244-262` (`may_force` + alasan) dan `deals_router.py:388`.
- **AKIBAT:** Neraca saldo periode tertutup berubah. 2-1400 (uang muka) tidak cocok dengan `contract_liabilities`. AR menjadi negatif atau lebih kecil dari seharusnya jika kuitansi yang sudah void dihapus. Pembayaran AP menggantung, dan voucher kas menunjuk jurnal yang tidak ada.
- **PENYEBAB:** Daftar koleksi anak dirawat manual dan tidak sinkron dengan kode penulis. Tidak ada registry relasi (FK). Penghapusan fisik dipakai sebagai pengganti reversal akuntansi.
- **Perbaikan:**
  1. Jangan pernah meng-hard-delete jurnal. `force_delete` harus memposting reversal bertanggal hari ini (melalui kunci periode) dan menandai dokumen sumber `deleted`.
  2. Bangun registry relasi tunggal (`coll → [(field, parent_coll)]`) yang dipakai oleh `force_delete`, purge, `gl_project_cash`, dan `REF_MAP`, serta diuji terhadap daftar koleksi yang benar-benar ditulis.
  3. Perbaiki `ap_invoice_id` menjadi `bill_id`.
  4. `delete_receipt` menolak kuitansi `void`, atau memakai jalur `void_receipt` yang sama.

### T2 — *Lost update* pada array dan akumulator (read-modify-write)
- **Koleksi/field:** `ar_invoices.items/paid/outstanding/total`, `ap_invoices.paid`, `purchase_orders.billed_value` dan `items[].received_qty`, `subcon_advances.amortized`, `loans.schedule`, baris opname.
- **Pendekatan:** P2.
- **Bukti (semua: baca dokumen, hitung di Python, lalu `$set` utuh):**

  | Koleksi | Lokasi | Penulis lain yang bisa bertabrakan |
  |---|---|---|
  | `ar_invoices` | `finance_engine.py:489` `_recalc_invoice` (`$set` items, paid, outstanding); `apply_receipt` L513-557 | `late_fee_engine.py:373-382`, `kpr_plafon.py:152`, `cancellation_engine.py:306`, `deal_cancel.py:86`, `bank_match.void_receipt`, `force_delete` — sekitar 8 penulis |
  | `ap_invoices.paid` | `finance_ap.py:81` (`paid = bill.get("paid",0) + amount`) | — |
  | `purchase_orders.billed_value` | `routers/procurement_router.py:377` | — |
  | `purchase_orders.items[].received_qty` | `routers/procurement_router.py:258` | — |
  | `subcon_advances.amortized` | `subcon_finance.py:219` | — |
  | `loans.schedule` | `loans.py:180` | — |
  | baris opname | `opname.py:417-432` `settle_lines` (`update_many` tanpa syarat; `revalidate` check-then-act) | — |

- **AKIBAT:** Dua pembayaran atau kuitansi paralel bisa membuat satu `paid` hilang, padahal kedua jurnal tetap terposting. Subledger AR/AP lalu menyimpang dari GL (2-1400, 2-1100, 1-1800), PO bisa ditagih melebihi nilai, dan uang muka subkon teramortisasi ganda atau kurang. **[dugaan]** Frekuensinya bergantung pada konkurensi, tetapi `apply_receipt` juga dipanggil dari impor bank massal dan PDC clearing.
- **PENYEBAB:** Data agregat dan array tertanam disimpan tanpa versi (*optimistic lock*) dan tanpa operator atomik (`$inc`, filter posisi `$[elem]`). Tidak ada transaksi.
- **Perbaikan:**
  1. Gunakan `$inc` untuk akumulator (`paid`, `amortized`, `billed_value`) dengan guard (`{"paid": {"$lte": total - amount}}`).
  2. Untuk array, update per elemen dengan `arrayFilters`, atau tambahkan field `version` dan lakukan `update_one({"id", "version": v}, {..., "$inc": {"version": 1}})` dengan retry.
  3. Jangka menengah: pecah `ar_invoices.items` menjadi koleksi `ar_items`.

### T3 — `receipts` mencampur uang masuk/keluar dan status void tanpa filter di pembaca
- **Koleksi/field:** `receipts.kind`, `receipts.status`, `receipts.amount`; `payments_out.kind`.
- **Pendekatan:** P3, P6.
- **Bukti:**
  - `booking_fee.py:287-293` menulis `kind: "booking_fee_refund"` dengan **jumlah positif** (uang **keluar**) ke `receipts`.
  - `bank_match.py:275-330` `void_receipt` men-set `status: "void"`. Kuitansi baru tidak pernah diberi field `status` (`finance_engine.py:573`), jadi tidak ada nilai default "active".
  - Pembaca yang menjumlah `receipts.amount` tanpa memfilter `kind` atau `status`:
    - `metrics/sales.py:153-170` (SLS-05 cash-in);
    - `budget_reports.py:52-54` (cash_in proyek);
    - `routers/portal_router.py:640-655` (`_my_receipts` / total portal pelanggan);
    - `finance_reports.py:297-313` (`receipts_report`);
    - `routers/customers_router.py:198`;
    - `ar_router.py:146`.
  - `metrics/sales.py:321` membaca `payments_out` dengan `kind="refund"`, padahal **tidak pernah ada penulisnya**. Refund pembatalan disimpan di `cancellations.refund_payments[]` (`cancellation_engine.py:572-590`), dan refund booking fee di `receipts`.
  - Frontend (P6): tidak ada penanganan `status === "void"` atau `kind` refund di panel kuitansi maupun portal.
- **AKIBAT:** Refund menambah cash-in alih-alih menguranginya. Kuitansi void tetap dihitung di total portal pelanggan (pelanggan melihat sudah membayar lebih), di realisasi kas proyek, dan di metrik penjualan. Metrik refund (SLS-11) selalu 0.
- **PENYEBAB:** Satu koleksi dipakai untuk dua arah arus kas, tanpa enum `kind` terdaftar dan tanpa default `status`. Setiap pembaca harus "ingat" memfilter, dan hampir semuanya lupa.
- **Perbaikan:**
  1. Pindahkan refund ke `payments_out` (`kind: "refund"`, `deal_id`), atau minimal tambahkan field `direction: "in"|"out"` dengan nilai bertanda.
  2. Beri default `status: "active"` saat insert dan backfill data lama.
  3. Sediakan satu helper `receipts_q(org, **kw)` yang selalu menambahkan `{"status": {"$ne": "void"}, "kind": {"$in": IN_KINDS}}`, dan wajibkan semua pembaca memakainya.
  4. Arahkan SLS-11 ke sumber refund yang benar.

### T4 — AR pembatalan tetap ditagih dan di-aging
- **Koleksi/field:** `ar_invoices.status`, `ar_invoices.items[].status/amount/paid_amount`.
- **Pendekatan:** P1, P3.
- **Bukti:**
  - `cancellation_engine.py:280-307` `_void_ar` men-set item `status: "cancelled"` dan invoice `status: "cancelled"`, `outstanding: 0`, tetapi **`amount` dan `paid_amount` item dibiarkan**.
  - `reference_groups.py:443-446`: enum `ar_status` hanya `unpaid|partial|paid`, tanpa `cancelled`. `memory/FIELD_MAP.md` juga mencantumkan hanya tiga nilai itu.
  - Pembaca yang tetap menghitung AR batal:
    - `finance_reporting.py:49-53` `ar_aging` tidak memfilter `cancelled`;
    - `metrics/sales.py:186-205` (SLS-06 tunggakan) juga tidak memfilter;
    - `wa_reminder_engine.py:201-208` memakai `status: {"$ne": "paid"}`, sehingga item `cancelled` **lolos** dan pengingat WA dikirim untuk kontrak yang sudah dibatalkan.
  - Sudah benar: `arrears_engine.py:83` dan laporan *collections* memfilter `unpaid/partial`.
- **AKIBAT:** Laporan aging dan metrik tunggakan membengkak. Pelanggan yang sudah membatalkan tetap menerima tagihan otomatis lewat WA, dengan risiko reputasi dan komplain.
- **PENYEBAB:** Enum status tidak menjadi sumber kebenaran (nilai baru ditambahkan di penulis tanpa memperbarui `reference_groups`). Filter negatif (`$ne: "paid"`) rapuh terhadap nilai baru.
- **Perbaikan:**
  1. Tambahkan `cancelled` ke enum `ar_status`.
  2. Ubah semua filter "masih tertagih" menjadi positif (`{"status": {"$in": ["unpaid","partial"]}}`) melalui satu konstanta `AR_OPEN_STATUSES`.
  3. Di aging, jumlahkan `outstanding` invoice, bukan `amount − paid` item.

### T5 — Laporan arus kas dan klasifikasi lancar/tidak lancar berbasis prefix kode yang tidak sinkron dengan CoA
- **Koleksi/field:** `accounts.code`; konstanta di `gl_reports.py`.
- **Pendekatan:** P2, P3.
- **Bukti:**
  - `gl_reports.py:24-29` mendefinisikan:
    - `CURRENT_ASSET_PREFIX = ("1-11".."1-16")`
    - `CURRENT_LIAB_PREFIX = ("2-11","2-12","2-13","2-14","2-16")`
    - `INVESTING_PREFIX = ("1-18","1-19","1-2")`
    - `FINANCING_PREFIX = ("2-15","2-17","3-")`
  - Akun CoA di `gl_engine.py`: L38 `1-1700` Piutang Retensi, L42 `1-1800` Uang Muka Subkon & Vendor, L59 `2-1500` Utang Marketing Fee, L63 `2-1700` Akrual HPP, L64 `2-2100` Utang Bank/Leasing.
  - Hasil salah klasifikasi:
    - `2-2100` Utang Bank masuk arus kas **operasi** (tidak cocok dengan `2-15`/`2-17`/`3-`), padahal seharusnya pendanaan.
    - `2-1500` Utang Marketing Fee dan `2-1700` Akrual HPP masuk **pendanaan**, padahal seharusnya operasi.
    - `1-1800` Uang Muka Subkon masuk **investasi**, padahal seharusnya operasi.
    - Di neraca, `1-1700`, `1-1800`, `2-1500`, dan `2-1700` tergolong **tidak lancar**.
  - `gl_reports.py:270-275` `_cash_category` memakai prefix tersebut.
- **AKIBAT:** Laporan arus kas, *current ratio*, dan modal kerja salah secara sistematis untuk developer yang menjalankan pinjaman bank, uang muka subkon, dan fee marketing. Ini laporan yang dipakai bank atau investor.
- **PENYEBAB:** Klasifikasi laporan diturunkan dari pola string kode akun, bukan dari atribut akun. Akun baru yang ditambahkan ke `STANDARD_COA` tidak memaksa pembaruan prefix.
- **Perbaikan:** Tambahkan atribut pada `accounts`: `current: bool` dan `cashflow_class: "operating"|"investing"|"financing"|"cash"`. Isi dari `STANDARD_COA` (wajib untuk akun baru), migrasikan akun existing, lalu laporan membaca atribut tersebut. Tambahkan test yang gagal bila ada akun tanpa atribut.

### T6 — Margin proyek selalu negatif karena field pendapatan salah dibaca
- **Koleksi/field:** `revenue_recognitions.revenue` (ditulis) vs `.amount` (dibaca).
- **Pendekatan:** P3, P6.
- **Bukti:**
  - `finance_engine.py:761-765` menulis dokumen `revenue_recognitions` dengan field `revenue`, `cogs`, `margin`, `contract_liability_cleared`, **tanpa `amount`**.
  - `budget_reports.py:47`: `revenue = sum(be._i(r.get("amount")) for r in recs)`, yang selalu 0. Margin di L73 menjadi `−realisasi biaya`.
  - Pemakai:
    - `metrics/project.py` PRJ-07 memakai `br.margin`;
    - frontend `components/budget/RealizationPanel.js:368-380` menampilkan margin;
    - `UNMAPPED_SOURCES` di `budget_reports.py` juga membaca field `no` pada `ap_invoices`, yang tidak ada (AP bill tidak bernomor, lihat S4).
  - Pembanding: `finance_reporting.finance_summary` membaca `revenue` dengan benar.
- **AKIBAT:** Semua proyek tampil merugi sebesar total biaya di panel realisasi anggaran dan KPI PRJ-07, sehingga keputusan manajemen proyek didasarkan pada angka yang salah.
- **PENYEBAB:** Tidak ada skema penyimpanan atau DTO bersama untuk `revenue_recognitions`. `FIELD_MAP.md` dan gate `verify_field_names.py` hanya mencakup 5 bentuk dokumen.
- **Perbaikan:** Ubah `budget_reports.py:47` menjadi `r.get("revenue")`. Tambahkan `revenue_recognitions` ke FIELD_MAP dan gate, dan tambahkan test laporan yang memverifikasi margin = revenue − cost pada data fixture.

### T7 — Akun kas/bank yang dipilih diabaikan, posting jatuh ke akun default
- **Koleksi/field:** `journal_entries.lines[].account` (sub-akun bank), `payments_out.cash_account_id`, `bank_transactions.account_id`.
- **Pendekatan:** P2, P3.
- **Bukti:**
  - `bank_match.py:200-240` `_apply`: untuk kind `labor_payroll`, akun bank transaksi diabaikan.
  - `labor_engine.py:360-386` `pay_payroll` memposting ke `GL_BANK` default dan memberi tanggal `period_end`, bukan tanggal bayar.
  - `loans.py` `pay_installment` dan `marketing_fee.py` (pembayaran) memakai akun kas default via `p27_utils.cash_account`.
  - `subcon_finance.py:85-102`: pembayaran uang muka subkon memposting ke `GL_BANK` default dan menulis `payments_out` tanpa `cash_account_id`.
- **AKIBAT:** Saldo per sub-akun bank di GL tidak bisa direkonsiliasi dengan rekening koran, karena mutasi pembayaran gaji, angsuran, fee, dan uang muka menumpuk di akun default. Kas per rekening di dashboard salah, dan gaji tercatat pada periode yang salah.
- **PENYEBAB:** "Akun kas" bukan field wajib di dokumen pembayaran. Setiap modul memilih akun sendiri, dan tidak ada kontrak bahwa setiap mutasi kas membawa `cash_account_id`.
- **Perbaikan:** Wajibkan `cash_account_id` (tervalidasi terhadap `accounts` bertipe kas/bank dan aktif) di setiap pembayaran keluar/masuk. `bank_match._apply` meneruskan akun transaksi ke handler. Tanggal jurnal = tanggal bayar. Backfill dengan membandingkan `bank_matches`.

---

## Temuan Sedang

### S1 — PDC kliring tanpa deal: Cr 2-1450 tanpa subledger deposit
- **Koleksi/field:** `pdc_instruments`, `customer_deposits`, akun 2-1450.
- **Pendekatan:** P2.
- **Bukti:** `pdc_engine.py:22` (`DEPOSIT_LIABILITY`): `clear()` tanpa `deal_id` memposting Dr Bank / Cr 2-1450 **tanpa** membuat dokumen `customer_deposits`. Dengan deal, `apply_receipt` diberi tanggal *now*, bukan tanggal kliring. Pemeriksaan 2-1450 di `finance_audit.reconcile` membandingkan GL dengan `customer_deposits`.
- **AKIBAT:** Rekonsiliasi 2-1450 selalu selisih sebesar PDC tanpa deal. Deposit itu tidak bisa dialokasikan atau di-refund lewat UI deposit. Kuitansi PDC jatuh di periode yang salah.
- **PENYEBAB:** Satu akun kontrol (2-1450) ditulis dari dua jalur dengan aturan subledger yang berbeda.
- **Perbaikan:** `clear()` selalu membuat `customer_deposits` (dengan `source: "pdc"`, `pdc_id`), dan tanggal kuitansi memakai `cleared_at`. Tambahkan juga index pada `pdc_instruments` dan `customer_deposits`; saat ini keduanya tidak punya index sama sekali.

### S2 — Kunci idempotensi biaya/bunga bank bertabrakan setelah unmatch lalu re-match
- **Koleksi/field:** `journal_entries.source_event = bank.fee:{txn_id}`, `bank_matches`.
- **Pendekatan:** P2.
- **Bukti:** `bank_match.py:200-240` memakai `bank.fee:{txn_id}`. `unmatch` (L333-375) membalik jurnal dengan `bank.unmatch:{m.id}`. Saat transaksi yang sama di-match ulang, `post_journal` menemukan `bank.fee:{txn_id}` lama (yang sudah dibalik) dan mengembalikannya tanpa memposting baru.
- **AKIBAT:** Setelah siklus match, unmatch, match, biaya atau bunga bank hilang dari GL (posisi neto 0), padahal transaksi berstatus matched.
- **PENYEBAB:** Kunci idempotensi tidak menyertakan identitas *match*, dan reversal tidak "melepas" kunci.
- **Perbaikan:** Pakai `bank.fee:{match_id}`, atau sertakan generasi `{txn_id}:{n}`.

### S3 — Atribusi biaya proyek memakai daftar koleksi manual (nama fiktif dan yang hilang)
- **Koleksi/field:** `gl_project_cash.DIRECT_COLLECTIONS`, `budget_engine._SOURCE_PROJECT_FIELD`, `journal_entries.source_type/source_id`.
- **Pendekatan:** P3, P4.
- **Bukti:**
  - `gl_project_cash.py:27-35` memuat `procurement_returns` dan `budget_entries`, yang tidak ada (yang asli `grn_returns`, `budget_manual_entries`). Daftar ini juga melewatkan `customer_deposits`, `petty_expenses`, `fund_requests`, dan `pdc_instruments`.
  - `budget_engine.py:206-212` memetakan `asset_depreciation` ke `asset_depreciations`, padahal `source_id` jurnal penyusutan adalah **id aset** (`fixed_assets.py:198-203`) dan `asset_depreciations` tidak punya `project_id`.
- **AKIBAT:** Kas per proyek dan realisasi anggaran kehilangan biaya retur, kas kecil, fund request, dan penyusutan, sehingga biaya-biaya itu masuk "tidak terpetakan".
- **PENYEBAB:** GL tidak punya dimensi (`project_id`, `deal_id`) pada baris jurnal. Atribusi direkonstruksi lewat join balik ke dokumen sumber berdasarkan daftar nama koleksi yang dirawat tangan.
- **Perbaikan:** Tambahkan `project_id` (dan `deal_id`) pada setiap `journal_entries.lines[]` saat posting, lalu laporan proyek membaca langsung dari GL. Sementara itu, perbaiki nama koleksi dan pemetaan penyusutan.

### S4 — Dua master pihak dan vendor sebagai teks pada AP
- **Koleksi/field:** `vendors`, `subcontractors`, `ap_invoices.vendor` (teks), `vendor_id`, `spk_id`, `subcontractor_id`; tidak ada `ap_invoices.no` / `vendor_invoice_no`.
- **Pendekatan:** P1, P4, P6.
- **Bukti:**
  - `finance_ap.py` `create_ap_bill` tidak menulis nomor dokumen, `vendor_id`, atau `spk_id`; vendor disimpan sebagai teks.
  - `routers/procurement_router.py:363-375`: bill PO baru diberi `vendor_id`/`po_id`/`spk_id` **setelah** create, dalam update terpisah.
  - Bill subkon dari `subcon_claims_router.py:303-410` tidak punya `spk_id` dan `subcontractor_id`.
  - `vendor_engine.py:52-60` `vendor_usage` men-join `ap_invoices` berdasarkan **nama**.
  - `withholding_engine.py:87-90` `_vendor_identity` mencari NPWP berdasarkan nama hanya di `vendors`, bukan di `subcontractors`.
  - Frontend `ApPanel.js` mengidentifikasi bill hanya dari vendor dan catatan.
- **AKIBAT:**
  - Rekap pemakaian vendor salah bila nama berubah atau typo.
  - Bukti potong PPh 23/4(2) subkon terbit tanpa NPWP, atau dengan NPWP pihak lain yang namanya sama.
  - Tidak ada kunci anti-duplikat tagihan vendor, sehingga invoice vendor yang sama bisa diinput dua kali.
- **PENYEBAB:** Tidak ada entitas "pihak" tunggal, dan relasi disimpan sebagai teks denormal tanpa FK.
- **Perbaikan:**
  1. `party_id` wajib pada `ap_invoices`, merujuk ke master pihak tunggal (atau `vendors` dengan `type: subcon`).
  2. `vendor_invoice_no` dengan unique `(org_id, party_id, vendor_invoice_no)`.
  3. Nomor dokumen AP diambil dari `numbering`.
  4. NPWP diambil berdasarkan `party_id`.

### S5 — Penomoran: pola boleh tanpa `{SEQ}`, keunikan hanya sebagian
- **Koleksi/field:** `numbering_rules.pattern`; `receipts.receipt_no`, `cash_vouchers.no`, nomor booking fee, PDC, pembatalan; `journal_entries.entry_no`.
- **Pendekatan:** P5, P2.
- **Bukti:**
  - `numbering.py` `validate_pattern` mewajibkan `{SEQ}` hanya untuk `master:unit`. `numbering_registry.py` memuat journal, receipt, dan `cash_voucher_in/out`; `reset` dan `seq_scope` bisa dikonfigurasi.
  - `indexes.py` UNIQUE_INDEXES mencakup `entry_no`, nomor PO, SPK, GRN, dan klaim, tetapi **tidak** mencakup `receipt_no`, `cash_vouchers.no`, nomor booking fee, PDC, atau pembatalan.
- **AKIBAT:**
  - Pola jurnal tanpa `{SEQ}`, atau pola `{SEQ}` dengan reset tahunan tanpa `{YYYY}`, menghasilkan nomor yang sama. Unique `entry_no` lalu menolak, dan **semua posting GL gagal** (termasuk dispatcher, yang setelah 3 kali gagal menandai event `failed`).
  - Untuk kuitansi dan voucher, nomor ganda tersimpan diam-diam. Ini bermasalah untuk dokumen legal dan pajak.
- **PENYEBAB:** Konfigurasi penomoran tidak divalidasi terhadap syarat keunikan, dan unique index tidak diterapkan konsisten ke semua dokumen bernomor.
- **Perbaikan:** `validate_pattern` mewajibkan `{SEQ}` untuk semua dokumen dan menolak kombinasi reset/scope yang bisa berulang. Tambahkan unique partial index untuk semua nomor dokumen keuangan. Siapkan preview bentrok sebelum menyimpan aturan.

### S6 — Purge data tidak mengenal koleksi keuangan baru
- **Koleksi/field:** `data_mgmt_purge.GROUPS`, `data_mgmt_full_schema.REF_MAP`.
- **Pendekatan:** P4.
- **Bukti (dari skrip pemindaian koleksi yang ditulis vs `GROUPS`):**
  - `GROUPS` tidak memuat `customer_deposits`, `cash_period_locks`, `bank_matches`, `bank_recon_notes`, `pdc_instruments`, `petty_expenses`, `fund_requests`, `booking_fee_invoices`, koleksi `cost_*`, dan `late_fee_auto_runs`.
  - `REF_MAP` tidak punya entri untuk `cash_account_id`, `bill_id`, `ap_bill_id`, `grn_id`, `claim_id`, dan sebagainya.
- **AKIBAT:** Purge atau reset data demo meninggalkan sisa yang menunjuk dokumen terhapus (deposit tanpa deal, match tanpa transaksi), sehingga rekonsiliasi langsung selisih setelah purge. Ekspor skema dan pemeriksa referensi juga tidak melihat relasi ini.
- **PENYEBAB:** Sama dengan T1: daftar koleksi dan relasi dirawat manual di beberapa tempat.
- **Perbaikan:** Gunakan registry koleksi dan relasi tunggal (lihat T1), plus test CI yang membandingkan koleksi yang ditulis kode (grep `db.<x>` dan `db[COLL]`) dengan registry.

### S7 — Tipe `due_date` item AR campuran sehingga metrik tunggakan crash
- **Koleksi/field:** `ar_invoices.items[].due_date`.
- **Pendekatan:** P3, P6.
- **Bukti:**
  - Item dari jadwal bayar ditulis dari `datetime.isoformat()` (aware, `+00:00`).
  - `kpr_plafon.py:114` menulis `due_date` mentah dari frontend `DatePickerField` dengan format `yyyy-MM-dd` (`DatePickerField.js:24`, `KprPanel.js:75/149`), yaitu naive.
  - `late_fee_engine.py:308` memakai `ts`.
  - `metrics/sales.py:186-205` (SLS-06) menghitung `datetime.fromisoformat(now) - datetime.fromisoformat(due)`, yang melempar `TypeError` (aware − naive).
- **AKIBAT:** Metrik SLS-06 gagal untuk org yang punya item KPR shortfall, dan perhitungan hari keterlambatan di tempat lain berpotensi selisih zona waktu.
- **PENYEBAB:** Tidak ada tipe tanggal kanonik di skema (sama dengan K4).
- **Perbaikan:** Normalisasikan `due_date` ke `YYYY-MM-DD` (tanggal kalender WIB) di semua penulis, dengan validator di model request dan migrasi data lama. Pembaca membandingkan `date`, bukan `datetime`.

### S8 — Agregasi di Python dengan batas `to_list` berbeda-beda (pemotongan diam-diam)
- **Koleksi/field:** `journal_entries` (laporan GL), sumber anggaran.
- **Pendekatan:** P3.
- **Bukti:** `gl_reports.sum_lines` memakai `to_list(200000)`, `budget_engine.gl_expense_rows` memakai `to_list(20000)`, dan modul laporan lain memakai `100000`. Tidak ada peringatan saat batas tercapai.
- **AKIBAT:** **[dugaan]** Untuk org besar atau multi-tahun, laporan anggaran terpotong lebih dulu (20k baris) daripada GL (200k), sehingga realisasi anggaran lebih kecil dari GL tanpa tanda apa pun.
- **PENYEBAB:** Agregasi tidak dilakukan di DB (`$group`), dan batas ditentukan per modul.
- **Perbaikan:** Gunakan pipeline `aggregate` dengan `$unwind` + `$group` per akun/periode. Jika tetap memakai Python, deteksi `len == limit` lalu lempar error atau beri flag `truncated`.

---

## Temuan Rendah

### R1 — *Drift* enum
- **Pendekatan:** P1.
- **Bukti:**
  - `material_txns.type = "adjust"` tidak ada di enum `stock_movement` (`reference_groups.py:251-255`). `engine.py:295-307` `material_book_stock` memperlakukan tipe tak dikenal sebagai penyesuaian bertanda.
  - Status PO `closed` dibaca (`procurement_router.py:79, 203, 331`) tetapi tidak pernah ditulis dan tidak ada di enum `po_status`.
  - AR `cancelled` (T4) dan receipt `void` (T3) juga tidak ada di enum.
  - Status pajak bebas (K3).
  - `migrations.py` `ENUM_FIELDS` menormalisasi enum *setelah* data tertulis, saat startup.
- **AKIBAT:** Filter dan laporan yang berbasis enum melewatkan atau salah menghitung nilai baru, dan stok bisa bergeser jika tipe salah eja.
- **Perbaikan:** Validasi enum di jalur tulis (model penyimpanan atau helper `assert_enum`), bukan normalisasi pasca-fakta. Tipe stok yang tidak dikenal harus ditolak.

### R2 — Kelonggaran posting
- **Pendekatan:** P2.
- **Bukti:**
  - `post_journal` hanya memeriksa akun **ada**, bukan `is_active`. `routers/gl_router.py` `update_account` mengizinkan menonaktifkan akun yang sudah dipakai.
  - `entry_no` mengambil tahun dari waktu pembuatan (`gl_engine.py:173`).
  - Uang dibulatkan dengan `round()` Python (*banker's rounding*, mis. 0,5 menjadi 0).
- **AKIBAT:** Akun yang sudah nonaktif tetap terisi, nomor jurnal Januari bisa berawalan tahun lalu, dan pembulatan pajak/denda berbeda satu rupiah dari perhitungan manual (half-up).
- **Perbaikan:** Tolak posting ke akun nonaktif (kecuali reversal), ambil tahun `entry_no` dari `date`, dan gunakan `Decimal.quantize(ROUND_HALF_UP)` lewat satu helper `money_round`.

### R3 — Jalur mati sweeper retensi AP (risiko laten)
- **Pendekatan:** P3.
- **Bukti:** `finance_ap.py` `ap_retention_release_sweeper` menulis `payments_out` **tanpa jurnal** untuk bill dengan `release_due_at`, tetapi field `release_due_at` tidak pernah ditulis di mana pun. Jalur retensi yang aktif ada di `subcon_finance.py:452-495`.
- **AKIBAT:** Saat ini tidak berdampak. Jika suatu saat `release_due_at` diisi, akan muncul pembayaran tanpa jurnal.
- **Perbaikan:** Hapus sweeper, atau arahkan ke `pay_ap_bill` yang berjurnal.

### R4 — Celah kecil multi-tenancy dan update by id saja
- **Pendekatan:** P5.
- **Bukti:**
  - `routers/ar_router.py:214` menghitung `files` tanpa filter `org_id`.
  - Banyak `update_one({"id": ...})` tanpa `org_id` (mis. `finance_ap.py:41`, `finance_commission.py:69/92`, `cancellation_engine.py:306`).
- **AKIBAT:** **[dugaan]** Risikonya rendah karena `id` berupa UUID dan dokumen sudah dibaca dengan `org_id` sebelumnya, tetapi pertahanan berlapisnya hilang. Hitungan file bisa bocor lintas org.
- **Perbaikan:** Semua filter tulis dan hitung menyertakan `org_id`. Sediakan helper repository `by_id(org, id)`.

### R5 — Fund request mencari jurnalnya lewat regex memo
- **Pendekatan:** P4.
- **Bukti:** `fund_requests.py:176-178` mencari jurnal pembayaran AP berdasarkan memo `^Pembayaran`, bukan `source_type`/`source_id`.
- **AKIBAT:** Jurnal yang salah bisa terambil bila memo diubah atau ada beberapa pembayaran.
- **Perbaikan:** Simpan `journal_id` pada dokumen fund request saat posting, atau cari berdasarkan `source_type="ap_payment", source_id=<payment_id>`.

---

## Akar masalah lintas temuan

1. **Tidak ada skema penyimpanan.** Pydantic hanya memvalidasi request, dan dokumen DB ditulis sebagai dict literal dari banyak modul. Nama field (`amount` vs `revenue`, `ap_invoice_id` vs `bill_id`), tipe (`date` string campuran), dan enum (`cancelled`, `void`, `adjust`, `closed`) menyimpang tanpa ada yang menolak.
   - Temuan: K4, T3, T4, T6, S7, R1.
2. **Tidak ada transaksi, dan transisi status *check-then-act*.** Operasi multi-dokumen (posting jurnal, ubah status, emit event, update subledger) tidak atomik, dan transisi status tidak memakai *compare-and-set*.
   - Temuan: K1, T2, S2.
3. **Idempotensi bergantung pada id teknis, bukan kunci bisnis, dan tidak dijamin unique index.** Kunci yang dipakai: `ev:<event_id>`, UUID baru per pembayaran, dan `bank.fee:{txn}` yang tidak memperhitungkan siklus unmatch.
   - Temuan: K1, S2, S5.
4. **Array tertanam milik bersama.** `ar_invoices.items` ditulis oleh sekitar 8 modul (jadwal bayar, denda, KPR, batal, kuitansi, void, force delete) tanpa kepemilikan atau tipe item yang dihormati semua jalur. Jalur *replace* menghapus milik modul lain, dan data turunan dengan siklus hidup sendiri (`tax_records`) dibuang lalu ditulis ulang.
   - Temuan: K2, K3, T2, T4.
5. **Satu koleksi untuk beberapa semantik.** `receipts` berisi uang masuk dan keluar serta status void; akun 2-1450 ditulis dari dua jalur dengan aturan subledger berbeda.
   - Temuan: T3, S1.
6. **Klasifikasi dari pola string, bukan atribut.** Arus kas dan lancar/tidak lancar diturunkan dari prefix kode akun, dan periode dari `str[:7]`.
   - Temuan: T5, K4.
7. **GL tanpa dimensi.** Baris jurnal tidak membawa `project_id`/`deal_id`/`cash_account_id` wajib, sehingga laporan merekonstruksi atribusi lewat join balik dan daftar manual.
   - Temuan: S3, T7, R5.
8. **Daftar koleksi dan relasi dirawat manual di banyak tempat.** Lokasinya: `force_delete.DEAL_CHILD_COLLECTIONS`, `data_mgmt_purge.GROUPS`, `gl_project_cash.DIRECT_COLLECTIONS`, `budget_engine._SOURCE_PROJECT_FIELD`, `REF_MAP`. Semuanya sudah tidak sinkron dengan koleksi yang benar-benar ditulis.
   - Temuan: T1, S3, S6.
9. **Pengaman (gate) dangkal.** `memory/FIELD_MAP.md` dan `scripts/verify_field_names.py` berbasis regex dan hanya mencakup 5 bentuk dokumen. `finance_audit.reconcile` tidak memeriksa 1-1300. Unique index hanya untuk sebagian nomor dokumen. Normalisasi enum dilakukan pasca-fakta di `migrations.py`.
   - Temuan: K2, T6, S5, R1.

---

## Daftar perbaikan berprioritas

| Prio | Tindakan | Menutup | Upaya |
|---|---|---|---|
| 1 | Unique partial index `journal_entries(org_id, source_event)` + tangkap `DuplicateKeyError` di `post_journal`; dispatcher *claim* atomik; transisi status *compare-and-set* (AP approve/pay, komisi, klaim subkon) | K1 | Kecil–sedang |
| 2 | Hentikan `tax_records.delete_many` tanpa filter: hanya hapus `pending` tanpa jurnal; tambahkan state machine status pajak | K3 | Kecil |
| 3 | Pisahkan denda dari pengakuan pendapatan (kecualikan `is_penalty` dari `recognize_revenue`, kredit porsi denda ke 1-1300 saat bayar, pertahankan item denda/KPR di jalur replace); tambahkan cek 1-1300 di `reconcile`; jurnal koreksi historis | K2 | Sedang |
| 4 | Satu definisi tanggal/periode akuntansi: `date` = `YYYY-MM-DD` WIB tervalidasi, field `period` turunan dipakai kunci GL, kunci kas, laporan, closing; migrasi data | K4, S7 | Sedang–besar |
| 5 | Perbaiki `budget_reports.py:47` (`revenue`), filter `receipts` (helper `receipts_q`, default `status`), pindahkan refund ke `payments_out`, perbaiki SLS-11 | T6, T3 | Kecil |
| 6 | Filter AR status positif (`AR_OPEN_STATUSES`) di aging, SLS-06, WA reminder; `cancelled` ke enum | T4 | Kecil |
| 7 | `force_delete` diganti reversal (bukan hard delete jurnal); perbaiki `bill_id`; tolak hapus kuitansi `void`; kurangi `contract_liabilities` | T1 | Sedang |
| 8 | Atribut `current` dan `cashflow_class` pada `accounts`; laporan membaca atribut | T5 | Kecil–sedang |
| 9 | `cash_account_id` wajib di semua pembayaran + diteruskan dari bank match; tanggal jurnal = tanggal bayar | T7 | Sedang |
| 10 | Operator atomik (`$inc`, `arrayFilters`) atau `version` pada `ar_invoices`, `ap_invoices`, PO, `subcon_advances`, `loans`, opname | T2 | Sedang |
| 11 | Registry koleksi dan relasi tunggal + test CI; dipakai oleh `force_delete`, purge, `gl_project_cash`, `REF_MAP` | T1, S3, S6 | Sedang |
| 12 | Dimensi `project_id`/`deal_id` di `journal_entries.lines[]` | S3 | Besar |
| 13 | Penomoran: wajib `{SEQ}`, validasi reset/scope, unique index semua nomor dokumen keuangan; `vendor_invoice_no` unik per pihak | S5, S4 | Kecil–sedang |
| 14 | Master pihak tunggal / `party_id` wajib di AP; NPWP via id | S4 | Sedang–besar |
| 15 | Sisanya: kunci bank fee per match, PDC → `customer_deposits`, agregasi di DB, akun nonaktif, `money_round` half-up, filter `org_id`, `journal_id` di fund request, hapus sweeper mati | S1, S2, S8, R1–R5 | Kecil masing-masing |

**Catatan lintas lingkup (untuk agen lain, singkat):**
- Penulis `receipts` dari portal/booking fee dan WA reminder berada di lingkup sales/portal/WA; filter void/refund dan status `cancelled` perlu diterapkan di sana juga.
- Profiling DB empiris disarankan untuk mengukur: jumlah `source_event` duplikat di `journal_entries`; `date` yang tidak cocok `^\d{4}-\d{2}-\d{2}`; saldo 1-1300 vs Σ item denda belum lunas; `tax_records` yang id-nya tidak cocok dengan `source_event` jurnal pajak; `receipts` dengan `kind` refund atau `status` void.
