# Audit Skema Data Estora: B. Profil Empiris

Tanggal: 2026-12-12. Repo: `/home/user/dadada/backend` (FastAPI + MongoDB/motor). Database audit: `estora_schema_audit`, yang khusus dibuat untuk audit ini dan **sudah di-drop**. Tidak ada database lain yang disentuh, dan tidak ada file repo yang diubah.

## 1. Ringkasan

- **Cakupan.** Dari 166 koleksi, 120 berisi data: 1.323 dokumen dengan 3.911 path field, di 2 tenant (`org-sipro` dan `org-nusa`). Pemeriksaan referensi mencakup 288 pasangan (koleksi, field rujukan) dengan 1.880 nilai.
- **Jumlah temuan.** Kritis **1** · Tinggi **5** · Sedang **8** · Rendah **8** · dugaan **1**.
- **Yang sehat** (sudah diuji, tidak bermasalah):
  - GL seimbang. Tidak ada posting ke akun header dan tidak ada akun lintas-org.
  - AR cocok di semua arah: Σ item = tagihan, `paid` = Σ kwitansi, dan `outstanding` konsisten.
  - Tie-out ke GL cocok: akun 2-1400 = AR terbayar = Σ contract_liabilities = Rp 2.288.345.678, dan akun 2-1100 = outstanding AP yang sudah disetujui, Rp 492.366.668.
  - Uang selalu disimpan sebagai int, tanpa pecahan rupiah. Hanya persentase yang bertipe double.
  - Tidak ada nilai `id` yang ganda.
  - Semua index unik yang dideklarasikan benar-benar ada di DB.
  - Tidak ada referensi lintas-org, dan tidak ada dokumen yang tertulis dengan `org_id` salah pada alur tenant kedua.
  - Boot kedua idempoten: hanya `migration_runs` yang bertambah.

## 2. Metode profiling

1. **Seed nyata.**
   - Lifespan `server.app` (server.py:164-416) dijalankan pada DB kosong dengan `SEED_DEMO_USERS=true`, `AI_WORKER=off`, dan `STORAGE_PROVIDER=mongo`.
   - Urutannya: `ensure_indexes` → `seed_if_empty` → `ensure_unique_indexes` → `run_migrations` (server.py:209) → seed fase 25..99 → `clock.reconcile` (server.py:286 dan 379).
   - Hasil boot 1: 163 koleksi berisi 1.172 dokumen dalam ±8,6 detik.
   - Boot 2 dijalankan untuk menguji idempotensi dan migrasi tertunda.
2. **Alur API in-process.** Semua alur memakai `httpx.ASGITransport` dengan login per peran:
   - Lead: create (sales), import, dan rename.
   - Penjualan: reservasi → booking fee → book → convert → aktivasi kontrak → PPJB, ditambah pembatalan deal.
   - Keuangan: kwitansi AR, jurnal manual (dengan tanggal dan tanpa tanggal), AP create/approve/pay, dan AP dengan `due_date` "31/12/2026".
   - Lainnya: pelanggan langsung, komplain, appointment dengan waktu naive dan berakhiran Z, alur owner `org-nusa`, serta OTP portal.
3. **Profiler** (`tools/profile_db.py`). Untuk setiap koleksi dicatat:
   - path field, % kehadiran, tipe BSON (int dan long dianggap sama), field multi-tipe, serta rasio null dan "";
   - format tanggal: iso+00:00, Z, naive, date-only, YYYY-MM, dan non-ISO;
   - identitas: `id` ada dan unik, dokumen yang hanya punya ObjectId, nomor bisnis ganda dibandingkan dengan `index_information()` dan deklarasi di `indexes.py`, `seed_indexes.py`, dan `ai/indexes.py`;
   - tenancy: `org_id` yang hilang atau tidak dikenal;
   - referensi: REF_MAP, `*_id` tambahan, dan rujukan polimorfik (`entity_type`/`entity_id`).
4. **Cek domain** (`tools/checks_db.py`):
   - keseimbangan GL, AR/AP terhadap GL, dan unit↔deal;
   - telepon E.164 dan duplikat setelah normalisasi, serta kapitalisasi email;
   - drift denormalisasi (DENORM_MAP ditambah salinan yang tidak dipetakan);
   - enum, jam tahap, referensi lintas-org, dan komisi ganda.
5. **Validator bawaan aplikasi** (`tools/run_app_validator.py`): export → parse → `validate_sheet` → `cross_checks` per org, lalu round-trip ekspor-impor tanpa edit.
6. **Eksperimen E1–E6** untuk membuktikan AKIBAT dari temuan. Lihat §5.
7. **Seed ulang bersih tanpa alur API**, untuk memisahkan anomali bawaan seed dari anomali yang ditulis lewat API.

## 3. Cakupan data

- **Koleksi berisi data:** 120 dari 166.
  - Terbesar: notifications 202, build_items 100, accounts 84, file_blobs 61, events 59, tasks 58, activities 55, journal_entries 54, leads 51, dan jobdesk_templates 45.
- **46 koleksi kosong**, sehingga hanya bisa dinilai dari kode dan tidak diprofilkan:
  - semua `ai_*` (17 koleksi);
  - semua `wa_*` (6 koleksi);
  - accounting_periods, build_bulk_runs, build_calibrations, build_item_submissions, build_submit_claims, construction_logs, doc_shares, doc_submissions, gl_year_closings, grn_returns, kpr_products, labor_payrolls, material_transfers, metric_snapshots, notification_prefs, offline_intake, partner_attribution_conflicts, portal_otps, quotations, rab_templates, revenue_recognitions, spk_attachments, vendor_assessments, dan warning_letters.
- **Format tanggal (global, kondisi utama):**

  | Format | Jumlah |
  |---|---|
  | iso +00:00 | 2.954 |
  | date-only | 402 |
  | YYYY-MM | 65 |
  | iso naive | 11 |
  | iso Z | 1 |
  | non-ISO | 1 |

  Di luar eksperimen E4 tidak ada nilai +07:00. Seed bersih tidak menghasilkan nilai naive, jadi semua nilai naive berasal dari API.
- **Field multi-tipe:** hanya tiga yang ditemukan dan semuanya tidak berbahaya: `jobdesk_templates.sla_hours`, `materials.consumed_qty`, dan `payment_schemes.items[].value`.

## 4. Tabel temuan

Semua nomor baris relatif terhadap `/home/user/dadada/backend/`.

| ID | Sev | Temuan | AKIBAT | PENYEBAB (file:baris) | Bukti |
|---|---|---|---|---|---|
| K1 | **Kritis** | Nomor kwitansi (dan dokumen bernomor lain) bisa ganda | Dua Kwitansi resmi bernomor sama **KWT/2026/0001**. Penelusuran per nomor, rekonsiliasi bank, dan audit pajak jadi ambigu, dan validator data-mgmt tidak mendeteksinya. Risiko yang sama berlaku untuk `contracts.number`, `booking_fee_invoices.no`, `cash_vouchers.no`, `cancellations.number`, `cash_transfers.no`, dan `subcon_retentions.retention_number`, karena semuanya juga tidak punya index unik. | numbering.py:126-128: `save_rule` hanya memeriksa reset ∈ RESET_OPTIONS, tidak memeriksa apakah pola memuat token bulan atau hari. Pola bawaan `{PREFIX}/{YYYY}/{SEQ}` (numbering_registry.py:63) dengan reset "monthly" membuka scope counter baru yang mulai dari 1 (numbering.py:156-163). `UNIQUE_INDEXES` di indexes.py:20+ tidak punya entri untuk `receipts.receipt_no` dan nomor-nomor di atas. Nomor dibuat di finance_engine.py:563/689 dan booking_fee.py:122. | E1: `PUT /api/numbering/receipt {"reset":"monthly"}` → 200 (preview KWT/2026/0001). Kwitansi AR berikutnya = KWT/2026/0001, sehingga ada **2 dokumen** bernomor sama. |
| T1 | **Tinggi** | Round-trip Excel data-mgmt mengubah "" menjadi null dan merusak kunci natural `ad_spend` | Setelah ekspor lalu impor file **tanpa edit**, input spend manual untuk kampanye dan tanggal yang sama membuat baris ke-2, bukan update. Pada restart berikutnya seed_phase43 menyisipkan ulang 12 baris sehingga ada **24 baris** dan total spend naik dari Rp 15,83 jt menjadi Rp 31,66 jt. CPL, ROAS, dan laporan iklan berlipat. | data_mgmt_excel.py:159-161 (`_cell_value` mengubah "" menjadi None untuk semua sel). ads_engine.py:75-76 dan 148-155 (`key_of` menormalkan nilai kosong ke "", bukan None). Index unik `uq_ad_spend_natural` (indexes.py:115-116) menganggap null ≠ "". seed_phase43.py:91 melakukan upsert dengan kunci "". | E2: commit tanpa edit → updated 22 (12 di ad_spend). E3: `POST /api/ads/spend` → dua baris `{adset_id: null}` dan `{adset_id: ""}`. Restart → 24 baris. |
| T2 | **Tinggi** | Impor lead melewati semua normalisasi dan bisa gagal di tengah | (a) Telepon disimpan mentah ("0812…"), bukan E.164, sehingga WA dan OTP portal gagal, dan lead menjadi **ganda** dengan "+62812…" karena dedup `create_lead` tidak berlaku. (b) Nomor yang persis sama dalam satu batch memicu **HTTP 500**: baris sebelumnya sudah tersimpan, sisanya hilang, dan tidak ada laporan parsial. (c) `stage_entered_at` tidak di-stamp, sehingga bergantung pada sweeper (lihat T5). (d) `source="partner"` tersimpan tanpa `partner_id`, sehingga atribusi dan fee mitra hilang. | routers/leads_router.py:218-240: phone (:228) dan email (:229) disimpan mentah, tanpa dedup, try/except, stamp jam tahap, atau atribusi mitra. Bandingkan dengan `create_lead` di :170-213, yang menormalkan, men-dedup, dan men-stamp di :204. Index unik `(org_id, phone)` di indexes.py:37 memicu DuplicateKeyError tanpa ditangani. | checks: "081270001111" dan "+6281270001111" adalah orang yang sama di 2 lead. E6: batch dengan duplikat → 500, hanya "E6 Satu" yang tersimpan, baris ke-3 hilang. Lead impor ber-`stage_clock_source: reconcile:updated_at`. |
| T3 | **Tinggi** | Identitas portal pembeli tidak di-scope per org dan peka huruf besar | (a) Pembeli yang emailnya tersimpan dengan huruf besar ("Audit.Langsung@…") **selalu mendapat 404** saat meminta OTP, baik dengan email apa adanya maupun huruf kecil. (b) Jika nomor HP yang sama ada di `org-sipro` dan `org-nusa`, portal auto-provision ke pelanggan `org-sipro`. Pembeli `org-nusa` tidak pernah bisa masuk ke portalnya dan malah diarahkan ke data tenant lain. | routers/portal_router.py:43-47: `_norm` me-lowercase email, padahal customers/leads menyimpan email apa adanya (leads_router.py:229 dan jalur create pelanggan). portal_router.py:50-60: `find_one({kind: val})` pada portal_users, customers, dan leads **tanpa filter `org_id`**. Fallback `ORG_ID` ada di :65. | E5: OTP email → 404/404. OTP telepon bersama → `portal_users.org_id = org-sipro`, padahal ada pelanggan di kedua org. |
| T4 | **Tinggi** | Batas periode GL: laporan memakai string UTC, sedangkan tutup periode memakai WIB | Jurnal otomatis menyimpan stempel waktu UTC. Contohnya 2026-12-31T18:00:00+00:00 (= 1 Jan 01:00 WIB): jurnal ini dikunci dan ditutup di periode **Januari** (`period_of`), tetapi muncul di Neraca Saldo, Laba-Rugi, dan arus kas **Desember**, karena filter membandingkan string. Akibatnya, transaksi pukul 00:00–07:00 WIB di hari pertama bulan masuk ke bulan yang salah. "Hari ini" di laporan juga memakai tanggal UTC, jadi sampai pukul 07:00 WIB laporan masih menunjuk hari kemarin. | gl_engine.py:160-161 (`d = date or now_iso()`): jurnal otomatis mendapat stempel UTC, sedangkan jurnal manual mendapat date-only. gl_reports.py:33-34 (`today_str` UTC), :46-47 (`end_exclusive`), dan :80-87 (`_date_query` berupa perbandingan string). Ini tidak konsisten dengan core_utils.py:57-74 (`period_of` mengonversi ke WIB), yang dipakai gl_periods.py:15/36-57. | `journal_entries.date` berisi 50 stempel waktu +00:00 dan 4 date-only. Penyebab terbukti deterministik dari kode. Kasus batas jam tidak direproduksi karena seed tidak berisi transaksi 17:00–24:00 UTC di akhir bulan. |
| T5 | **Tinggi** | Jam tahap hanya di-reconcile untuk org default | Dokumen tenant selain default yang tahapnya berubah lewat jalur tanpa `stamp` (impor lead, tugas, dokumen, AR) **tidak pernah** mendapat `stage_entered_at`. Akibatnya laporan durasi tahap, aging, dan SLA tenant kedua kosong atau salah, dan peringatan SLA tidak berjalan. | engine_sweepers.py:40: `clock.reconcile()` dipanggil tanpa org, sehingga memakai default `org_id=ORG_ID` (stage_clock.py:270). server.py:286 dan 379 juga hanya untuk `ORG_ID`. | E4: lead "Nusa Import B" (`org-nusa`) tetap tanpa `stage_entered_at` setelah `stage_clock_tick`. Di `org-sipro`, 10 customers, 5 AR, 2 dokumen, dan 13 leads baru terisi lewat reconcile. |
| S1 | Sedang | Tidak ada index pada `id` di 113 dari 116 koleksi berisi data, dan banyak kode bisnis tanpa index unik | Setiap GET/PUT berdasarkan `id` memindai seluruh dokumen org. Contoh dari explain: journal_entries 55, leads 51, dan notifications 206 dokumen diperiksa untuk 1 hasil, sehingga makin lambat seiring data tumbuh. DB juga tidak menjamin `id` unik, jadi impor atau insert ganda tidak ditolak. Kode master `promos.code`, `coupons.code`, `payment_schemes.code`, `agents.code`, `discount_schemes.code`, `allin_schemes.code`, `cost_components.code`, `kpr_disbursement_schemes.code`, dan `jobdesk_templates.code` juga bisa ganda. | seed_indexes.py:47 dan :103 hanya membuat index `users.id` dan `portal_users.id`. indexes.py:21 hanya `orgs.id`. Tidak ada index `id` atau kode lain. | Profil `index_information()` dan explain plan pada kueri `{id, org_id}`. |
| S2 | Sedang | `scheduled_at` appointment disimpan mentah dan menular ke SLA tugas | Satu field berisi 4 format sekaligus (+00:00, naive, Z, +07:00), sehingga urutan agenda (perbandingan string) salah. Nilai naive dibaca sebagai UTC oleh `period_of`/`_parse` (bergeser 7 jam). `tasks.due_date` dan `sla_due_at` ikut salah, sehingga eskalasi SLA terlalu cepat atau terlambat. | routers/leads_router.py:566 (disimpan apa adanya) dan :585-586 (disalin ke tugas). ai/propose_tools.py:68/77 dan ai/simulated.py:123 membuat "YYYY-MM-DDT10:00:00" tanpa zona. Frontend AgendaFormDialog.js:110 dan AppointmentDialog.js:55 mengirim `toISOString()` (Z). | Profil `appointments.scheduled_at` (4 format). `tasks.due_date` dan `tasks.sla_due_at` campur format. |
| S3 | Sedang | `due_date` tagihan AP berformat bebas | Nilai "31/12/2026" diterima. Tagihan itu **hilang dari proyeksi arus kas** keluar dan dari aging. Validator data-mgmt menandainya sebagai error, dan commit **melewati** baris tersebut, sehingga datanya tidak bisa diperbaiki lewat impor. | models.py:390 (`due_date: Optional[str]` tanpa validasi). finance_ap.py:10-20 menyimpan nilai mentah. finance_reports.py:18-27 (`_parse` mengembalikan None) dan :252-258 (tagihan dilewati). | flows2 (AP bill). Validator: error 1, commit skipped 1. |
| S4 | Sedang | Tanggal date-only dan stempel waktu bercampur dalam satu field | Filter `$lte "YYYY-MM-DD"` membuang stempel waktu pada hari yang sama, urutan tercampur, dan ekspor Excel campur tipe. Field terdampak: `journal_entries.date`, `spk` start/end, `permits.deadline`, `punch_items.due_date`, `progress_claims.due_date`, `tasks.due_date`, serta `deals.pricing.terms[].due_date` (8 naive) dibandingkan dengan `ar_invoices.items[].due_date` (+00:00). | gl_engine.py:160-161 (lihat T4). quotation_engine.py:175/198 meneruskan `today_iso_date()` (date-only) ke finance_engine.py:91-106/109+, sehingga `datetime.fromisoformat` menghasilkan nilai naive. Tidak ada konvensi tunggal: core_utils.py:14-15 (`now_iso` UTC) berdampingan dengan :50 (`today_iso_date`). Untuk spk, permits, punch, dan progress_claims, penyebab per modul **dugaan**: input form date-only bercampur `now_iso()`. | Profil `date_formats` per field. |
| S5 | Sedang | Salinan denormalisasi di luar DENORM_MAP menjadi basi | Setelah lead diganti nama, `deals.lead_name` dan `booking_fee_invoices.lead_name` tetap berisi nama lama. Daftar deal, invoice booking fee, dan dokumen SPR menampilkan nama lama, dan pencarian berdasarkan nama gagal. `unit_code` ada di 19 koleksi tetapi hanya 4 yang disinkronkan. | denorm.py:41-45 (leads hanya disinkronkan ke ar_invoices, appointments, dan surveys). Salinan dibuat di sales_reserve.py:69 dan booking_fee.py:42. Resync hanya berjalan saat startup (denorm.py:95-117). | checks `denorm_drift` setelah `PUT /leads/{id}` rename. |
| S6 | Sedang | Komisi ganda per deal tanpa pengaman DB | Deal A-01 punya **3 komisi** dengan basis 850 jt, 680 jt, dan 1,02 M, padahal harganya 850 jt. Laporan dan hutang komisi menjadi lebih saji. Karena idempotensinya berupa cek-lalu-insert, dua trigger yang berjalan bersamaan juga bisa membuat komisi ganda. | seed.py:457 (`insert_many` dua komisi tambahan di samping komisi dari engine). finance_commission.py:33 hanya melakukan `find_one` di level aplikasi, tanpa index unik `(org_id, deal_id)`. | checks `commission_dupes`, muncul juga di seed bersih. |
| S7 | Sedang | Peta referensi validator salah dan tidak lengkap, serta rujukan polimorfik berisi kode | Validator memberi **false positive** pada `commissions.scheme_id` (×2) dan **tidak memeriksa 62 nama field `*_id`**, misalnya `ap_bill_id`, `booking_fee_invoice_id`, `appointment_id`, `file_id`, dan `parent_id`. Akibatnya referensi yatim lolos saat impor. `notifications.related_entity_id` dan `tasks.related_entity_id` berisi kode jobdesk (13+13) dan periode penyusutan (12), sehingga tautan "buka dokumen" mati. | data_mgmt_full_schema.py:38 (`"scheme_id": "payment_schemes"`, padahal komisi memakai `commission_schemes`), dan REF_MAP tidak memetakan 62 nama field. workhub.py:353 (`entity_id = code`). fixed_assets.py:223 (entity id = periode). | 40 dangling dari 1.880 nilai, semuanya termasuk kasus di sini. |
| S8 | Sedang | Round-trip data-mgmt mengubah data tanpa edit pengguna | **22 baris ter-update** tanpa ada yang diedit. Konten `document_templates` (7) dan `documents` (2) dipangkas spasi akhirnya, sehingga dokumen legal SPR berubah diam-diam. `ad_spend` berubah dari "" menjadi null (12 baris, memicu T1). `kpr_disbursement_schemes.bank` juga berubah dari "" menjadi null. Audit trail terisi perubahan palsu. | data_mgmt_excel.py:159-161 (strip dan "" → None diterapkan ke semua sel string). Pembandingan baris di data_mgmt_full_session.py:160-233 menganggap perbedaan itu sebagai update. | E2: updated 22, unchanged 1.197, skipped 1. Setelah eksperimen masih ada 16 update. |
| R1 | Rendah | Enum ditulis setelah migrasi | Subkontraktor berspesialisasi "landscape" tidak ditemukan oleh filter "lansekap" sampai server di-restart. Ini berlaku untuk semua enum yang ditulis setelah kanonisasi. | seed_phase51.py:266 menulis "landscape". Kanonisasi `ENUM_FIELDS` hanya berjalan di `run_migrations` saat startup (server.py:209), yaitu sebelum seed fase. | Log boot 2: `subcontractors.specialty 'landscape'->'lansekap'`. |
| R2 | Rendah | Seed membuat dokumen tanpa salinan denormalisasi | Daftar deal dan inspeksi tampil tanpa kode unit atau nama proyek sampai restart pertama. | seed_phase49.py:120-128 dan seed_phase50.py:67-80 (deal tanpa `unit_code`). seed_phase50.py:182 (inspeksi tanpa `project_name`). Salinan baru terisi oleh resync saat startup berikutnya. | Log boot 2: `deals.unit_code` ×3 dan `inspections.project_name` ×2. |
| R3 | Rendah | `receipts.method = "deposit"` di luar daftar enum | Laporan per metode bayar tidak mengelompokkan kwitansi ini. | finance_engine.py:694. | checks enum. |
| R4 | Rendah | Pembulatan retensi AP memakai `round()` (banker's rounding) | Selisih Rp 1 pada nilai tepat ,5 dibandingkan modul lain yang memakai ROUND_HALF_UP (ads_engine.py:146). Masih berupa risiko dan belum terjadi pada data uji. | finance_ap.py:14. | 500.000,05 → 500.000; 24.999,975 → 25.000. |
| R5 | Rendah | `file_blobs` (61) dan `portal_otps` tidak punya `org_id` | Backup dan purge per org menyaring berdasarkan regex path. Blob yang path-nya tidak mengikuti konvensi ikut terbawa atau terlewat dari backup/purge tenant. | storage.py:110-115, seed.py:373/501 (insert langsung), data_mgmt_backup.py:54-55, dan data_mgmt_purge.py:74-76. | Profil tenancy. |
| R6 | Rendah | Koleksi tanpa `id` UUID dan konfigurasi yang bercampur penanda seed | `counters`, `file_blobs`, `build_policies`, `permission_settings`, dan 4 dari 5 dokumen `finance_configs` hanya punya ObjectId, sehingga baris-barisnya tidak bisa diidentifikasi oleh ekspor dan validator. `finance_configs` mencampur konfigurasi dengan penanda seed, jadi pembaca konfigurasi harus menyaring penanda tersebut. | seed_phase27.py:175, seed_phase28.py:91, dan seed_phase31.py:202. sequences.py (`_id = "{org}\|{scope}\|{year}"`). | Profil identitas. |
| R7 | Rendah | Noise di validator | Peringatan "Kolom baru (belum ada di DB): org_id" muncul **199 kali** (`org-nusa` 155, `org-sipro` 44) untuk setiap koleksi kosong, sehingga peringatan nyata tenggelam. | data_mgmt_full_export.py:88 (kolom fallback `id`/`org_id`) bertemu data_mgmt_full_validate.py:237/249. | app_validator_main.json |
| R8 | Rendah | Kualitas data seed | `campaigns.owner_email = "seed"` (×3) bukan email, sehingga filter dan notifikasi ke pemilik kampanye gagal. Dua subkontraktor berbagi satu nomor HP, dan beberapa email pelanggan/lead berhuruf besar (yang memicu T3a). | seed_phase43.py:71 (`actor="seed"`) diteruskan ke ads_engine.py:226 (`owner_email = ... or actor`). Data subkon berasal dari seed fase konstruksi (baris tidak ditelusuri). | Validator: warning ×3. checks phone. |
| D1 | dugaan | Banyak helper ber-default `org_id=ORG_ID` | Pemanggil yang lupa meneruskan org akan menulis ke tenant default tanpa error. | engine.py:16/26/60/76, finance_ap.py:10, stage_clock.py:270, dan portal_router.py:65. | Tidak terjadi di E4: alur owner `org-nusa` menulis `org_id` dengan benar. Hanya T5 yang terbukti. |

## 5. Eksperimen pembuktian

| # | Langkah | Hasil |
|---|---|---|
| E1 | Ubah reset aturan nomor `receipt` menjadi monthly lewat API, lalu buat kwitansi AR. | Diterima. Nomor baru KWT/2026/0001 sudah dipakai kwitansi lain, sehingga 2 dokumen bernomor sama. Aturan dikembalikan dengan DELETE. |
| E2 | Ekspor penuh lalu commit file yang sama tanpa edit (mode update). | updated 22, unchanged 1.197, skipped 1, deleted 0. |
| E3 | Setelah E2, `POST /api/ads/spend` dengan kampanye dan tanggal sama, lalu restart. | Baris spend menjadi ganda. Setelah restart ada 24 baris, total Rp 15,83 jt → Rp 31,66 jt. |
| E4 | Alur owner `org-nusa`: lead, impor, jurnal, dan counter. | `org_id` benar dan counter per org benar. Lead impor tanpa jam tahap setelah sweeper, dan teleponnya tetap mentah. |
| E5 | OTP portal dengan email berhuruf besar dan dengan HP yang sama di 2 org. | Email → 404/404. HP → di-provision ke pelanggan `org-sipro`. |
| E6 | Impor 3 lead dengan baris ke-1 dan ke-3 bernomor sama. | HTTP 500. Hanya baris 1 tersimpan, tanpa laporan parsial. |

## 6. Perbandingan dengan validator bawaan aplikasi

Validator `data_mgmt_full_validate.py` dan `data_mgmt_full_checks.py` dijalankan pada kondisi utama:

- **`org-sipro`:** 1.210 baris → 1.187 same, 22 update, 1 error. Cross-check: **0 temuan**.
- **`org-nusa`:** 53 baris, semuanya same.

**Yang ditangkap validator (6 jenis):**
- `campaigns.owner_email` tidak valid (×3);
- `commissions.scheme_id` (×2, **false positive**);
- email berhuruf besar di customers (×2) dan leads (×1);
- `ap_invoices.due_date` non-ISO (error);
- telepon lead belum berformat +62.

**Yang lolos dari validator:**
- K1 nomor kwitansi ganda. Setelah E1, validator tetap tidak melaporkan KWT/2026/0001 ganda.
- Telepon yang ganda setelah normalisasi.
- Salinan `lead_name` yang basi (S5).
- Komisi ganda (S6).
- Campuran zona waktu dan date-only (T4, S2, S4).
- Rujukan polimorfik dan 62 `*_id` yang tidak dipetakan (S7).
- Kekosongan jam tahap (T5).
- Validator justru **menyebabkan** T1 dan S8 lewat round-trip.

## 7. Alat dan keluaran

Semua berada di `/tmp/claude-0/-home-user-dadada/4c43c2dd-1aa7-553c-9e9f-59508645de56/scratchpad/audit-skema/`.

**Alat** (`tools/`):
- `audit_env.py`: env dan guard DB, yang menolak DB selain `estora_schema_audit`.
- `run_seed.py`: boot fresh atau ulang.
- `run_flows.py` dan `run_flows2.py`: alur API.
- `profile_db.py`: profiler yang bisa dipakai ulang.
- `checks_db.py`: cek domain.
- `run_app_validator.py`: validator bawaan aplikasi.
- `run_experiments.py` (E1, E2) dan `run_experiment3.py` s.d. `run_experiment6.py`.

**Keluaran** (`out/`):
- `profile_summary_{main,post_exp,fresh}.md` dan `profile_*.json`;
- `checks_{main,post_exp,fresh}.json`;
- `app_validator_{main,post_exp}.json`;
- `experiments.json` dan `experiment3..6.json`;
- `flows*.json`, `counts_*.json`, dan log boot/alur.

Laporan ini tidak memuat secret, API key, atau kata sandi bawaan.
