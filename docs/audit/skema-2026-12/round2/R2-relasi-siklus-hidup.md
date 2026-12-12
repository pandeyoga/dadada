# Audit Skema Data Putaran 2: Relasi dan Siklus Hidup (R2)

Tanggal: 12 Desember 2026
Cakupan: backend FastAPI + MongoDB (`backend/`), frontend React (`frontend/src`), dibaca statis (read-only).
Kaitan: melanjutkan audit putaran 1 (`docs/audit/2026-12-12-audit-skema-data.md`, temuan E-01..E-50, akar masalah AM-1..AM-9) serta lampiran A1 (sales/CRM) dan A2 (keuangan/konstruksi).
Sudut pandang laporan ini: **hubungan antar-entitas (siapa memegang referensi, kardinalitas, apa yang terjadi saat dihapus/dibatalkan)** dan **mesin status (nilai yang benar-benar ditulis, siapa penulisnya, transisi yang mungkin)**. Integritas mekanis (indeks, race), keamanan, eksperimen jalur tidak-bahagia, dan prototipe residen dikerjakan auditor lain. Di sini temuan itu hanya disinggung bila menjadi sebab sebuah cacat relasi.

Catatan metode:
- Semua bukti berupa `file:baris` dari pembacaan kode. Tidak ada data produksi yang dibaca dan tidak ada test suite yang dijalankan.
- **"dugaan"** menandai hal yang belum terbukti penuh, misalnya dampak yang bergantung pada data atau urutan klik yang tidak dicoba.
- Rujukan regulasi dikutip dari teks primer bila berhasil diambil (PP 12/2021 berhasil diekstrak dari PDF JDIH Kemenkeu). Bila hanya sumber sekunder yang tersedia, hal itu disebut terang-terangan. Laporan ini **bukan nasihat hukum**. Butir yang menyangkut kepatuhan perlu ditinjau konsultan hukum/notaris.

---

## 0. Ringkasan eksekutif

1. **Tidak ada "akar agregat" untuk sebuah penjualan.** Satu penjualan rumah tersebar di `deals`, `units` (dengan 4–5 penunjuk balik ke deal), `contracts`, `ar_invoices`, `contract_liabilities`, `revenue_recognitions`, `financing_apps`, `unit_handovers`, `cancellations`, `commissions`, `marketing_fees`, `booking_fee_invoices`. Setiap koleksi punya penulis sendiri. **Tidak satu pun penulis memeriksa status induknya** sebelum menulis, misalnya apakah kontraknya sudah batal, apakah deal masih aktif, atau apakah unit masih terikat ke deal yang sama. Akibatnya entitas yang sudah dibatalkan bisa "dihidupkan kembali" lewat pintu samping.
2. **Ada tiga konsep "BAST" yang tidak saling sinkron**, dan sebuah konsep keempat memakai salah satunya sebagai prasyarat AJB:
   - `unit_handovers` (serah terima fisik),
   - `contracts.legal.bast` (tonggak legal),
   - `deals.bast_at` + `revenue_recognitions` (tombol "BAST / Akui Pendapatan" di AR),
   - gerbang dokumen AJB, yang membaca `revenue_recognitions`.

   Pengakuan pendapatan (PSAK 72) dapat terjadi tanpa serah terima fisik, bahkan untuk deal yang sudah dibatalkan.
3. **Aturan pembatalan dan prasyarat PPJB di kode berbeda dari PP 12/2021**:
   - Potongan bawaan 35%/50% dari uang diterima.
   - Pengembalian dana menunggu unit terjual ulang.
   - Tidak ada dimensi "kelalaian siapa" atau "sebelum/sesudah PPJB".
   - Tidak ada batas 30 hari.
   - Prasyarat PPJB (sertifikat, PBG, PSU, keterbangunan 20% kawasan) tidak dimodelkan di tingkat proyek.
4. **Uang bank KPR tidak dikenali oleh pembatalan.** Saldo kewajiban kontrak, yang mencakup pencairan KPR, dihitung sebagai "uang diterima dari pembeli", dan permohonan KPR tidak ikut dibatalkan (dugaan dampak, statis).
5. **Hapus paksa dan hapus master** melepaskan unit atau lead tanpa memeriksa apakah unit itu masih milik deal yang sedang dihapus. Keduanya juga menghapus deal batal yang masih memiliki jejak keuangan.

Jumlah temuan R2: **32**. Rinciannya **3 Kritis, 13 Tinggi, 12 Sedang, 4 Rendah** (tabel di §5).

---

## 1. Model ER AKTUAL (direkonstruksi dari kode)

### 1.1 Tabel relasi

Keterangan kolom:
- **Pemegang**: dokumen yang menyimpan id pihak lain.
- **Cek tulis**: apakah keberadaan atau status induk diperiksa saat menulis.
- **Hapus/batal**: apa yang terjadi pada anak saat induk dihapus atau dibatalkan.
- **Denorm**: salinan nilai dan apakah ada sinkronisasinya (`denorm.py` DENORM_MAP).

| # | Relasi | Kardinalitas nyata | Pemegang | Cek tulis | Hapus / batal | Denorm & sinkron | Bukti |
|---|---|---|---|---|---|---|---|
| 1 | Project → Cluster → Block → Unit | 1:N bertingkat | anak (`project_id`, `cluster_id`, `block`) | ada di masterplan | RESTRICT: cluster/blok menolak dihapus bila ada unit. Penghalang hapus proyek hanya membaca `reserved/booked/sold`, **bukan `handed_over`** | Unit menyalin `project_name`, `cluster_code`, `block`, `unit_type_code`, `type`. DENORM_MAP `projects` hanya menyinkronkan 11 koleksi konstruksi, **bukan units/deals/contracts** | `masterplan.py:24`; `master_delete.py:126-139`; `denorm.py:21-72` |
| 2 | UnitType → Unit | 1:N | unit (`unit_type_id` + salinan `type`) | ya | — | Nama tipe bisa diganti (`catalog.update_unit_type`); `units.type` menjadi basi | `catalog` + `denorm.py` (tidak ada entri unit_types) |
| 3 | Lead → Deal | 1:N | deal (`lead_id`) | ya; batas `max_active_per_lead` dihitung dengan `count`, bukan batasan | Hapus lead: deal batal/"lost" **ikut dihapus** (`delete_many`) walau punya kwitansi/jurnal | `lead_name` di units/deals. DENORM_MAP `leads` hanya untuk ar_invoices/appointments/surveys | `deals_router.py:155-175`; `master_delete.py:30-52` |
| 4 | Unit ↔ Deal | historis 1:N, seharusnya 1:0..1 aktif | **dua arah**: `deals.unit_id` dan di unit `reserved_by_deal`, `booked_by_deal`, `sold_by_deal`, `deal_id` (+`contract_id`, `customer_id`, `lead_id`, `handover_id`) | hold awal memakai CAS (`status:"available"`). Booking: **tanpa CAS, tanpa cek `reserved_by_deal == deal`** | Pelepasan unit berbeda per jalur (lihat §2.1); purge hanya mereset 4 field | tidak dimodelkan sebagai denorm | `sales_reserve.py:62-81`; `deals_router.py:405-436`; `data_mgmt_purge.py:113-116` |
| 5 | Lead ↔ Customer | N:M de facto | customer (`lead_id` skalar **pertama** + `lead_ids[]`) | konversi menggabungkan ke customer yang ditemukan lewat NIK/telepon | — | identitas (`diri`) ditimpa saat merge (dugaan risiko) | `customer_convert.py:260-297` |
| 6 | Deal → Customer | N:1 | deal (`customer_id`), diisi saat konversi/kontrak | ya | — | `customer_name` di contracts/AR; DENORM_MAP `customers` hanya complaints/financing_apps | `contracts_engine.py:278-331` |
| 7 | Deal → Contract | 1:0..1 | contract (`deal_id`), unik `(org_id, deal_id)` | ya | kontrak batal **tidak mencegah** langkah legal berikutnya | `customer_name`, `unit_code`, `project_name` tanpa sinkron | `indexes.py`; `contracts_engine.py:630-731` |
| 8 | Deal → PaymentScheme | N:1 | deal (`scheme_id`) | ya | 5 jalur *replace* AR dengan penjaga berbeda (§2.4) | item AR dibangun ulang dari skema | `payment_scheme_engine.py:330-366`; `ar_router.py:164-180` |
| 9 | Deal → AR invoice (+items tertanam) | 1:0..1 | AR (`deal_id`), unik | ya | batal: `_void_ar` membiarkan invoice berstatus **`paid` tetap `paid`** | `unit_code`, `customer_name`. `_recalc_invoice` menulis `units.payment_status` lewat `inv.unit_id` **tanpa syarat** | `seed_indexes.py:85`; `cancellation_engine.py:280-307`; `finance_engine.py:489-499` |
| 10 | Receipt → Deal / AR item | N:1, alokasi `items[].id` | receipt (`deal_id`, `allocations[]`, salinan `unit_id`) | tidak ada cek status deal/AR/kontrak | tidak ada field status (ada = sah). Koreksi: `bank_match` menulis `status:"void"` + jurnal balik, **atau** `force_delete` menghapus keras | `unit_code` | `finance_engine.py:513-600`; `bank_match.py:300-325`; `force_delete.py:167-179` |
| 11 | Deal → BookingFee invoice | 1:0..1 (hanya di kode) | invoice (`deal_id`) | dedup aplikasi, **tanpa indeks unik** | batal dengan pembayaran sebagian → `cancelled` | — | `booking_fee.py:24-55,162-169` |
| 12 | Deal → FinancingApp (KPR) | **1:N** (tidak unik) | app (`deal_id`) | jalur lama tanpa cek unik | pembatalan kontrak **tidak menyentuh** app KPR | dua bentuk dokumen (E-28); akad dicerminkan ke `contracts.legal.akad_kredit` | `seed_indexes.py:96`; `financing_router.py:41-70` |
| 13 | FinancingApp → pencairan/retensi | 1:N | tertanam/terkait app | syarat akad + plafon | — | syarat tranche `serah_terima` membaca **`contracts.legal.bast`**, bukan `unit_handovers` | `kpr_disburse.py:167-173,176-250` |
| 14 | Unit → UnitHandover (BAST fisik) | 1:N (satu `issued` hanya di kode) | handover (`unit_id`); deal dicari dari penunjuk unit | cek-lalu-sisip, tanpa indeks unik "satu terbit per unit" | batal: status unit ditebak (`sold` bila ada `deal_id`, selain itu `available`). `deals.handover_id`, `legal.bast`, dan revrec **tidak dibalik** | — | `handover_engine.py:97-102,299-381,383-418` |
| 15 | UnitHandover → WarrantyClaim | 1:N | klaim (`unit_id` + handover aktif) | ya, wajib ada handover aktif | RESTRICT: handover tak bisa dibatalkan bila ada klaim terbuka (**baik**) | — | `warranty_engine.py`; `handover_engine.py:391-397` |
| 16 | Complaint → Customer / Deal / Unit | N:1 | complaint | jalur manual: `unit_id` tidak divalidasi terhadap deal pembeli; lookup unit tanpa org | — | `customer_name`, `unit_code` | `complaints_router.py:40-80` |
| 17 | Deal → Commission | 1:N (seharusnya 1:1 per penerima/pemicu) | commission (`deal_id`) | dedup `find_one`, tanpa indeks unik; tidak ada cek status deal | pembatalan **tidak** membalik komisi | — | `finance_commission.py:23-75` |
| 18 | Deal → MarketingFee (mitra) | 1:N per pemicu | fee (`deal_id`, `trigger`) | pemetaan pemicu dari event | pembatalan tidak membalik | — | `partner_engine.py:28-36` |
| 19 | Contract → Cancellation → RefundDebt | 1:N | cancellation (`contract_id`, `deal_id`) | cek "permohonan terbuka" di kode | — | — | `cancellation_engine.py:146-184,398-490` |
| 20 | Journal → sumber | N:1 | journal (`source_type`, `source_id`, `source_event`) | idempoten pada `source_event = "ev:" + id event`, **bukan kunci bisnis** | tidak ada status, tidak ada pembalik generik. `force_delete` menghapus keras | migrasi menulis ulang baris jurnal | `gl_engine.py:113-185,384-397`; `cash_bank.py:85-103` |
| 21 | PO → GRN → AP bill → payments_out | 1:N | bill (`po_id`) + PO (daftar bill), ditulis 2 langkah | — | PO boleh `cancelled` walau sudah ada GRN/bill | vendor sebagai **teks** di AP | `procurement_router.py:199-209,361-373`; `finance_ap.py` |
| 22 | Unit → progres konstruksi | 1:1 (field di unit) | unit (`construction_status`, `construction_progress`) | — | — | dipakai pembatalan (dasar potongan) dan gerbang dokumen PPJB | `cancellation_engine.py:86-98`; `documents_router.py:88-91` |
| 23 | PortalUser → Customer / Lead | N:1 | portal_user (`customer_id` **atau** `lead_id`) | auto-provision dari telepon/email **tanpa filter org** | — | `name`, `phone` disalin | `portal_router.py:48-70` |
| 24 | Pembeli portal → Deal | — | diturunkan: `customer.lead_id` (skalar) → `deals.lead_id` | — | deal batal ikut tampil; deal dari lead kedua (`lead_ids[]`) **tidak tampil** | — | `complaint_intake.py:25-31` |
| 25 | AI conversation → pemilik | N:1 | `ai_conversations.owner_id`, `ai_messages.conversation_id` | — | — | REF_MAP memetakan `conversation_id → conversations` (koleksi WA yang berbeda) | `ai/conversations.py:14-49`; `data_mgmt_full_schema.py:30-46` (E-43, E-35) |

### 1.2 Peta relasi "yang dipercaya" vs yang benar-benar ditulis

Tiga registri manual menggambarkan relasi secara berbeda dari tulisan nyata (AM-9):

- **REF_MAP** (`data_mgmt_full_schema.py:30-46`):
  - `scheme_id → payment_schemes` salah untuk komisi.
  - `conversation_id → conversations` salah untuk `ai_messages`.
  - `partner_id → agents`.
  - `ap_invoice_id → ap_invoices`, padahal field nyata `bill_id`.
  - Tidak ada `handover_id`, financing, cancellation, atau booking fee.
- **force_delete** (`force_delete.py:21-29`):
  - Mencantumkan koleksi hantu yang tidak ditulis siapa pun: `kpr_disbursements`, `late_fees`, `refund_debts`, `pdc_cheques`, `kpr_stages`, `contract_documents`.
  - Tidak menyentuh `warranty_claims`, `complaints`, `marketing_fees`, `pdc_instruments`.
- **DENORM_MAP** (`denorm.py:21-72`):
  - Tidak ada entri untuk agents dan contracts.
  - Salinan hierarki di unit tidak disinkronkan.

Akibatnya alat pemeliharaan (hapus, purge, cek integritas) bekerja atas peta yang salah.

### 1.3 Diagram ER AKTUAL (inti, disederhanakan)

```mermaid
erDiagram
  PROJECT ||--o{ CLUSTER : "project_id"
  CLUSTER ||--o{ BLOCK : "cluster_id"
  PROJECT ||--o{ UNIT : "project_id + salinan project_name"
  UNIT_TYPE ||--o{ UNIT : "unit_type_id + salinan type"
  LEAD ||--o{ DEAL : "deal.lead_id"
  UNIT ||--o{ DEAL : "deal.unit_id (tanpa unik deal aktif)"
  UNIT }o..o| DEAL : "unit.reserved_by_deal / booked_by_deal / sold_by_deal / deal_id"
  CUSTOMER }o..o{ LEAD : "customer.lead_id skalar + lead_ids[]"
  CUSTOMER ||--o{ DEAL : "deal.customer_id"
  DEAL ||--o| CONTRACT : "unik (org, deal_id)"
  DEAL ||--o| AR_INVOICE : "unik (org, deal_id), items tertanam"
  AR_INVOICE ||--o{ RECEIPT : "receipt.deal_id + allocations item_id"
  DEAL ||--o| CONTRACT_LIABILITY : "unik (org, deal_id)"
  DEAL ||--o| REVENUE_RECOGNITION : "BAST versi AR"
  DEAL ||--o{ FINANCING_APP : "deal_id TIDAK unik"
  DEAL ||--o| BOOKING_FEE_INVOICE : "unik hanya di kode"
  CONTRACT ||--o{ CANCELLATION : "contract_id"
  CANCELLATION ||--o| REFUND_DEBT : "cancellation_id"
  UNIT ||--o{ UNIT_HANDOVER : "unit_id (BUKAN deal_id)"
  DEAL }o..o| UNIT_HANDOVER : "deal.handover_id (tidak dibalik saat batal)"
  CONTRACT ||--o| LEGAL_BAST : "contracts.legal.bast (konsep BAST ke-2)"
  UNIT_HANDOVER ||--o{ WARRANTY_CLAIM : "unit_id + handover aktif"
  DEAL ||--o{ COMMISSION : "deal_id tanpa unik"
  DEAL ||--o{ MARKETING_FEE : "deal_id + trigger"
  JOURNAL }o--|| EVENT : "source_event = ev + id event"
  PORTAL_USER }o--o| CUSTOMER : "customer_id ATAU lead_id"
  PORTAL_USER }o--o| LEAD : "lead_id (pemegang reservasi)"
  PO ||--o{ GRN : "po_id"
  PO ||--o{ AP_BILL : "po_id, ditautkan 2 langkah"
  VENDOR_TEXT ||--o{ AP_BILL : "nama vendor teks"
```

Hal yang perlu dibaca dari diagram:
- Relasi bertitik (`..`) adalah **penunjuk ganda tanpa satu pemilik**.
- Unit ke deal memiliki 1 relasi maju dan 4 penunjuk balik.
- BAST punya 3 tempat: `UNIT_HANDOVER`, `LEGAL_BAST`, `REVENUE_RECOGNITION`.
- Jurnal terikat ke id event, bukan ke kunci bisnis.

---

## 2. Mesin status AKTUAL

Untuk tiap entitas: nilai yang ditulis, penulis, transisi, lalu status yang ilegal/tak terjangkau/ambigu.

### 2.1 Unit (`units.status`)

Enum (`reference_p39.py`, menimpa `reference_groups.py` lewat `GROUPS.update`): `available`, `reserved`, `booked`, `sold`, `handed_over`, `blocked`. Label `blocked` ("Terjual (lunas/akad)") bertentangan dengan pemakaiannya sebagai "diblokir" oleh `toggle_unit_block`. Ambiguitas makna ini sudah dicatat di putaran 1.

| Transisi | Penulis | Penjaga |
|---|---|---|
| available → reserved | `sales_reserve.py:62-81` | CAS `{status:"available"}` (baik) |
| reserved → booked | `deals_router.book_deal` `:405-436` | cek status deal lalu update by id; unit di-update by id **tanpa** cek `reserved_by_deal == deal` |
| reserved/booked → available | `deal_cancel.py:62-75` | **tanpa** filter kepemilikan |
| reserved → available | sweeper `engine_sweepers.py:13-26` | tanpa org, tanpa filter kepemilikan |
| booked → available | `cancellation_engine._release_unit` `:256-277` | atomik dengan filter kepemilikan (baik) |
| * → sold | `deals_router.sign_ajb` (lama), `contracts_engine.legal_advance` AJB `:710-716`, `finance_engine.recognize_revenue` `:770-771` | **tidak satu pun** memeriksa status unit/deal saat ini |
| * → handed_over | `handover_engine.issue` `:299-381` | checklist; deal tidak wajib (lihat R2-06) |
| handed_over → sold / available | `handover_engine.cancel` `:383-418` | **menebak**: `sold` bila ada `deal_id`, selain itu `available` |
| handed_over → sold | `recognize_revenue` (regresi) | tanpa cek |
| available ↔ blocked | `masterplan.toggle_unit_block` | ya |
| * → available | `force_delete.py:109-116`, `data_mgmt_purge.py:113-116` | **tanpa** cek pemilik |

Dimensi yang dicampur ke dalam satu atau beberapa field unit:
- `status` (komersial),
- `payment_status` (cermin AR, ditulis `_recalc_invoice`),
- `construction_status`/`construction_progress` (fisik),
- penanda legal: tidak ada field sertifikat/pecah SHGB per unit, dan AJB hanya tercermin sebagai `sold`.

```mermaid
stateDiagram-v2
  [*] --> available
  available --> reserved: hold (CAS)
  reserved --> booked: book_deal (tanpa CAS)
  reserved --> available: sweeper / deal_cancel (tanpa cek pemilik)
  booked --> available: cancellation (CAS) / deal_cancel / force_delete
  booked --> sold: AJB lama / legal_advance AJB / recognize_revenue
  available --> sold: legal_advance AJB pada kontrak batal (cacat)
  sold --> handed_over: handover issue
  booked --> handed_over: handover issue
  available --> handed_over: handover tanpa pembeli (cacat)
  handed_over --> sold: handover cancel (tebakan) / recognize_revenue (regresi)
  handed_over --> available: handover cancel tanpa deal_id
  sold --> available: force_delete / purge
  available --> blocked: toggle
  blocked --> available: toggle
```

### 2.2 Deal (`deals.status`) + `deals.legal_stage`

Enum `deal_status`: `reserved`, `booked`, `completed`, `cancelled`. Nilai yang ditulis atau dibaca **di luar enum**:
- `expired`: sweeper.
- `closed`: chip hitung `deals_router.py:103-104`, tidak pernah ditulis.
- `lost`: dibaca `master_delete`.
- `canceled`: typo, `lead_lifecycle.py:57`.

Ada dimensi kedua `deals.legal_stage` (`reserved/booked/ppjb/ajb`) yang tumpang tindih dengan `contracts.legal_stage`.

Penulis `completed`:
- `sign_ajb` lama: AJB **tanpa cek pembayaran**, hanya mencatat `outstanding_at_ajb` (`deals_router.py:537-556`).
- `legal_advance` AJB.
- `recognize_revenue` (BAST versi AR).

Tak satu pun menolak bila deal sudah `cancelled`. Akibatnya **cancelled → completed** adalah transisi yang terjangkau (R2-01, R2-02).

### 2.3 Kontrak (`contracts.state`, `contracts.legal_stage`, `contracts.legal.*`)

- `state`: `draft → active → completed | cancelled` (`reference_p53.py`). Label `completed` berarti "Selesai (lunas + serah terima + AJB)", tetapi nilai ini **ditulis saat AJB saja** (`contracts_engine.py:714-715`), termasuk dari `draft` dan dari `cancelled`.
- `legal_stage` = **tahap yang terakhir dicatat**, bukan tahap tertinggi (`:677`). Mencatat `bast` setelah `ajb` membuat `legal_stage` mundur ke `bast`.
- `customers.contract_legal_stage` adalah skalar yang ditimpa oleh kontrak mana pun milik customer itu (`:691-693`). Untuk customer dengan 2 unit, nilainya tidak bermakna.
- Gerbang (`legal_gates` `:396-500`):
  - **PPJB** hanya mensyaratkan DP terbayar.
  - **BAST** mensyaratkan ada `unit_handovers` dengan `state ∉ {"dibatalkan"}`, padahal nilai nyata `issued/cancelled`. Handover yang **dibatalkan tetap lolos**, dan pencariannya per **unit**, bukan per deal, sehingga BAST pembeli lama ikut terhitung.
  - **AJB KPR** cukup PPJB + akad.
  - Sebagian penahan dapat dikecualikan dengan alasan + berkas.
- `legal_advance` (`:630-731`) **tidak memeriksa `contract.state` maupun `deal.status`**.

### 2.4 AR invoice dan item

Enum `ar_status`: `unpaid/partial/paid`. Nilai **di luar enum** yang ditulis: `cancelled` (`deal_cancel._void_ar` `:78-88`; `cancellation_engine._void_ar`).

Cacat transisi:
- `_allocate` (`finance_engine.py:423-478`) **tidak melewati item `cancelled`**, dan `_recalc_invoice` (`:489-499`) menghitung ulang status dari angka. Pembayaran ke AR batal mengubahnya kembali menjadi `partial/paid` (**cancelled → partial/paid**).
- AR yang sudah `paid` sebelum batal **tetap `paid`** (`cancellation_engine.py:280-307`). Layar AR lalu menampilkan tombol "BAST / Akui Pendapatan" (`ArDetailSheet.js:249`).
- Lima jalur *replace* jadwal memiliki penjaga yang berbeda:

| Jalur | Penjaga |
|---|---|
| `payment_scheme_engine` | menolak bila ada kwitansi nyata |
| `contracts.set_scheme` | menolak setelah tahap legal |
| `activate` | selalu replace |
| `customer_convert._repoint_deal_scheme` | replace |
| **`POST /ar/{deal}/schedule`** | **tanpa penjaga**: deal batal, tahap legal, dan revrec tidak diperiksa. Juga `tax_records.delete_many` (`finance_engine.py:390`) |

### 2.5 Kwitansi (`receipts`)

- Tidak ada field siklus hidup. Kwitansi sah selama dokumennya ada.
- Dua jalur koreksi:
  - `bank_match` menulis `status:"void"` + jurnal balik (pola yang benar).
  - `force_delete.delete_receipt` menghapus keras dan menulis `units.payment_status` lewat `inv.unit_id`.
- Pembaca yang menjumlah kwitansi belum tentu menyaring `void` (dugaan; E-18).

### 2.6 KPR (`financing_apps.status` + `kpr_stage`)

Dua dimensi:
- `status` (`draft/submitted/approved/rejected/disbursing/done`),
- `kpr_stage` (`berkas_lengkap … pencairan, ditolak, batal`).

Penulisnya:
- `kpr_engine.kpr_advance` memetakan `sp3k → approved` dan `diajukan → submitted`.
- `financing_router` PUT bebas menulis status (`:104-116`).
- Lolos SLIK langsung menulis `approved` (`:119-138`), padahal lolos SLIK ≠ SP3K.
- `batal` ada di enum tetapi **tidak pernah ditulis** oleh pembatalan kontrak.
- `kpr.akad` hanya di-emit pada **pencairan pertama** lewat router lama. Akad yang dicatat lewat jalur kontrak tidak meng-emit apa pun.

### 2.7 Serah terima (`unit_handovers.state`)

- Nilai: `issued → cancelled`.
- Hanya `issued` yang dibuat. Checklist memberi `MISSING` yang tidak menahan untuk "tidak ada deal", "tidak ada AR", dan "tidak ada dokumen" (`handover_engine.py:129-280`).
- Tidak ada indeks unik "satu `issued` per unit". Pemeriksaan berupa cek-lalu-sisip.
- Pembatalan tidak membalik `deals.handover_id`/`handed_over_at`, `contracts.legal.bast`, maupun `revenue_recognitions`.

### 2.8 Lead (`leads.stage`)

- `MANUAL_FLOW` membolehkan `booking → lost` secara manual walau masih ada deal aktif.
- Makna `won` bertentangan:
  - docstring: won hanya dari event legal (`deal.ajb/deal.sold`),
  - `customer_convert.py:323-330`: won saat konversi (default `won_trigger = spr_signed`, `settings_store.py:66`).
- Keputusan pembatalan menulis `lead = lost` walau lead masih punya deal aktif lain.

### 2.9 Jurnal

- Tidak ada `status`: keberadaan berarti terposting.
- Tidak ada fungsi pembalik generik. Hanya `pdc_engine._reverse_pair` dan `bank_match` yang membalik.
- Migrasi `cash_bank._migrate_header_lines` (`cash_bank.py:85-103`) **menulis ulang baris jurnal yang sudah ada**. Jejak `migrated_from` ada, tetapi prinsip tidak-bisa-diubah dilanggar.
- `force_delete` menghapus jurnal keras (`force_delete.py:87`).

### 2.10 Komisi

- Enum: `pending/approved/paid`, tanpa `cancelled`.
- `approve_commission` (`finance_commission.py:62-75`) hanya berhenti bila status = `approved`. Komisi yang sudah **`paid` dapat disetujui ulang**, sehingga:
  - status mundur ke `approved`,
  - `commission.approved` di-emit lagi,
  - jurnal akrual baru dibuat (kunci `ev:<id event>` baru, `gl_engine.py:384-397`),
  - komisi siap dibayar lagi.

### 2.11 AP dan PO

- **AP bill**: `pending_approval → approved → partial → paid`. Tidak ada `rejected/void`. Vendor berupa teks.
- **PO**: `draft → approved → partially_received → received`, ditambah `cancelled`.
  - `closed` dibaca (`procurement_router.py:79,203,331`) tetapi tidak pernah ditulis, jadi tak terjangkau.
  - Pembatalan diizinkan dari `approved/partially_received` walau sudah ada GRN atau bill (`:199-209`).
  - Tautan bill ke PO ditulis dalam dua update terpisah (`:361-373`).

### 2.12 Booking fee

- Satu invoice per deal hanya dijaga kode.
- `pay` tidak memeriksa status deal (`booking_fee.py:102-160`).
- `cancel` menulis `cancelled` walau ada pembayaran sebagian (`:162-169`).
- Pada saat booking, BF dipakai otomatis ke AR sehingga `ar.paid > 0`. Lihat jalan buntu R2-19.

---

## 3. Model IDEAL menurut regulasi dan standar

### 3.1 Apa kata regulasi (teks primer PP 12/2021)

PP 12/2021 (perubahan PP 14/2016 tentang Penyelenggaraan Perumahan dan Kawasan Permukiman) menyisipkan Pasal 22A–22M yang mengatur **Sistem PPJB**. Isinya yang relevan dengan model data:

- **Pasal 22 ayat (3)–(5) dan Pasal 22I ayat (1):** PPJB hanya dilakukan setelah pelaku pembangunan memenuhi persyaratan kepastian atas:
  - a. status kepemilikan tanah,
  - b. hal yang diperjanjikan,
  - c. PBG,
  - d. ketersediaan Prasarana, Sarana, dan Utilitas Umum,
  - e. keterbangunan paling sedikit 20%.
- **Pasal 22I ayat (2)–(8) (cara membuktikan):**
  - Sertifikat hak atas tanah diperlihatkan saat penandatanganan PPJB.
  - Salinan PBG diserahkan.
  - PSU dibuktikan dengan terbangunnya paling sedikit jalan dan drainase, lokasi sarana, dan surat pernyataan listrik/air.
  - Keterbangunan rumah tunggal/deret adalah "paling sedikit 20% dari seluruh jumlah unit Rumah serta ketersediaan PSU dalam suatu Perumahan", menurut laporan konsultan pengawas/MK.

  → **Ini prasyarat tingkat PROYEK/KAWASAN**, bukan progres satu unit.
- **Pasal 22C (syarat Pemasaran):** kepastian peruntukan ruang (KRK), kepastian hak atas tanah (sertifikat atas nama pelaku pembangunan/pemilik yang dikerjasamakan), kepastian status penguasaan rumah (SHM/SHGB/HP yang akan terbit), perizinan (PBG), dan jaminan pembangunan dari lembaga penjamin.
- **Pasal 22F:** pembayaran saat Pemasaran menjadi bagian harga. Pelaku wajib menyampaikan jadwal pembangunan, jadwal penandatanganan PPJB, serta jadwal AJB dan serah terima.
- **Pasal 22H (batal SEBELUM PPJB, saat Pemasaran):**
  - (1)–(2) Pelaku lalai memenuhi jadwal → seluruh pembayaran dikembalikan.
  - (3) Batal bukan karena kelalaian pelaku → pengembalian dengan potongan 20% dari pembayaran yang diterima ditambah pajak yang diperhitungkan. Hasil ekstraksi PDF berbunyi "paling rendah", yang perlu dicek ke naskah asli.
  - (4) **KPR tidak disetujui bank → potongan 10% dari pembayaran yang diterima** + pajak.
  - (5) Pembatalan tertulis.
  - (6) **Pengembalian paling lambat 30 hari kalender** sejak surat pembatalan ditandatangani.
  - (7) **Denda 1‰ per hari** keterlambatan.
- **Pasal 22J:** isi minimal PPJB memuat antara lain waktu serah terima, pemeliharaan bangunan, pengalihan hak, serta pembatalan dan berakhirnya PPJB.
- **Pasal 22K:** calon pembeli berhak mempelajari PPJB paling singkat 7 hari kerja, dan PPJB ditandatangani di hadapan notaris.
- **Pasal 22L:**
  - (1) **Pelaku tidak boleh menarik dana lebih dari 80% sebelum persyaratan PPJB terpenuhi.**
  - (2) Batal setelah PPJB karena kelalaian pelaku → pembayaran dikembalikan.
  - (3) Kelalaian pembeli dengan pembayaran ≤10% harga transaksi → seluruhnya menjadi hak pelaku.
  - (4) Kelalaian pembeli dengan pembayaran >10% → pelaku berhak memotong **10% dari harga transaksi**.
- **Permen PUPR 11/PRT/M/2019** (Sistem PPJB Rumah) sebelumnya memuat aturan serupa. Satu basis data regulasi mencatatnya "tidak aktif", dan sumber sekunder menyebut ketentuannya kini ada di PP 12/2021. Status keberlakuannya **perlu diverifikasi** (dugaan). Laporan ini berpegang pada PP 12/2021.
- **AJB dan pendaftaran:** peralihan hak atas tanah karena jual beli hanya dapat didaftarkan bila dibuktikan dengan akta PPAT (PP 24/1997 Pasal 37 ayat (1), sebagaimana telah diubah PP 18/2021; sumber sekunder Hukumonline). Konsekuensi data: AJB adalah tonggak legal yang memerlukan **objek hak yang sudah terdefinisi**, yaitu sertifikat pecahan (SHGB/SHM) per kavling. Pembatalan **setelah AJB** bukan lagi "pembatalan PPJB", melainkan perbuatan hukum baru (jual kembali/pembatalan akta).
- **Kegagalan bangunan:** UU 2/2017 Pasal 65 mengatur tanggung jawab penyedia jasa atas kegagalan bangunan sesuai umur rencana, dengan batas 10 tahun untuk umur rencana di atas 10 tahun. Titik awalnya berdasarkan penyerahan akhir; teks ini hanya terkonfirmasi sebagian. Konsekuensi data: masa garansi/pemeliharaan diukur dari **tanggal serah terima yang sah**, sehingga BAST harus tunggal dan dapat dipercaya.

### 3.2 Standar akuntansi (PSAK 72 / IFRS 15)

- Pendapatan diakui saat atau selama kewajiban pelaksanaan dipenuhi, yaitu saat pelanggan memperoleh pengendalian.
- Untuk kewajiban yang dipenuhi **pada waktu tertentu**, indikator pengalihan pengendalian (materi DSAK IAI, paragraf 38) adalah:
  - entitas memiliki hak kini atas pembayaran,
  - pelanggan memiliki hak kepemilikan legal,
  - entitas telah mengalihkan kepemilikan fisik,
  - pelanggan memiliki risiko dan manfaat signifikan,
  - pelanggan telah menerima aset.
- Kontrak disajikan sebagai aset kontrak atau **liabilitas kontrak**, bergantung pada hubungan kinerja dan pembayaran.
- Konsekuensi data:
  1. Pengakuan pendapatan adalah **akibat** dari tonggak pengalihan pengendalian (BAST fisik dan/atau AJB, menurut kebijakan akuntansi tertulis perusahaan), bukan tombol yang berdiri sendiri.
  2. Liabilitas kontrak hanya berisi uang **pelanggan**. Uang pencairan bank KPR adalah penyelesaian piutang dari pihak ketiga dan perlu dibedakan sumbernya.
  3. Pembatalan sebelum pengalihan pengendalian membalik liabilitas kontrak, bukan pendapatan. Pembatalan setelah pengakuan memerlukan jurnal pembalik yang eksplisit.
- Penomoran PSAK sejak 2024 mengalami perubahan (PSAK 72 kini dirujuk sebagai PSAK 115; **perlu verifikasi**). Substansinya sama dengan IFRS 15.

### 3.3 Prinsip desain (DDD dan aksi referensial)

- **Agregat** adalah sekelompok objek domain yang diperlakukan sebagai satu unit. "Any references from outside the aggregate should only go to the aggregate root", dan "Transactions should not cross aggregate boundaries" (Fowler, *DDD_Aggregate*).
- **Aksi referensial** SQL memberi kosakata yang tepat untuk tiap relasi (PostgreSQL docs):
  - `RESTRICT`: mencegah induk dihapus,
  - `CASCADE`: anak ikut terhapus,
  - `SET NULL`,
  - `NO ACTION`.

  MongoDB tidak memilikinya, jadi **setiap relasi perlu keputusan tertulis** yang dijalankan oleh satu layanan.
- **MongoDB:**
  - operasi satu dokumen bersifat atomik,
  - transaksi multi-dokumen tersedia di replica set tetapi "should not be a replacement for effective schema design",
  - indeks unik parsial hanya berlaku pada dokumen yang memenuhi filter.

  Konsekuensinya, invarian "satu X aktif per Y" paling murah ditegakkan dengan **field kunci-aktif + indeks unik parsial** (`$exists`/`$type`), yang tidak bergantung pada dukungan `$in` di versi server. Versi server yang dipakai tidak tercatat di repo (motor 3.3.1 / pymongo 4.6.3).

### 3.4 Batas konteks dan agregat yang diusulkan

| Konteks | Akar agregat | Isi yang dimiliki | Berkomunikasi lewat |
|---|---|---|---|
| Inventori & Proyek | `Project` (izin, sertifikat induk, PBG, PSU, laporan keterbangunan), `Unit` (status ketersediaan, judul hak/sertifikat pecahan) | `Unit.current_sale_id` hanya diubah oleh event Sale | event `sale.*` |
| Penjualan | **`Sale`** (deal + kontrak menjadi satu siklus) | reservasi (NUP/BF + kedaluwarsa), SPR, PPJB, tonggak legal, para pihak (pembeli/co-buyer), skema bayar, status | event ke Billing, Financing, Handover, Commission |
| Tagihan (AR) | `Receivable` per Sale | jadwal (item), alokasi, titipan, liabilitas kontrak per sumber dana (pembeli vs bank) | event `payment.*` |
| Pembiayaan | `Financing` per Sale (satu aktif) | SLIK, SP3K, akad, tranche pencairan, retensi dengan syarat yang menunjuk **id tonggak** | event `kpr.*` |
| Serah terima & Purna jual | `Handover` per Sale (satu terbit) | checklist, BAST, garansi/klaim, masa pemeliharaan | event `handover.*` |
| Pembatalan | `Cancellation` per Sale | fase (pra-/pasca-PPJB/KPR ditolak), pihak lalai, hitungan, kewajiban refund + tenggat | event `cancellation.*` |
| Komisi & Mitra | `CommissionAccrual` (kunci: sale, penerima, pemicu) | akrual, persetujuan, pembayaran, **clawback** | event dari Sale |
| Buku Besar | `Journal` (immutable) | baris, sumber (kunci bisnis), pembalik | — |
| Pengadaan & AP | `PurchaseOrder`, `VendorBill` dengan `Vendor` master | GRN, matching, void | — |

### 3.5 Diagram ER IDEAL

```mermaid
erDiagram
  PROJECT ||--o{ PROJECT_PERMIT : "PBG, KRK, sertifikat induk, PSU, laporan keterbangunan"
  PROJECT ||--o{ UNIT : "project_id (hierarki dibaca, bukan disalin)"
  UNIT ||--o| LAND_TITLE : "sertifikat pecahan SHGB/SHM per kavling"
  UNIT ||--o| SALE : "unit.current_sale_id (satu-satunya penunjuk; unik aktif)"
  SALE }o--|| UNIT : "sale.unit_id"
  SALE ||--|{ SALE_PARTY : "pembeli, co-buyer"
  SALE_PARTY }o--|| CUSTOMER : "customer_id"
  CUSTOMER ||--o{ LEAD : "lead.customer_id (satu arah)"
  SALE ||--o{ LEGAL_MILESTONE : "SPR, PPJB, AKAD, AJB, BALIK_NAMA (unik per jenis)"
  SALE ||--|| RECEIVABLE : "satu per sale"
  RECEIVABLE ||--|{ INSTALLMENT : "termin; versi jadwal + adendum"
  RECEIPT ||--|{ ALLOCATION : "alokasi"
  ALLOCATION }o--|| INSTALLMENT : "installment_id"
  RECEIPT ||--o| RECEIPT_VOID : "pembatalan dengan jurnal balik"
  SALE ||--o| FINANCING : "unik aktif per sale"
  FINANCING ||--o{ DISBURSEMENT : "tranche; syarat = id LEGAL_MILESTONE/HANDOVER"
  SALE ||--o| HANDOVER : "unik terbit per sale"
  HANDOVER ||--o{ WARRANTY_CLAIM : "handover_id"
  SALE ||--o{ CANCELLATION : "maks satu terbuka"
  CANCELLATION ||--o| REFUND_OBLIGATION : "tenggat 30 hari, denda"
  SALE ||--o{ COMMISSION_ACCRUAL : "unik (sale, penerima, pemicu)"
  SALE ||--o| REVENUE_RECOGNITION : "akibat HANDOVER/AJB, dapat dibalik"
  JOURNAL }o--|| BUSINESS_SOURCE : "unik (source_type, source_id, kind)"
  JOURNAL ||--o| JOURNAL : "reversal_of"
  PORTAL_ACCOUNT }o--|| CUSTOMER : "org_id + customer_id"
  VENDOR ||--o{ VENDOR_BILL : "vendor_id"
  PURCHASE_ORDER ||--o{ GOODS_RECEIPT : "po_id"
  PURCHASE_ORDER ||--o{ VENDOR_BILL : "po_id (satu tulis)"
```

### 3.6 Mesin status IDEAL

**Unit.** Dimensi dipisah: ketersediaan, konstruksi, dan hak/sertifikat. Status ketersediaan adalah **proyeksi** dari Sale dan hanya diubah lewat event Sale dengan CAS pada `current_sale_id`.

```mermaid
stateDiagram-v2
  [*] --> available
  available --> held: sale.reserved (CAS current_sale_id null ke id)
  held --> available: sale.expired / sale.cancelled (CAS current_sale_id = id)
  held --> under_contract: sale.spr_signed
  under_contract --> available: sale.cancelled (CAS, sesudah refund diputuskan)
  under_contract --> transferred: sale.handed_over atau sale.ajb (sesuai kebijakan)
  transferred --> [*]
  available --> blocked: blokir manual (alasan)
  blocked --> available: buka blokir
```

**Sale dan legal.** Tonggak legal adalah **himpunan berurutan parsial**, bukan daftar linear, karena urutan KPR dan tunai berbeda. Setiap tonggak punya gerbang, dan pembatalan bergantung pada fase.

```mermaid
stateDiagram-v2
  [*] --> reserved: NUP/BF (TTL)
  reserved --> expired: TTL habis
  reserved --> cancelled_pre: batal (refund BF menurut kebijakan)
  reserved --> spr_signed: SPR + jadwal 22F
  spr_signed --> ppjb_signed: gerbang 22I proyek + 7 hari kerja + notaris
  spr_signed --> cancelled_pre: batal pra-PPJB (22H: lalai pelaku 100%, KPR ditolak potong 10%, lain potong 20%)
  ppjb_signed --> financed: KPR: SP3K lalu akad
  ppjb_signed --> paid_off: tunai: lunas
  financed --> paid_off: pencairan bank selesai
  ppjb_signed --> cancelled_post: batal pasca-PPJB (22L: lalai pelaku 100%; lalai pembeli potong 10% harga)
  financed --> cancelled_post: hanya dengan penyelesaian bank (pelunasan/roya)
  paid_off --> handed_over: BAST (konstruksi selesai, layak fungsi)
  handed_over --> ajb_signed: AJB PPAT (sertifikat pecahan siap)
  paid_off --> ajb_signed: AJB lebih dulu (pola KPR ready stock)
  ajb_signed --> title_transferred: balik nama
  title_transferred --> closed
  cancelled_pre --> [*]
  cancelled_post --> [*]
```

Aturan tambahan:
- Penarikan dana pra-PPJB maksimal 80% (22L(1)).
- Setelah `ajb_signed`, transisi ke `cancelled_*` **tidak ada**. Yang ada hanya proses "pembelian kembali" terpisah.

**AR.** Item tidak pernah dihapus atau ditimpa setelah ada pembayaran. Perubahan dilakukan lewat versi jadwal/adendum, dan status item `cancelled` bersifat **terminal**.

```mermaid
stateDiagram-v2
  [*] --> scheduled
  scheduled --> due: jatuh tempo
  due --> partially_paid: alokasi
  partially_paid --> paid: alokasi
  due --> paid: alokasi
  scheduled --> superseded: adendum (versi baru)
  due --> superseded: adendum (versi baru)
  scheduled --> cancelled: sale.cancelled
  due --> cancelled: sale.cancelled
  partially_paid --> cancelled: sale.cancelled (sisa ditutup, terbayar masuk hitungan refund)
  paid --> paid: tetap (masuk hitungan refund)
  cancelled --> [*]
  superseded --> [*]
```

**Serah terima.**

```mermaid
stateDiagram-v2
  [*] --> scheduled: Sale aktif + konstruksi selesai
  scheduled --> inspected: inspeksi bersama + daftar cacat
  inspected --> issued: BAST ditandatangani (kebijakan bayar lolos)
  issued --> voided: salah terbit, tanpa klaim terbuka; event membalik revrec/legal/unit
  issued --> warranty_active: masa pemeliharaan berjalan
  warranty_active --> warranty_closed: masa habis
  voided --> [*]
  warranty_closed --> [*]
```

### 3.7 Perbandingan ringkas aktual vs ideal (diagram status)

| Entitas | Aktual | Ideal |
|---|---|---|
| Unit | 6 status; 5+ penulis; 3 dimensi (komersial/bayar/konstruksi) bercampur; penunjuk deal ganda | 1 dimensi ketersediaan sebagai proyeksi Sale; konstruksi dan hak terpisah; 1 penunjuk `current_sale_id` dengan CAS |
| Deal/kontrak | 2 dokumen (deal + contract), 3 field status (`deals.status`, `deals.legal_stage`, `contracts.state`) + `contracts.legal_stage` "terakhir dicatat"; jalur legal lama dan baru hidup bersamaan | 1 agregat Sale; tonggak legal sebagai himpunan dengan gerbang; batal hanya dari status yang diizinkan |
| AR | status dihitung ulang dari angka (menimpa `cancelled`); 5 jalur replace | item terminal `cancelled/superseded`; adendum berversi; alokasi ke item batal ditolak |
| Serah terima | 3 konsep BAST; batal menebak status unit | 1 Handover per Sale; void memicu kompensasi lewat event |

---

## 4. Rekonstruksi gerbang prasyarat legal (4 tempat berbeda)

| Tonggak | `deals_router` lama | `contracts_engine.legal_gates` | `documents_router` (dokumen) | PP 12/2021 |
|---|---|---|---|---|
| PPJB | tanpa gerbang bermakna | DP terbayar | dokumen PPJB ditolak bila **progres unit** < 20% (`documents_router.py:88-91`) | 5 kepastian (tanah, hal diperjanjikan, PBG, PSU, keterbangunan 20% **kawasan**) + 7 hari kerja + notaris; dana ≤80% sebelum terpenuhi |
| AJB | **tanpa cek bayar**, hanya mencatat `outstanding_at_ajb` | KPR: PPJB + akad; tunai: lunas + BAST (`unit_handovers` dengan filter salah) | dokumen AJB ditolak bila **`revenue_recognitions`** tidak ada (`:92-97`) | akta PPAT; objek hak terdefinisi (sertifikat pecahan) |
| BAST | `/ar/{deal}/bast` tanpa gerbang | ada `unit_handovers` (filter `dibatalkan` tidak cocok) | — | waktu serah terima wajib diperjanjikan (22J f) |

Satu tonggak dengan empat definisi prasyarat berarti hasilnya bergantung pada menu yang dipakai. Inilah wujud relasional E-06 ("dua jalur legal").

---

## 5. Tabel cacat R2

Akar masalah merujuk ke putaran 1:
- AM-1: tanpa skema penyimpanan,
- AM-2: enum literal,
- AM-3: banyak penulis/jalur lama hidup,
- AM-4: keunikan di kode aplikasi,
- AM-7: registri manual,
- AM-9: satu wadah banyak makna.

Ditambah dua akar baru dari putaran ini:
- **AM-R1**: tidak ada akar agregat Sale, sehingga tiap penulis tidak memeriksa status induk,
- **AM-R2**: aturan regulasi tidak dimodelkan sebagai data (fase, pihak lalai, prasyarat proyek).

| ID | Sev. | Temuan | Bukti | Efek | Akar | Aturan ideal | Kaitan |
|---|---|---|---|---|---|---|---|
| R2-01 | **Kritis** | Pengakuan pendapatan ("BAST / Akui Pendapatan" di AR) **tanpa penjaga apa pun**. Tidak memeriksa status deal (batal), keberadaan `unit_handovers` terbit, pelunasan, maupun tahap legal. Efek sampingnya: deal → `completed`, unit → `sold` + `paid_off` (update by id tanpa org), liabilitas kontrak dinolkan. UI menampilkan tombol untuk AR `paid`, dan AR yang sudah lunas tetap `paid` setelah kontrak dibatalkan | `routers/ar_router.py:224-230`; `finance_engine.py:741-775`; `frontend/src/components/finance/ArDetailSheet.js:249`; `cancellation_engine.py:280-307` | Pendapatan diakui untuk penjualan yang batal; deal batal hidup lagi; unit yang sudah dijual ulang ditimpa `sold/paid_off`; pendapatan dapat mendahului serah terima fisik (tidak sesuai indikator PSAK 72) | AM-R1, AM-9 (3 konsep BAST) | Revrec hanya sebagai **akibat** event `handover.issued` (dan/atau `ajb`) untuk Sale aktif; satu tempat; dapat dibalik saat handover dibatalkan | E-08 |
| R2-02 | **Kritis** | `legal_advance` tidak memeriksa `contract.state` maupun `deal.status`. Kontrak `cancelled` atau `draft` dapat mencatat PPJB, akad, dan AJB. AJB menulis deal `completed`, unit `sold` + `sold_by_deal` (tanpa cek pemilik unit saat ini), kontrak `completed`, lalu meng-emit `deal.ajb`/`deal.sold`, sehingga lead menjadi `won` dan fee mitra `ajb_signed` tercipta | `contracts_engine.py:630-731` (khususnya `:710-722`); `routers/contracts_router.py:183-195` | Kontrak batal "dihidupkan"; unit milik pembeli baru dialihkan ke `sold_by_deal` pembeli lama; fee mitra untuk penjualan batal | AM-R1, AM-3 | Transisi legal hanya untuk Sale `active`; pembaruan unit dengan CAS `current_sale_id = sale` | E-06, E-09 |
| R2-03 | **Kritis** (dampak dugaan) | Pembatalan tidak mengenal KPR. `received` = `contract_liabilities.balance`, yang mencakup pencairan bank, dipotong persentase lalu "dikembalikan ke pembeli". Permohonan KPR tidak dibatalkan (`batal` tidak pernah ditulis), dan penahan hanya `legal.ajb`, sehingga sesudah akad atau pencairan pembatalan tetap jalan | `cancellation_engine.py:103-143,146-184,398-490`; `kpr_disburse.py:176-250`; `kpr_engine.py:107-245` | Uang bank dapat dihitung sebagai refund pembeli; utang KPR atas unit yang dilepas tetap tercatat aktif; retensi bank menggantung | AM-R1, AM-R2 | Liabilitas kontrak dipisah per sumber dana; pembatalan pasca-akad memerlukan langkah penyelesaian bank (pelunasan/roya) sebelum unit dilepas; `Financing` ikut `cancelled` | E-28 |
| R2-04 | Tinggi | Aturan pembatalan bawaan berbeda dari PP 12/2021: potongan **35%/50% dari uang diterima** (`settings_store.py:220-228`) berdasarkan progres fisik; refund **menunggu unit terjual ulang** (bawaan `True`); tidak ada dimensi pihak lalai, fase (pra/pasca-PPJB), maupun "KPR ditolak"; tidak ada tenggat 30 hari dan denda 1‰/hari | `cancellation_engine.py:86-143,493-530`; `settings_store.py:220-228` | Potensi tidak patuh (22H: potongan 20% dari pembayaran, KPR ditolak 10%, pelaku lalai 100%, 30 hari; 22L: maks 10% harga transaksi pasca-PPJB), sehingga risiko sengketa konsumen. **Perlu tinjauan hukum** | AM-R2 | `Cancellation` memiliki `phase`, `fault_party`, `kpr_rejected`; potongan dihitung dari aturan berversi; `RefundObligation.due_at = signed_at + 30 hari` dan denda dihitung | — |
| R2-05 | Tinggi | Tiga konsep BAST tidak sinkron, dan gerbang memakai yang salah. `legal_gates` mencari handover dengan `state ∉ {"dibatalkan"}`, padahal nilai nyata `issued/cancelled`, sehingga **handover batal tetap lolos**. Pencarian per `unit_id`, sehingga BAST pembeli lama terhitung. Tranche retensi KPR "serah_terima" membaca `legal.bast`. Dokumen AJB membaca `revenue_recognitions` | `contracts_engine.py:404-406,472-476,485-489`; `kpr_disburse.py:167-173`; `documents_router.py:92-97`; `handover_engine.py:383-418` | AJB tunai dan retensi bank dapat lolos tanpa serah terima sah; tiga tanggal "serah terima" berbeda per deal (dasar masa garansi kabur) | AM-9, AM-2 | Satu `Handover` per Sale; tonggak lain menunjuk `handover_id`; enum dari satu konstanta | E-08 |
| R2-06 | Tinggi | BAST dapat diterbitkan untuk unit **tanpa pembeli**: checklist "tidak ada deal/AR/dokumen" bernilai `MISSING` dan tidak menahan, sehingga unit `available → handed_over`. Pembatalan BAST menebak status unit (`sold` bila ada `deal_id`), sehingga unit `booked` menjadi `sold`. `deals.handover_id`, `legal.bast`, dan revrec tidak dibalik | `handover_engine.py:97-102,129-280,383-418` | Status unit fiktif; stok hilang dari daftar jual; garansi tanpa pemilik | AM-R1 | Gerbang wajib: Sale aktif + konstruksi selesai; void memulihkan status sebelumnya yang **tersimpan**, bukan ditebak | E-08, E-29 |
| R2-07 | Tinggi | Pembayaran ke AR batal diterima: `_allocate` tidak melewati item `cancelled`; `_recalc_invoice` menimpa status `cancelled` dan menulis `units.payment_status` lewat `inv.unit_id` tanpa syarat; `apply_receipt` tidak memeriksa status deal/kontrak dan menambah liabilitas kontrak | `finance_engine.py:423-478,489-499,513-600` | AR batal hidup lagi; status bayar unit yang **sudah dijual ulang** ditimpa data pembeli lama; liabilitas bertambah untuk kontrak mati | AM-R1, AM-2 | Alokasi ditolak untuk Sale non-aktif atau item terminal; status unit tidak ditulis dari AR (proyeksi) | E-18, E-19 |
| R2-08 | Tinggi | Penjaga *replace* jadwal AR tidak konsisten di 5 jalur. `POST /ar/{deal}/schedule` tanpa penjaga deal batal, tahap legal, maupun revrec. Replace menghapus `tax_records` deal | `routers/ar_router.py:164-180`; `finance_engine.py:319-430` (`:390`); `payment_scheme_engine.py:330-366` | Jadwal deal batal diterbitkan ulang (penagihan dan pengingat ke pembeli batal); jejak pajak hilang | AM-3 | Satu layanan `Receivable.reschedule` dengan aturan tunggal (setelah bayar/PPJB hanya lewat adendum berversi) | E-17, E-19 |
| R2-09 | Tinggi | Komisi `paid` dapat disetujui ulang (`paid → approved`), lalu `commission.approved` di-emit lagi dan jurnal akrual baru tercipta (idempotensi pada id event, bukan kunci bisnis). Tidak ada status `cancelled`/clawback, dan tidak ada handler `deal.cancelled`/`cancellation.approved` | `finance_commission.py:62-75`; `gl_engine.py:384-397`; `engine.py:474-557` | Akrual/pembayaran komisi ganda; komisi atas penjualan batal tetap terutang | AM-4, AM-R1 | `CommissionAccrual` unik `(sale, penerima, pemicu)`; transisi dijaga CAS; clawback saat Sale batal | E-34, E-12 |
| R2-10 | Tinggi | `force_delete` deal melepaskan unit (`available`, unset semua pengikat), `build_schedules`, dan lead **berdasarkan `unit_id`/`lead_id` saja**, tanpa cek bahwa unit masih terikat ke deal itu. `delete_receipt` menulis `units.payment_status` lewat `inv.unit_id` | `force_delete.py:105-118,167-179` | Menghapus deal batal yang lama membebaskan unit yang sedang dipegang deal **lain** yang hidup, sehingga unit dapat dijual dua kali | AM-R1 | Pelepasan unit hanya dengan CAS `current_sale_id == sale_id`; hapus keras dibatasi pada data tanpa jejak keuangan | E-16 |
| R2-11 | Tinggi | `master_delete` lead/unit menghapus **semua** deal batal/"lost" (`delete_many`) tanpa memeriksa kwitansi, jurnal, pembatalan, BF, atau utang refund, sehingga keuangan menjadi yatim. Penghalang hapus proyek tidak membaca `handed_over` | `master_delete.py:30-52,88-122,126-139` | Jejak audit uang yang sudah diterima atau dikembalikan kehilangan induk; laporan per pembeli/unit rusak | AM-7 | RESTRICT bila ada jejak keuangan; arsip (soft-delete) untuk deal batal | E-16, E-30 |
| R2-12 | Tinggi | Tidak ada penunjuk "deal saat ini" tunggal. Unit memegang `reserved_by_deal`, `booked_by_deal`, `sold_by_deal`, `deal_id` (+`contract_id`, `customer_id`, `lead_id`, `handover_id`). Urutan baca berbeda di tiap pembaca, dan pelepasan menghapus subset yang berbeda (purge hanya 4 field) | `routers/site_plan_router.py:69,312`; `handover_engine.py:98`; `build_engine.py:206`; `cancellation_engine.py:517-520`; `data_mgmt_purge.py:113-116` | Layar yang berbeda menunjuk pembeli yang berbeda untuk unit yang sama; sisa penunjuk setelah purge | AM-9, AM-3 | `unit.current_sale_id` tunggal + riwayat di Sale | E-29, E-08 |
| R2-13 | Tinggi | "Satu deal aktif per unit" tidak ditegakkan DB (`deals (org, unit_id)` tidak unik). `book_deal` tanpa CAS dan tanpa cek `reserved_by_deal == deal`; sweeper melepas unit tanpa syarat | `seed_indexes.py`; `deals_router.py:405-436`; `engine_sweepers.py:13-26` | Dua deal aktif atas satu unit (balapan sweeper vs booking, atau reserve ulang); dugaan, tergantung waktu | AM-4 | Field `active_unit_key` (isi `unit_id` hanya saat aktif) + indeks unik parsial `$type:"string"`; transisi CAS | E-10, E-17 |
| R2-14 | Tinggi | Keputusan pembatalan (`decide`) tidak menjalankan ulang penahan (AJB/BAST yang tercatat setelah permohonan tidak terlihat) dan tidak memakai CAS. Tidak ada kaskade ke `financing_apps`, komisi, fee mitra, `tax_records`, booking fee, ikatan konstruksi, atau portal. Lead diset `lost` walau punya deal aktif lain. Penahan membaca `unit_handovers.status`, padahal field-nya `state` | `cancellation_engine.py:146-184,398-490` | Pembatalan atas unit yang sudah AJB/BAST; sisa kewajiban pihak ketiga; lead aktif hilang dari pipeline | AM-R1 | Keputusan = transisi CAS + validasi ulang; kompensasi lewat event `sale.cancelled` dengan handler per konteks | E-09 |
| R2-15 | Tinggi | Empat definisi prasyarat legal (§4). Prasyarat PP 12/2021 Pasal 22I (sertifikat, PBG, PSU, keterbangunan 20% **kawasan** menurut laporan pengawas) tidak dimodelkan di proyek. Batas 80% dana sebelum syarat PPJB (22L(1)) tidak ada. Jalur AJB lama tanpa cek bayar | `deals_router.py:506-556`; `contracts_engine.py:425-432`; `documents_router.py:88-97` | PPJB/AJB dapat tercatat tanpa prasyarat hukum; hasil berbeda per menu | AM-3, AM-R2 | `ProjectPermit` + `ConstructionReport`; gerbang PPJB tunggal membaca keduanya; jalur lama ditutup | E-06 |
| R2-16 | Tinggi | Relasi pembeli portal ke deal diturunkan dari `customer.lead_id` (skalar lead **pertama**). Deal dari lead berikutnya (`lead_ids[]`) tidak terlihat, dan deal batal ikut tampil. Auto-provision akun portal mencari telepon/email **tanpa org** | `complaint_intake.py:25-31`; `customer_convert.py:268-297`; `routers/portal_router.py:48-70` | Pembeli dua unit hanya melihat sebagian tagihan/dokumennya; risiko akun terikat ke org yang salah (dugaan) | AM-9, AM-5 | Portal berangkat dari `SaleParty.customer_id` dalam org; filter status Sale | E-13 |
| R2-17 | Sedang | `contracts.legal_stage` = tahap **terakhir dicatat**, bukan tertinggi; `state: completed` ditulis saat AJB padahal labelnya "lunas + serah terima + AJB"; `customers.contract_legal_stage` skalar untuk N kontrak; `deals.legal_stage` adalah dimensi kedua | `contracts_engine.py:677,691-693,714-715` | Tahap mundur di daftar; "selesai" yang belum lunas/serah terima | AM-9 | Tahap diturunkan dari himpunan tonggak; status Sale tunggal | E-06 |
| R2-18 | Sedang | Makna `won` bertentangan (konversi vs AJB); `booking → lost` manual dengan deal aktif; typo `canceled` | `lead_lifecycle.py:57`; `customer_convert.py:323-330`; `settings_store.py:66` | Corong penjualan dan KPI menghitung beda | AM-2 | Stage lead diturunkan dari Sale (proyeksi) | E-11, A1 |
| R2-19 | Sedang | Jalan buntu pembatalan deal booked: BF otomatis dialokasikan (`ar.paid > 0`), sehingga `deal_cancel` menolak ("pakai pembatalan formal"), sementara pembatalan formal butuh kontrak yang belum ada (default kontrak lahir saat SPR). Jalan keluarnya hanya konversi manual atau hapus paksa | `deal_cancel.py:41-48`; `cancellation_engine.py:146-184`; `booking_fee.py`; `settings_store.py:66` | Operator terdorong memakai hapus paksa (R2-10) | AM-R1 | Pembatalan adalah transisi Sale di semua fase, dengan aturan per fase (22H) | E-09 |
| R2-20 | Sedang | Booking fee: unik hanya di kode; `pay` tanpa cek status deal; `cancel` menulis `cancelled` walau ada pembayaran sebagian; `block_booking_reason` menganggap `cancelled` aman | `booking_fee.py:24-55,102-180` | BF dibayar untuk deal batal tanpa jalur refund otomatis | AM-4 | BF sebagai bagian Sale (reservasi), dengan status `refund_due` | E-12 |
| R2-21 | Sedang | Pemetaan pemicu fee mitra tidak semantik: `deal.reserved → "spr_signed"`; `kpr.akad` hanya di-emit saat **pencairan pertama** di router lama, sedangkan akad lewat kontrak tidak meng-emit | `partner_engine.py:28-36`; `financing_router.py:141-184` | Fee "SPR" dibayar saat hold; fee "akad" tidak pernah atau terlambat muncul | AM-3 | Pemicu = event tonggak Sale yang bernama sama dengan tonggaknya | E-12 |
| R2-22 | Sedang | KPR: dua field status (`status`, `kpr_stage`); PUT lama bebas menulis status; SLIK lolos menjadi `approved`; `financing_apps (org, deal_id)` tidak unik; `kpr_advance` tanpa cek status kontrak | `financing_router.py:41-138`; `kpr_engine.py:107-245`; `seed_indexes.py:96` | Dua permohonan aktif; status "disetujui" sebelum SP3K | AM-3, AM-4 | `Financing` unik aktif per Sale; satu mesin status | E-28 |
| R2-23 | Sedang | Kwitansi tanpa field siklus hidup; dua jalur koreksi (void + jurnal balik vs hapus keras) | `bank_match.py:300-325`; `force_delete.py:167-179` | Saldo dan jurnal tidak cocok bila dihapus keras; pembaca mungkin tidak menyaring `void` (dugaan) | AM-3 | Kwitansi immutable; koreksi hanya void + jurnal balik | E-18 |
| R2-24 | Sedang | Jurnal tanpa status/pembalik generik; migrasi menulis ulang baris; hapus keras lewat `force_delete` | `gl_engine.py:113-185`; `cash_bank.py:85-103`; `force_delete.py:87` | Buku besar dapat berubah tanpa jejak pembalik | AM-1 | `Journal` immutable + `reversal_of`; migrasi lewat jurnal koreksi | A2 |
| R2-25 | Sedang | PO dapat dibatalkan walau ada GRN/bill; `closed` tak terjangkau; AP tanpa `rejected/void`; tautan PO-bill non-atomik; vendor teks | `procurement_router.py:79,199-209,361-373`; `finance_ap.py` | Komitmen dan utang tidak cocok dengan PO | AM-2, AM-9 | PO `closed` setelah matching; `cancel` hanya tanpa GRN/bill; vendor master | A2 |
| R2-26 | Sedang | Tidak ada indeks unik "satu handover terbit per unit/Sale" (cek-lalu-sisip) | `handover_engine.py:299-381`; `indexes.py` (hanya nomor) | Dua BAST terbit untuk satu unit (balapan; dugaan) | AM-4 | Indeks unik parsial `(org, sale_id)` untuk `state = issued` | — |
| R2-27 | Sedang | Nilai status di luar enum: `expired` (deal), `closed` (chip), `lost` (dibaca), `cancelled` (AR) | `engine_sweepers.py:13-26`; `deals_router.py:103-104`; `deal_cancel.py:78-88` | Hitungan layar dan filter melewatkan baris | AM-2 | Enum tunggal yang diverifikasi saat tulis | E-10, E-11 |
| R2-28 | Sedang | Konversi menggabungkan ke customer yang ditemukan lewat NIK/telepon dan menimpa identitas (`diri`) | `customer_convert.py:260-297` | Identitas pembeli lain dapat tertimpa (dugaan) | AM-4 | Merge eksplisit dengan konfirmasi, bukan saat konversi | E-13 |
| R2-29 | Rendah | Salinan hierarki/tipe di unit (`project_name`, `cluster_code`, `block`, `type`) tidak ada di DENORM_MAP | `masterplan.py`; `denorm.py:21-72` | Label basi setelah rename | AM-7 | Baca dari induk, atau masukkan ke registri sinkron | E-27 |
| R2-30 | Rendah | REF_MAP salah/kurang (`scheme_id`, `conversation_id`, `partner_id`, `ap_invoice_id`; relasi handover/financing/cancellation tidak ada) | `data_mgmt_full_schema.py:30-46` | Pemeriksa integritas dan alat hapus salah sasaran | AM-7 | Registri relasi dihasilkan dari skema model | E-35 |
| R2-31 | Rendah | Komplain manual: `unit_id` tidak divalidasi terhadap deal pembeli; lookup unit tanpa org | `routers/complaints_router.py:40-80` | Komplain menunjuk unit orang lain | AM-5 | Komplain menunjuk `sale_id`/`handover_id` milik pembeli | — |
| R2-32 | Rendah | Daftar koleksi `force_delete` berisi koleksi hantu dan melewatkan `warranty_claims`, `complaints`, `marketing_fees`, `pdc_instruments` | `force_delete.py:21-29` | Hapus paksa meninggalkan yatim | AM-7 | Satu registri relasi | E-16 |

Jumlah: **Kritis 3 · Tinggi 13 · Sedang 12 · Rendah 4 = 32**.

---

## 6. Invarian lintas-entitas

Kolom "Hari ini" menjelaskan di mana invarian itu (tidak) ditegakkan. Kolom "Seharusnya" memakai tiga lapisan:
- **DB**: indeks unik/parsial, validator skema `$jsonSchema`,
- **AGG**: layanan agregat dengan transisi CAS, satu-satunya penulis,
- **REK**: rekonsiliasi berkala yang melaporkan pelanggaran.

| ID | Invarian | Hari ini | Seharusnya | Cacat terkait |
|---|---|---|---|---|
| INV-01 | Paling banyak **satu Sale aktif per unit** | hanya CAS saat hold; booking/sweeper tanpa CAS; tidak ada indeks | DB: `active_unit_key` unik parsial. AGG: CAS `unit.current_sale_id`. REK: unit dengan >1 deal aktif | R2-10, R2-12, R2-13 |
| INV-02 | Status unit konsisten dengan Sale dan Handover (`handed_over` ⇒ ada handover terbit untuk Sale aktif unit itu; `available` ⇒ tidak ada Sale aktif) | tidak ada; 5+ penulis | AGG: unit sebagai proyeksi event Sale. REK: selisih status unit vs Sale/Handover | R2-06, R2-12 |
| INV-03 | **Sale batal ⇒** tidak ada langkah legal baru, tidak ada alokasi pembayaran, tidak ada revrec, item AR terbuka `cancelled`, tidak ada pengingat | tidak ada pemeriksaan di legal_advance, apply_receipt, recognize_revenue, ar schedule | AGG: semua perintah memeriksa `sale.state == active`. REK: aktivitas setelah `cancelled_at` | R2-01, R2-02, R2-07, R2-08 |
| INV-04 | **PPJB ⇒** prasyarat proyek 22I terpenuhi (sertifikat, PBG, PSU, keterbangunan 20% kawasan) + DP sesuai skema + jeda 7 hari kerja | DP saja (kontrak); progres unit 20% (dokumen); tidak ada (jalur lama) | AGG: gerbang tunggal membaca `ProjectPermit` + laporan pengawas. DB: tonggak unik per jenis | R2-15 |
| INV-05 | Dana yang ditarik sebelum syarat PPJB terpenuhi ≤ 80% harga (22L(1)) | tidak ada | AGG: validasi saat menerbitkan termin/menerima pembayaran. REK: Sale pra-PPJB dengan dana >80% | R2-15 |
| INV-06 | **AJB ⇒** PPJB ada ∧ (tunai: lunas; KPR: akad) ∧ sertifikat pecahan unit tersedia | kontrak: sebagian; jalur lama: tanpa cek bayar; sertifikat tidak dimodelkan | AGG + data `LandTitle` per unit | R2-02, R2-15 |
| INV-07 | **BAST ⇒** Sale aktif ∧ konstruksi selesai ∧ kebijakan pembayaran lolos; tepat satu BAST terbit per Sale | checklist tidak menahan untuk "tanpa deal"; tanpa indeks unik | DB: unik parsial `(org, sale_id)` `state = issued`. AGG: gerbang | R2-05, R2-06, R2-26 |
| INV-08 | **Revrec ⇔ tonggak pengalihan pengendalian** (BAST dan/atau AJB sesuai kebijakan); handover void ⇒ revrec dibalik | revrec berdiri sendiri, tanpa penjaga; tidak dibalik | AGG: revrec hanya sebagai handler event; pembalik otomatis. DB: unik `(org, sale_id)` aktif | R2-01, R2-05 |
| INV-09 | Jurnal terposting **immutable**; koreksi hanya lewat jurnal pembalik | migrasi menulis ulang; hapus keras | DB: validator menolak update baris (atau koleksi append-only). AGG: `reverse(journal)` | R2-24 |
| INV-10 | Idempotensi jurnal per **kunci bisnis** (`source_type`, `source_id`, `kind`) | per id event | DB: indeks unik kunci bisnis | R2-09 |
| INV-11 | Komisi/fee unik per `(sale, penerima, pemicu)`; status hanya maju; Sale batal ⇒ clawback | dedup `find_one`; `paid → approved` mungkin; tanpa clawback | DB: indeks unik. AGG: CAS status. Handler `sale.cancelled` | R2-09, R2-21 |
| INV-12 | Jadwal AR immutable setelah pembayaran nyata atau PPJB, kecuali lewat adendum berversi | 5 jalur, penjaga berbeda | AGG: satu `Receivable.reschedule` | R2-08 |
| INV-13 | Satu `Financing` aktif per Sale; Sale batal ⇒ Financing ditutup dengan penyelesaian bank | tidak unik; tidak disentuh pembatalan | DB: unik parsial. AGG: pembatalan pasca-akad memerlukan langkah bank | R2-03, R2-22 |
| INV-14 | Liabilitas kontrak = uang **pembeli** yang diterima − yang dialokasikan ke pendapatan; uang bank dicatat terpisah | satu saldo campuran | AGG: ledger per sumber dana. REK: saldo vs Σ kwitansi per sumber | R2-03 |
| INV-15 | Pembatalan: potongan dan tenggat mengikuti fase dan pihak lalai (22H/22L); refund ≤ 30 hari sejak surat pembatalan, lalu denda 1‰/hari | potongan bawaan 35/50% dari diterima; menunggu jual ulang | AGG: kebijakan berversi + `RefundObligation.due_at`. REK: refund lewat tenggat | R2-04 |
| INV-16 | Setelah AJB, Sale tidak dapat "dibatalkan" (hanya proses pembelian kembali terpisah) | penahan `legal.ajb` hanya diperiksa saat pengajuan; jalur lama AJB tidak terbaca | AGG: transisi tidak ada setelah `ajb_signed`; validasi ulang saat keputusan | R2-14 |
| INV-17 | Kwitansi immutable; koreksi = void + jurnal balik | hapus keras masih ada | AGG + hilangkan hapus keras untuk data keuangan | R2-23 |
| INV-18 | Hapus master/paksa tidak boleh melepas pengikatan milik entitas lain dan tidak boleh menghapus induk yang punya jejak keuangan | tidak diperiksa | AGG: RESTRICT bila ada jejak; pelepasan dengan CAS | R2-10, R2-11, R2-32 |
| INV-19 | Pembeli portal melihat semua dan hanya Sale miliknya (dalam org) | lewat `customer.lead_id` pertama; tanpa org saat provisioning | AGG: `SaleParty` + org; REK: akun portal dengan org berbeda dari customer | R2-16 |
| INV-20 | Lead tidak `lost` selama punya Sale aktif; `won` hanya pada satu definisi | tidak dijaga | AGG: stage lead sebagai proyeksi | R2-18 |
| INV-21 | Status hanya bernilai dari enum terdaftar | tidak divalidasi saat tulis | DB: `$jsonSchema` enum pada field status. REK: nilai liar | R2-27 |

---

## 7. Urutan perbaikan yang disarankan (relasi dan siklus hidup)

1. **Tambal penjaga status induk:**
   - `recognize_revenue` dan `/ar/{deal}/bast`: tolak bila deal bukan aktif atau tidak ada handover terbit untuk deal itu.
   - `legal_advance`: tolak bila `contract.state ∉ {draft, active}` atau deal batal.
   - `apply_receipt`/`_allocate`: tolak alokasi ke item `cancelled` atau deal batal.
   - `/ar/{deal}/schedule`: samakan dengan penjaga `payment_scheme_engine`.
   - `approve_commission`: hanya dari `pending`.

   Ini perubahan kecil yang menutup R2-01, R2-02, R2-07, R2-08, dan R2-09.
2. **Perbaiki filter gerbang BAST**: `state == "issued"` dan cocokkan dengan deal. Tutup jalur lama `sign_ppjb/sign_ajb` dan `/ar/{deal}/bast` sebagai pintu BAST (R2-05, R2-15).
3. **Satukan pelepasan unit**: satu fungsi `release_unit(sale_id)` dengan CAS kepemilikan dipakai oleh deal_cancel, sweeper, cancellation, force_delete, dan purge. Tambah `active_unit_key` unik parsial (R2-10, R2-12, R2-13).
4. **Pembatalan**:
   - validasi ulang saat `decide` dengan CAS,
   - handler `cancellation.approved` untuk KPR, komisi, fee, BF, dan pajak,
   - pisahkan dana bank,
   - minta tinjauan hukum atas aturan potongan, tenggat, dan "menunggu jual ulang" (R2-03, R2-04, R2-14).
5. **Jangka menengah**: agregat `Sale` sebagai satu-satunya penulis status penjualan (deal + kontrak). Unit, lead, dan portal menjadi proyeksi. Rekonsiliasi INV-01..INV-21 sebagai laporan harian.

---

## 8. Sumber

Regulasi dan standar (teks primer bila tersedia):
- PP Nomor 12 Tahun 2021 tentang Perubahan atas PP 14/2016 (teks lengkap, PDF JDIH Kemenkeu; Pasal 22, 22A–22M diekstrak untuk laporan ini): https://jdih.kemenkeu.go.id/download/14219899-21e9-4129-a1af-7bfe330e14e6/12TAHUN2021PP.pdf
- Halaman BPK PP 12/2021 (status berlaku, ringkasan perubahan): https://peraturan.bpk.go.id/Details/161842/pp-no-12-tahun-2021
- Permen PUPR 11/PRT/M/2019 (Berita Negara 777/2019; tidak berhasil diunduh saat audit, status keberlakuan perlu verifikasi): https://peraturan.go.id/files/bn777-2019.pdf
- Hukumonline, klinik pembatalan PPJB dan pengembalian DP (sekunder; Pasal 22L PP 12/2021): https://www.hukumonline.com/klinik/a/batalkan-ppjb--bolehkah-pembeli-minta-developer-kembalikan-dp-rumah-cl1456/
- Hukumonline, jual beli tanah tanpa akta PPAT (sekunder; PP 24/1997 Pasal 37): https://www.hukumonline.com/klinik/a/jual-beli-tanah-tanpa-akta-ppat--apakah-sah-lt4bfe0ba363955/
- UU 2/2017 Jasa Konstruksi (naskah resmi): https://peraturan.go.id/files/LN11-2017%286018%29uu2-2017.pdf
- UU 2/2017 Pasal 65 (tampilan per pasal): https://api-law.crpg.info/peraturan/uu/2/2017/pasal/65
- DSAK IAI, materi ED PSAK 72 Pendapatan dari Kontrak dengan Pelanggan (indikator pengalihan pengendalian; liabilitas kontrak): https://web.iaiglobal.or.id/assets/files/file_berita/ED%20PSAK%2072_Pendapatan%20dari%20Kontrak%20dengan%20Pelanggan.pdf

Desain data:
- Martin Fowler, *DDD_Aggregate*: https://martinfowler.com/bliki/DDD_Aggregate.html
- PostgreSQL Documentation, Constraints (aksi referensial ON DELETE): https://www.postgresql.org/docs/current/ddl-constraints.html
- MongoDB Manual, Partial Indexes (unik parsial, ekspresi filter): https://www.mongodb.com/docs/manual/core/index-partial/
- MongoDB Manual, Transactions (atomisitas satu dokumen; transaksi bukan pengganti desain skema): https://www.mongodb.com/docs/manual/core/transactions/

Dokumen internal yang dirujuk: `docs/audit/2026-12-12-audit-skema-data.md`, `docs/audit/skema-2026-12/A1-sales-crm.md`, `docs/audit/skema-2026-12/A2-keuangan-konstruksi.md`.
