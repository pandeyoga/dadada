# Audit Skema Data: Sales, CRM, Customer (A1)

Lingkup: leads, deals, customers, units/unit_types, projects/cluster/blok, masterplan & site plan, pricing & skema bayar, quotation, booking fee, kontrak & legal, KPR/financing, pembatalan, mitra/agen, marketing fee, target, appointment/survei, komplain, serah terima (BAST) & garansi, portal pembeli, WhatsApp/inbox, notifikasi, koleksi AI (`backend/ai/*`).

Repo diperiksa read-only (`/home/user/dadada`, cabang aktif). Tidak ada berkas repo yang diubah, tidak ada perintah git yang mengubah state, dan test suite aplikasi tidak dijalankan. Nilai rahasia (kunci API, OTP/password bawaan) sengaja tidak dikutip.

---

## Ringkasan

| Tingkat | Jumlah | ID |
|---|---|---|
| Kritis | 2 | A1-01, A1-02 |
| Tinggi | 8 | A1-03 s/d A1-10 |
| Sedang | 8 | A1-11 s/d A1-18 |
| Rendah | 6 | A1-19 s/d A1-24 |
| **Total** | **24** | |

Lima temuan teratas:

1. **A1-01 (Kritis).** Ada dua jalur legal yang hidup berdampingan: PPJB/AJB lewat `deals` dan lewat `contracts`. AJB yang dicatat lewat jalur lama tidak tercatat di kontrak, sehingga pengecekan pembatalan lolos dan rumah yang sudah di-AJB bisa dibatalkan lalu kembali menjadi stok.
2. **A1-02 (Kritis).** `docgen` membaca `land_area`/`building_area`, padahal unit menyimpan `luas_tanah`/`luas_bangunan`. Akibatnya setiap SPR/SPKT mencetak luas tanah dan bangunan "belum ditetapkan".
3. **A1-05 (Tinggi).** `units.status` dan `deals.status` ditulis oleh 4 sampai 5 jalur dengan aturan "penulis terakhir menang". Ada tiga konsep BAST yang tidak saling terhubung. AJB menimpa `handed_over`, dan endpoint BAST finance menandai unit `paid_off` tanpa memeriksa pembayaran.
4. **A1-03 (Tinggi).** Sweeper kedaluwarsa reservasi menulis status `expired` yang tidak ada di enum dan hanya melepas unit sebagian (pengikat pembeli tertinggal). Stage lead tidak dikembalikan, dan SLA deal itu tercatat overdue selamanya.
5. **A1-07 + A1-08 (Tinggi).** Lead TikTok tersimpan dengan `source: "whatsapp"`. Lead iklan/web dari nomor yang sudah ada gagal di indeks unik, diklasifikasikan "transient", lalu dicoba ulang terus, dan atribusinya hilang.

---

## Metode (5 pendekatan) dan temuan per pendekatan

| # | Pendekatan | Cara | Temuan utama |
|---|---|---|---|
| 1 | Model vs jalur tulis | Ekstraktor AST (skrip scratchpad `extract.py`) memetakan 3.598 operasi `db.<koleksi>` di 192 koleksi. Kunci yang ditulis dibandingkan dengan `models*.py` dan registri enum `reference*.py`. | A1-03, A1-07, A1-10, A1-11, A1-18, A1-20 |
| 2 | Jalur baca vs jalur tulis | Nama field/nilai yang dibaca (filter, render dokumen, gate) dicocokkan dengan yang benar-benar ditulis. | A1-02, A1-04, A1-06, A1-19, A1-24 |
| 3 | Integritas referensial & denormalisasi | Membaca `denorm.py`, `force_delete.py`, `master_delete.py`, `data_mgmt_purge.py`, `data_mgmt_full_schema.py`, dan semua penulis status bersama. | A1-01, A1-05, A1-09, A1-12, A1-13, A1-16, A1-21 |
| 4 | Multi-tenancy & identitas | Menghitung filter tanpa `org_id`, memeriksa indeks unik di `indexes.py`/`seed_indexes.py`/`ai/indexes.py`, serta kunci identitas (id/email/phone). | A1-08, A1-09, A1-14, A1-17, A1-18, A1-23 |
| 5 | Kontrak frontend (spot-check) | `grep frontend/src` untuk endpoint, nilai status, dan field yang dirender. | Mengonfirmasi A1-01 (DealLegalDialog masih aktif), A1-02 (tab LT/LB kosong), A1-11 (label KYC), A1-15 (`unpaid`), A1-18 (booking fee dikembalikan tampil "Belum dibayar") |

Catatan metode: ekstraktor statis tidak menangkap dokumen yang dibangun sebagai dict lalu di-`insert_one(doc)` (misalnya deal di `sales_reserve.py` dan kontrak di `ensure_contract`). Bagian itu dibaca manual. Field berlabel "dibaca tetapi tidak pernah ditulis" dari skrip hanya dipakai bila sudah dikonfirmasi dengan membaca kode langsung. Temuan yang belum terbukti penuh diberi label **dugaan**.

---

## Temuan

### A1-01: Dua jalur legal (deals vs contracts) tidak sinkron; rumah yang sudah AJB bisa dibatalkan dan kembali jadi stok
- **Tingkat:** Kritis
- **Koleksi/field:** `deals.legal_stage|ppjb|ajb|status`, `contracts.legal.*|legal_stage|state`, `customers.contract_legal_stage`, `units.status|sold_by_deal`
- **Bukti tulis (jalur lama):** `routers/deals_router.py:506-530` (`sign_ppjb`) dan `:537-556` (`sign_ajb`). Keduanya menulis `deals.legal_stage="ajb"`, `deals.status="completed"`, `units.status="sold"` (`:552-555`), tetapi **tidak** menulis `contracts.legal`, `contracts.legal_stage`, maupun `customers.contract_legal_stage`.
- **Bukti tulis (jalur baru):** `contracts_engine.py:630` (`legal_advance`) menulis `contracts.legal.{stage}`, `legal_stage`, `customers.contract_legal_stage`, lalu mencerminkannya ke deal dan unit (`:716`).
- **Bukti baca:** `cancellation_engine.py:146-168` (`blocks`) hanya memeriksa `contract.legal.ajb` (`:163-164`). Status deal, `deals.legal_stage`, dan `units.status=sold` tidak diperiksa. Setelah disetujui, `_release_unit` mengembalikan unit menjadi `available`.
- **Frontend:** kedua jalur sama-sama hidup. `DealsListTab.js:178-183` menampilkan tombol "Legal" yang membuka `DealLegalDialog.js:54,57` (`POST /deals/{id}/ppjb|ajb`), sedangkan `contracts/LegalTimeline.js:54` memakai `/contracts/{id}/legal/{stage}`.
- **Akibat:** AJB yang dicatat dari daftar deal tidak terlihat oleh kontrak. Kontrak tetap `legal_stage="belum"`, gate legal kontrak (urutan PPJB → akad → pelunasan → BAST → AJB) dilewati, dan pengajuan pembatalan tidak terblokir. Unit yang secara hukum sudah berpindah tangan bisa dilepas ke stok dan dijual lagi (risiko jual ganda). Laporan legal per customer juga salah.
- **Penyebab:** jalur legal lama tidak dimatikan ketika `contracts_engine` menjadi SSOT. Tidak ada satu pemilik untuk state legal, dan guard pembatalan hanya membaca satu dari dua sumber.
- **Perbaikan:** (1) Arahkan `sign_ppjb`/`sign_ajb` ke `contracts_engine.legal_advance` (atau kembalikan 410 dan hapus `DealLegalDialog`). (2) Di `blocks()`, blokir juga bila `deal.legal_stage in (ppjb, ajb)`, `deal.status=="completed"`, atau `unit.status in (sold, handed_over)`. (3) Buat migrasi sekali jalan yang menyalin `deals.ppjb/ajb` ke `contracts.legal` bagi deal yang sudah terlanjur.

### A1-02: Dokumen legal (SPR/SPKT) membaca nama field luas yang salah, sehingga selalu tercetak "belum ditetapkan"
- **Tingkat:** Kritis. Kesalahannya terlihat di setiap dokumen, tetapi dokumen ini ditandatangani pembeli.
- **Koleksi/field:** `units.luas_tanah`, `units.luas_bangunan` (yang disimpan) vs `land_area`, `building_area` (yang dibaca)
- **Bukti tulis:** `masterplan.py:189-220` (`_new_unit_doc`, `:208-209`) menyimpan `luas_tanah`/`luas_bangunan`. Docstring `masterplan.py:11` menyatakan nama penyimpanan yang benar. Payload API memakai `land_area` (`masterplan.py:234`) lalu dipetakan ke `luas_*`.
- **Bukti baca salah:** `docgen.py:476-478` (`unit.get('building_area')`, `unit.get('land_area')`) dan `:531` (`standard_land_area`). Nilai fallback-nya `BELUM` ("belum ditetapkan"). Selain itu `routers/customer_hub_router.py:182` memproyeksikan `land_area`/`building_area`, sehingga LT/LB di `CustomerRelatedTabs.js:88` selalu kosong.
- **Bukti baca benar (pembanding):** `portal_router.py:385`, `public_router.py:70`, `site_plan_router.py:120`, `p28_utils.py:163`.
- **Akibat:** Semua SPR/SPKT yang dihasilkan menyebut luas tanah/bangunan "belum ditetapkan". Hub customer tidak menampilkan LT/LB.
- **Penyebab:** tidak ada model penyimpanan unit. Nama field API (`land_area`) dan nama penyimpanan (`luas_tanah`) berbeda dan hanya dijembatani di satu tempat.
- **Perbaikan:** baca `luas_tanah`/`luas_bangunan` di `docgen.py` dan `customer_hub_router.py`, sebaiknya melalui satu helper `unit_areas(unit)` yang juga dipakai portal/site plan. Tambahkan test snapshot dokumen yang memastikan teks "belum ditetapkan" tidak muncul untuk unit yang luasnya terisi.

### A1-03: Sweeper kedaluwarsa reservasi menulis status di luar enum dan hanya melepas unit sebagian
- **Tingkat:** Tinggi
- **Koleksi/field:** `deals.status="expired"`, `units.status|reserved_by_deal|deal_id|lead_id|lead_name|customer_id|payment_status`, `leads.stage`
- **Bukti tulis:** `engine_sweepers.py:13-26` dijadwalkan setiap 300 detik (`engine.py:671`). Query `{"status": {"$in": ["draft","reserved"]}}` tanpa `org_id` (`:16`). Sweeper menulis `deals.status="expired"` (`:20`, nilai yang tidak ada di enum strict `deal_status` = reserved/booked/completed/cancelled), dan untuk unit **hanya** `{"status": "available"}` (`:22`) tanpa filter kepemilikan.
- **Pembanding (rilis yang benar):** `deal_cancel.py:62-72` membersihkan pengikat unit dan mengembalikan stage lead booking → nurturing. `cancellation_engine._release_unit` juga memakai filter kepemilikan `$or` booked/reserved/sold_by_deal.
- **Bukti baca:** `settings_store.py:80-95` (`deal.sla_hours` tidak punya kunci `expired`, sehingga jatuh ke `default` 168 jam) dan `stage_clock`. Deal expired akan selamanya dihitung overdue. `portal_scope.py:38-40` (`active_deals`) hanya mengecualikan `cancelled`, jadi deal expired masih tampil sebagai "rumah saya" (fallback lewat `unit_id`). Pembaca lain menebak sendiri: `rab_engine.py:22`, `customer_convert.py:111`, `booking_fee.py:92`, `complaints_router.py:60`, `LeadUnitsTab.js:149`.
- **Akibat:** Unit kembali `available` tetapi masih membawa `reserved_by_deal`, `deal_id`, `lead_name`, `customer_id`, dan `payment_status="booking_fee"` dari pembeli lama. Daftar unit/site plan bisa menampilkan nama pembeli yang sudah gugur. Lead tetap di stage booking. Deal expired muncul di portal dan di antrean SLA overdue. Laporan per status tidak mengenal `expired`.
- **Penyebab:** status ditulis sebagai string literal di luar registri enum. Logika rilis unit diduplikasi di tiga tempat dengan kelengkapan berbeda, dan tidak ada satu fungsi transisi deal.
- **Perbaikan:** masukkan `expired` ke enum `deal_status` (dengan label dan SLA 0), atau pakai `cancelled` + `cancel_reason="expired"`. Panggil satu fungsi `release_unit(org, unit_id, deal_id)` (dengan cek kepemilikan dan pembersihan pengikat lengkap) dan rollback stage lead yang sama dengan `deal_cancel`. Tambahkan filter `org_id` per org.

### A1-04: Gate lifecycle lead menganggap deal yang sudah dibatalkan masih "hidup" karena salah ketik
- **Tingkat:** Tinggi
- **Koleksi/field:** `deals.status` (nilai `cancelled`)
- **Bukti baca:** `lead_lifecycle.py:57`: `live = [d for d in deals if d.get("status") not in ("canceled", "expired", "failed")]`. Ejaan `canceled` (satu L) tidak pernah ditulis, sedangkan enum memakai `cancelled`. `live` dipakai di `:77` (SLIK per deal) dan `:101` (gate "Ada SPR/reservasi unit (deal aktif)"). Baris `:58-59` memeriksa `"sold"` (status unit, bukan status deal) dan `legal_stage == "bast"` (tidak pernah ditulis ke deal).
- **Bukti tulis:** `deal_cancel.py` dan `cancellation_engine` menulis `status: "cancelled"`.
- **Akibat:** Lead yang reservasinya dibatalkan tetap lolos gate "deal aktif", sehingga checklist lifecycle hijau palsu dan lead bisa maju stage tanpa deal hidup.
- **Penyebab:** literal status disalin tangan, bukan memakai konstanta dari `reference.py`.
- **Perbaikan:** ganti dengan `ref.DEAL_STATUS_DEAD` (konstanta bersama berisi `cancelled` dan `expired`). Ganti `"sold"` menjadi `completed`, dan baca `bast` dari kontrak/handover.

### A1-05: `units.status` dan `deals.status` dimuati beberapa makna dengan banyak penulis ("terakhir menang"); tiga konsep BAST tidak terhubung
- **Tingkat:** Tinggi
- **Koleksi/field:** `units.status|payment_status`, `deals.status|bast_at`, `unit_handovers.state`, `contracts.legal.bast`
- **Bukti tulis:**
  - `handover_engine.py:356` → `units.status="handed_over"`.
  - `contracts_engine.py:716` (AJB) dan `routers/deals_router.py:555` → `units.status="sold"` tanpa syarat, sehingga menimpa `handed_over` bila AJB terjadi sesudah BAST.
  - `handover_engine.py:406` (cancel BAST) → `prev = "sold" if doc.get("deal_id") else "available"`. Status sebelumnya hanya ditebak karena tidak pernah disimpan.
  - `finance_engine.py:741-775` (`recognize_revenue`, dipanggil dari `routers/ar_router.py:224-230` `POST /ar/{deal_id}/bast`, dipakai `ArDetailSheet.js:101`) → `units.status="sold"`, `payment_status="paid_off"` (`:771`) tanpa memeriksa pelunasan, dan `deals.status="completed"`, `bast_at` (`:773`).
- **Bukti baca:** `deals.status="completed"` berarti "AJB" bagi `deals_router`/`contracts_engine`, tetapi "BAST revenue" bagi `finance_engine`. `routers/deals_router.py:70` (`list_units`) hanya menghitung available/reserved/booked/sold, sehingga unit `handed_over`/`blocked` hilang dari chip hitungan.
- **Akibat:** Unit yang sudah diserahterimakan bisa kembali tampil "sold" (garansi dan portal yang memakai `handed_over` jadi salah). Unit bisa tertandai lunas (`paid_off`) padahal piutang masih ada. Arti "deal completed" bergantung pada endpoint mana yang lebih dulu dipanggil. BAST finance tidak membuat dokumen `unit_handovers` dan tidak mengisi `contracts.legal.bast`.
- **Penyebab:** satu field status menampung tiga dimensi (penjualan, legal, fisik) tanpa mesin transisi. Setiap modul menulis langsung.
- **Perbaikan:** pisahkan dimensi menjadi `units.sale_status` (available/reserved/booked/sold), `units.handover_status`, dan `units.payment_status` yang dihitung dari AR, bukan di-set manual. Buat `unit_transition(unit, to, expected_from)` dengan guard `expected_from`, simpan `prev_status` saat BAST, dan satukan BAST finance agar memanggil `handover_engine.issue`.

### A1-06: Guard pembatalan membaca `unit_handovers.status`, padahal field-nya `state`; BAST yang sudah dibatalkan tetap memblokir
- **Tingkat:** Tinggi
- **Koleksi/field:** `unit_handovers.state` (ditulis) vs `status` (dibaca)
- **Bukti tulis:** `handover_engine.py:341` (`"state": ISSUED`), cancel di `:383-410` menulis `state=cancelled`. Enum-nya `handover_state` [issued, cancelled].
- **Bukti baca:** `cancellation_engine.py:169-171`: `find_one({..., "status": {"$ne": "cancelled"}})`. Field `status` tidak pernah ada, sehingga kondisi selalu benar.
- **Akibat:** Setelah BAST yang salah terbit dibatalkan (sesuai pesan aplikasi "Batalkan BAST lebih dahulu"), pembatalan kontrak tetap ditolak dengan alasan "sudah BAST". Pengguna mengikuti instruksi aplikasi tetapi menemui jalan buntu.
- **Penyebab:** nama field lifecycle tidak seragam antar-koleksi (`status`/`state`/`stage`) dan tidak ada konstanta field.
- **Perbaikan:** ubah filter menjadi `"state": {"$ne": "cancelled"}` (lebih baik `"state": ISSUED` dari `handover_engine`). Tambahkan test regresi "cancel BAST → cancel kontrak".

### A1-07: Sumber lead dari webhook salah dan tidak dikanonikalisasi (lead TikTok tercatat "whatsapp")
- **Tingkat:** Tinggi (atribusi marketing dan skor lead)
- **Koleksi/field:** `leads.source`, `leads.first_touch.source`
- **Bukti tulis:** `routers/webhooks_router.py:61` (`WebhookLead(**raw).model_dump()` selalu menghasilkan kunci `source`, berisi `None` bila tidak dikirim). Karena itu `:68` `data.setdefault("source", provider)` tidak berpengaruh. Lalu `engine.py:157-158`: `src = payload.get("source") or (provider if provider in SCORE_SOURCE else ("meta_ads" if "meta" in provider else "whatsapp"))`. Provider `tiktok_lead` (`webhooks_router.py:169`) tidak ada di `SOURCE_SCORE`, sehingga hasilnya `"whatsapp"` (dikonfirmasi dengan simulasi Python; meta_ads/google_lead/website/partner benar).
- **Bukti model/enum:** `models.py:158` `source: Optional[str]` tanpa validasi. `reference.py:68-69` punya SYNONYMS `tiktok_lead→tiktok_ads`, tetapi `canonicalize` tidak dipanggil di jalur webhook. Nilai `source` mentah dari payload (mis. `"fb"`, `"ig"`) masuk apa adanya.
- **Akibat:** Lead TikTok dihitung sebagai WhatsApp organik di laporan sumber/CPL. Skor sumber salah. Nilai sumber liar dari payload membuat grup laporan pecah.
- **Penyebab:** default ditangani dengan `setdefault` setelah Pydantic menormalkan kunci menjadi `None`. Enum non-strict tidak ditegakkan di jalur tulis.
- **Perbaikan:** `data["source"] = ref.canonicalize("lead_source", data.get("source") or provider)` sebelum `process_lead_capture`. Petakan provider ke sumber secara eksplisit (`tiktok_lead→tiktok_ads`). Jadikan `WebhookLead.source: ref.LeadSource`. Buat migrasi untuk lead lama yang `created_by="webhook"` dengan `first_touch.provider="tiktok_lead"`.

### A1-08: Lead iklan/web dari nomor yang sudah ada gagal karena indeks unik, dianggap "transient" dan dicoba ulang; atribusi hilang
- **Tingkat:** Tinggi
- **Koleksi/field:** `leads (org_id, phone)` unik (`indexes.py:37` `uq_leads_phone`), `lead_capture_events.dedup_key`, `lead_capture_failures`
- **Bukti tulis:** `engine.py:145-178`. Dedup hanya memakai `dedup_key = f"{provider}:{phone}"` di `lead_capture_events`, lalu langsung `db.leads.insert_one(lead)` (`:178`). Bila nomor sudah ada dari sumber lain (WA, showroom, provider berbeda), terjadi `DuplicateKeyError`. Error itu tertangkap di `routers/webhooks_router.py:85-88` sebagai `KIND_TRANSIENT` (`capture_failures.py:27`, `:186`, `:223`), yang lalu dicoba ulang otomatis sampai batas percobaan.
- **Pembanding:** jalur showroom (`public_router.py` ~126) dan mitra (`webhooks_router.py:196-212`) memeriksa lead yang ada lebih dulu dan menambahkan `last_touch`. Jalur meta/google/tiktok/web tidak melakukannya.
- **Akibat:** Prospek lama yang mengisi form iklan baru tidak tercatat sama sekali: tidak ada `last_touch` dan kampanye tidak mendapat kredit. Antrean kegagalan terisi kasus yang tidak akan pernah berhasil dan tidak ditandai butuh koreksi manusia. Sales tidak diberi tahu bahwa prospek lamanya kembali aktif.
- **Penyebab:** kunci dedup aplikasi (provider+phone) berbeda dengan kunci unik di DB (org+phone). Kegagalan klasifikasi memakai `except Exception` yang generik.
- **Perbaikan:** di `process_lead_capture`, cari `leads` berdasarkan (org, phone ternormalisasi) lebih dulu. Bila ada, update `last_touch`/`attribution`, buat `lead_capture_events`, emit `lead.recaptured`, dan kembalikan `duplicate=True`. Klasifikasikan `DuplicateKeyError` sebagai `KIND_DATA`.

### A1-09: Identitas portal pembeli berupa snapshot yang tidak pernah disinkronkan; pembeli ulang hanya melihat pembelian pertama; lookup tanpa org
- **Tingkat:** Tinggi
- **Koleksi/field:** `portal_users.customer_id|lead_id|phone|email|name`, `customers.lead_id|lead_ids`
- **Bukti tulis:** `routers/portal_router.py:50-69` (`_find_portal_user`) membuat snapshot `customer_id` **atau** `lead_id`, beserta phone/email/nama. Satu-satunya update lain adalah `last_login_at` (`:138`). `customer_convert.py:268-297` menulis `customers.lead_ids` (`$addToSet`) untuk pembeli ulang.
- **Bukti baca:** `complaint_intake.py:20-30` (`buyer_deals`) memakai `customer.get("lead_id") or pu.get("lead_id")` (satu lead saja). `lead_ids` hanya dibaca di `wa_inbound.py:173`. Lookup di `portal_router.py:53-61` (`portal_users`/`customers`/`leads`/`deals`) tidak memfilter `org_id`, padahal indeksnya `uq_portal_phone (org_id, phone)` (`indexes.py:60`).
- **Akibat:** (1) Akun portal yang dibuat saat masih lead (booking fee) tetap `customer_id=None` setelah konversi, sehingga data customer/kontrak tidak tampil (dugaan pada sebagian layar yang bergantung pada `customer_id`). (2) Setelah nomor HP customer diganti, login dengan nomor lama tetap berlaku, dan login dengan nomor baru membuat akun portal kedua. (3) Pembeli unit kedua tidak melihat rumah keduanya di portal maupun di intake komplain. (4) Untuk multi-org: nomor yang sama di dua org akan saling tertukar.
- **Penyebab:** identitas pembeli disalin sebagai snapshot tanpa pemilik sinkronisasi. Kunci relasi berupa skalar (`lead_id`) padahal domainnya satu ke banyak (`lead_ids`).
- **Perbaikan:** hubungkan `portal_users` hanya lewat `customer_id`/`lead_id` dan baca phone/nama secara live. Di `customer_convert`, perbarui `portal_users` milik lead (set `customer_id`). Di update phone customer, perbarui atau nonaktifkan akun portal lama. `buyer_deals` memakai `{"lead_id": {"$in": lead_ids}}`. Semua lookup portal ditambah `org_id`.
- **Catatan lintas lingkup (keamanan):** `portal_router.py:129` membaca OTP master dari env dengan nilai bawaan di kode. Bila env tidak diset, siapa pun yang tahu nilai bawaan itu bisa masuk portal pembeli mana pun. Nilai tidak dikutip di laporan ini. Hapus default-nya dan matikan OTP master di produksi.

### A1-10: Marketing fee memakai dua kosakata pemicu, sehingga fee ganda untuk peristiwa yang sama tidak terdeteksi; agen dibuat lewat dua jalur
- **Tingkat:** Tinggi (uang keluar)
- **Koleksi/field:** `marketing_fees.trigger|agent_id|deal_id`, `agents.agent_type|partner_kind`
- **Bukti tulis:** manual di `marketing_fee.py:94-130`: dedup dengan `trigger` persis sama (`:102`), dengan kosakata `booking|ppjb|dp_lunas|akad|bast`, tanpa `partner_id`/`rule_id`. Otomatis di `partner_engine.py:211-262` (`create_fee_for_trigger`): kosakata `booking_fee_verified|spr_signed|ppjb_signed|akad_kredit|ajb_signed|full_payment`, juga dedup per `trigger` persis. Registri `reference` menggabungkan keduanya dalam `marketing_fee_trigger` tanpa pemetaan ekuivalensi.
- **Agen:** `marketing_fee.py:35-50` (`create_agent`, hanya `agent_type`) vs `routers/partners_router.py:90-115` (`partner_kind` + `agent_type` turunan, cek duplikat phone). `models_p27.py:144` `AgentUpdate.agent_type: Optional[str]` tanpa validasi. `marketing_fee.py:67,75` meng-update `agents` berdasarkan `id` saja tanpa `org_id`.
- **Akibat:** Untuk deal dan agen yang sama, fee manual "booking" dan fee otomatis "booking_fee_verified" (atau "akad" dan "akad_kredit") lolos dedup, sehingga fee terbayar dua kali. Agen yang dibuat dari menu marketing fee tidak punya `partner_kind`, jadi aturan fee mitra tidak berlaku atau salah.
- **Penyebab:** dua modul membangun fitur yang sama secara paralel. Enum digabung tanpa semantik ekuivalensi. Uniqueness diserahkan ke kode aplikasi.
- **Perbaikan:** definisikan `trigger_event` kanonis (mis. `booking`, `ppjb`, `akad`, `ajb`, `lunas`) dengan tabel alias dari kedua kosakata. Dedup dan indeks unik parsial pada `(org_id, deal_id, agent_id, trigger_event)` untuk status terbuka/dibayar. Satukan pembuatan agen ke `partners_router`.

### A1-11: `kyc_status="pending"` ditulis di semua jalur pembuatan, padahal tidak ada di enum; UI menampilkan "Pending" untuk KYC yang sudah terverifikasi
- **Tingkat:** Sedang
- **Koleksi/field:** `customers.kyc_status`
- **Bukti tulis:** `routers/customers_router.py:129`, `customer_convert.py:281`, `data_mgmt_import.py:269` (`"pending"`), dan upload KYC di `customers_router.py:336` (`"submitted"`). Enum `kyc_status` = draft/submitted/verified/rejected, dan `CustomerUpdate.kyc_status: ref.KycStatus` menolak `pending`.
- **Bukti baca:** `customers_router.py:110` menghitung `("pending","submitted","verified")`. `settings_store.py:80-95` (`customer.sla_hours` tanpa `pending`) jatuh ke default 336 jam. Frontend: `CustomersListTab.js:113`, `CustomerSummaryTab.js:73`, `CustomerProfilePage.js:187` memakai label `kyc_status === "submitted" ? "Terkirim" : "Pending"`, sehingga `verified`/`rejected` ikut tampil "Pending".
- **Akibat:** Hitungan per status tidak cocok dengan enum. Filter "draft" kosong. KYC terverifikasi tampil Pending. Customer tidak bisa dikembalikan ke `pending` lewat PUT. SLA KYC memakai default.
- **Penyebab:** enum ditegakkan hanya pada model request, sedangkan nilai awal di-hardcode di tiga engine.
- **Perbaikan:** nilai awal `draft` (atau tambahkan `pending` ke enum, tetapi pilih satu). Buat migrasi `pending→draft`. Label UI diambil dari `ref.label_of("kyc_status", v)`.

### A1-12: Re-assign lead tidak ikut memindahkan deal/percakapan; sales baru tidak bisa membuka deal lead-nya
- **Tingkat:** Sedang
- **Koleksi/field:** `leads.assigned_to` vs `deals.assigned_to` (snapshot dari `sales_reserve.py:72`), `conversations.owner`, tugas terbuka
- **Bukti tulis:** `routers/leads_router.py:436-450` (`assign_lead`) hanya meng-update `leads.assigned_to`.
- **Bukti baca:** `routers/deals_router.py:125` dan `:399` menolak akses (403) bila `is_scoped_sales(user)` dan `d.assigned_to != user.email`. Daftar deal juga di-scope per `assigned_to`. `routers/marketing_fee_router.py:38` dan `metrics/pricing.py:20` mengatribusikan per `deals.assigned_to`.
- **Akibat:** Setelah lead dipindah ke sales B, B bisa melihat lead tetapi mendapat 403 saat membuka deal/legal/booking lead itu, sementara sales A tetap memegang akses dan atribusi. Kredit target/komisi bisa jatuh ke orang yang salah (perlu keputusan bisnis: siapa pemilik kredit setelah re-assign).
- **Penyebab:** kepemilikan disalin ke setiap koleksi anak tanpa aturan propagasi, dan scope RBAC membaca salinan, bukan master.
- **Perbaikan:** saat re-assign, update juga deal terbuka (reserved/booked), percakapan, dan tugas terbuka (dengan audit). Atau scope akses deal berdasarkan `lead.assigned_to` secara live. Simpan `closed_by` terpisah untuk atribusi komisi.

### A1-13: Cakupan denormalisasi bolong; salinan nama/telepon yang tidak disinkronkan dipakai untuk aksi nyata
- **Tingkat:** Sedang
- **Koleksi/field:** `quotations.lead_name|lead_phone`, `contracts.customer_name|unit_code|project_name`, `units.lead_name|project_name`, `deals.lead_name`, `booking_fee_invoices.lead_name`, `marketing_fees.agent_name|unit_code`
- **Bukti peta:** `denorm.py:35-74` (`DENORM_MAP`). Master `leads` hanya menyinkronkan ke ar_invoices/appointments/surveys. `customers` hanya ke complaints/financing_apps. `units` ada di peta, tetapi tidak ada pemanggil `cascade_master_change("units")` (pemanggil hanya customers/leads/projects/subcon/construction/finance_config; `resync_all` saat startup menutup sebagian). Tidak ada entri untuk `agents`.
- **Bukti pakai:** `quotation_engine.py:399` menyalin `lead_phone`, lalu `:536` mengirim WA penawaran ke `q.get("lead_phone")`. Setelah nomor lead diubah (`leads_router.py:334-372`), penawaran dikirim ke nomor lama. `contracts_engine.ensure_contract` (`:278`) menyalin `customer_name`, yang dipakai di daftar dan dokumen kontrak.
- **Akibat:** Penawaran harga (data pribadi dan harga) bisa terkirim ke nomor yang sudah bukan milik pembeli. Nama di kontrak, daftar unit, dan fee berbeda dengan master setelah koreksi nama. Mitigasi parsial: daftar deal menggabungkan nama lead secara live.
- **Penyebab:** snapshot ditambahkan per fitur. `DENORM_MAP` adalah registri manual yang tidak diperbarui ketika salinan baru dibuat.
- **Perbaikan:** jangan pakai salinan untuk aksi (kirim WA dengan membaca `leads.phone` live). Lengkapi `DENORM_MAP` (leads→quotations/deals/booking_fee_invoices/units; customers→contracts/cancellations/customer_deposits; agents→marketing_fees; projects→units) dan tambahkan test yang gagal bila ada field `*_name` yang ditulis tetapi tidak ada di peta.

### A1-14: `financing_apps` punya dua bentuk dokumen, dua field lifecycle, dan tidak ada keunikan per deal
- **Tingkat:** Sedang
- **Koleksi/field:** `financing_apps.status|kpr_stage|disbursements|disbursement|contract_id`
- **Bukti tulis:** `routers/financing_router.py:41-70` (`status="submitted"`, `slik_status`, `disbursements: []`, tanpa `contract_id`/`kpr_stage`, tanpa cek aplikasi yang sudah ada) vs `kpr_engine.ensure_kpr_app` (`:75-104`: `contract_id`, `status="draft"`, `kpr_stage="berkas_lengkap"`, `disbursement: {}`). Indeks `(org_id, deal_id)` di `seed_indexes.py` tidak unik.
- **Bukti baca:** `kpr_engine.py:62-69` membaca `kpr_stage`. `financing_router.py:148,170` membaca `status`/`disbursements`. `kpr_of`/`_kpr_app` mengambil aplikasi terbaru berdasarkan `created_at`. Frontend memakai keduanya (`FinancingDialogs.js:77` `POST /financing` dan alur KPR kontrak).
- **Akibat:** Satu deal bisa punya dua aplikasi KPR dengan progres berbeda. Layar kontrak dan layar financing menunjukkan tahap yang berbeda. Pencairan dicatat di field yang berbeda (`disbursements` vs `disbursement`), sehingga total cair bisa terlewat.
- **Penyebab:** fitur KPR versi baru menambah field lifecycle baru tanpa memigrasi atau mematikan jalur lama.
- **Perbaikan:** `financing_router.create` memanggil `ensure_kpr_app` (idempoten). Tambahkan indeks unik parsial `(org_id, deal_id)` untuk aplikasi yang tidak ditolak/dibatalkan. Turunkan `status` dari `kpr_stage` (atau sebaliknya) di satu fungsi. Migrasikan `disbursements[]` ke satu bentuk.

### A1-15: Unit dibuat lewat dua jalur dengan bentuk dokumen berbeda
- **Tingkat:** Sedang
- **Koleksi/field:** `units.payment_status|cluster_code|block|luas_*|project_name|corner`
- **Bukti tulis:** `masterplan.py:189-220` (lengkap: hierarki, luas, `payment_status=None`) vs `routers/projects_router.py:91-110` (generator lama: kode berprefix, `payment_status="none"`, tanpa cluster/blok/luas/`project_name`). Generator lama masih dipanggil oleh `ProjectsPage.js:365`.
- **Bukti baca:** `AllUnitsTab.js:96` merender `u.payment_status || "unpaid"` (`unpaid` tidak ada di enum `unit_payment_status`). Site plan, filter cluster/blok, dan dokumen legal (A1-02) mengandalkan field yang tidak dibuat generator lama.
- **Akibat:** Unit dari generator lama tidak muncul di filter cluster/blok atau site plan dan tidak punya luas. `payment_status` punya tiga representasi untuk "belum bayar" (`None`, `"none"`, `"unpaid"` di UI).
- **Penyebab:** endpoint lama tidak dipensiunkan, dan tidak ada factory dokumen unit bersama.
- **Perbaikan:** `projects_router.generate_units` memanggil `masterplan._new_unit_doc`. Normalisasi `payment_status` menjadi `"none"`. UI memakai label enum.

### A1-16: Registri hapus/purge/force-delete yang dipelihara manual sudah menyimpang dari koleksi nyata
- **Tingkat:** Sedang
- **Koleksi/field:** `force_delete.DEAL_CHILD_COLLECTIONS|CONTRACT_CHILD_COLLECTIONS`, `master_delete`, `data_mgmt_purge.GROUPS`
- **Bukti:**
  - `force_delete.py:21-29` berisi nama koleksi yang tidak pernah ditulis di mana pun: `kpr_disbursements`, `late_fees`, `refund_debts`, `pdc_cheques`, `kpr_stages`, `contract_documents`. Koleksi nyata `pdc_instruments` (`pdc_engine.py:82`, punya `deal_id`) tidak masuk. `faktur_pajak`, `marketing_fees`, `complaints`, `warranty_claims` (ber-`deal_id`) juga tidak masuk. `_del` menelan exception.
  - `master_delete.py:45` menghapus `messages` berdasarkan `lead_id` (pesan tidak punya `lead_id`), sehingga pesan menjadi yatim di bawah percakapan yang terhapus. `:32,58,92,133` memakai status `"lost"` yang bukan status deal. Penghapusan lead/unit ikut menghapus deal batal/expired beserta invoice, kuitansi, dan jurnal booking fee tanpa cascade.
  - `data_mgmt_purge.py`: 44 koleksi yang ditulis tidak masuk `GROUPS`/`KEEP` (di antaranya `booking_fee_invoices`, `customer_deposits`, `allin_amendments`, `pdc_instruments`, `coupon_redemptions`, `lead_capture_failures`, semua `ai_*` termasuk `ai_identity`/`ai_consents` yang berisi PII). Purge "transaksi" ikut me-reset `counters`, sehingga penomoran mulai ulang sementara `booking_fee_invoices` (tanpa unik nomor) tetap ada dan nomor bisa ganda. Reset unit hanya `status/reserved_by_deal/booked_by_deal/payment_status`, sehingga `sold_by_deal`, `deal_id`, `lead_id`, `lead_name`, `customer_id`, `contract_id` tertinggal.
- **Akibat:** Force-delete dan purge meninggalkan dokumen yatim (termasuk dokumen keuangan dan PII yang seharusnya terhapus). Nomor dokumen bisa bentrok. Unit "bersih" masih membawa pembeli lama.
- **Penyebab:** tidak ada katalog skema yang bisa dibaca mesin (koleksi → FK → kebijakan hapus). Setiap modul memelihara daftarnya sendiri.
- **Perbaikan:** satu registri `schema_catalog.py` (koleksi, FK parent, kebijakan `cascade|block|nullify`, grup purge, PII). Turunkan `force_delete`, `master_delete`, purge, dan `REF_MAP` dari registri itu. Tambahkan test yang membandingkan registri dengan hasil ekstraksi `db.<koleksi>` di kode (gagal bila ada koleksi baru yang tidak terdaftar atau nama fantom).

### A1-17: Penegakan `org_id` tidak konsisten (laten, karena deployment saat ini satu org)
- **Tingkat:** Sedang (menjadi Kritis begitu ada org kedua)
- **Koleksi/field:** `org_id` di leads/deals/units/conversations/ai_*
- **Bukti:** dari 1.078 operasi berfilter dalam lingkup ini, 410 (sekitar 38%) tanpa `org_id` (leads 58/128, deals 51/118, units 42/139, conversations 32/56, ai_actions 18/21, ai_messages 11/11). Banyak di antaranya lookup sekunder setelah fetch yang sudah ter-scope. Celah nyata: `routers/deals_router.py:122` (`get_deal`) dan `:395` (`_get_deal_editable`, dipakai book/cancel/legal/force-delete) mencari deal berdasarkan `id` saja. `portal_router.py:50-61` (A1-09). Sweeper (`engine_sweepers.py:16`). Webhook meng-hardcode `org_id=ORG_ID` (`webhooks_router.py:66,84`). `stage_clock.reconcile` hanya untuk org default. `marketing_fee.py:67,75`.
- **Akibat:** saat ini nol. Dengan org kedua: user org B bisa membaca/mengubah deal org A bila tahu `id`. Lead webhook semua org masuk org default.
- **Penyebab:** konvensi `org_id` ditegakkan per pemanggil, tidak lewat lapisan akses data.
- **Perbaikan:** repository tipis `scoped(db, org).deals.find_one(...)` yang selalu menyuntik `org_id`. Lint/test statis yang menandai `db.<koleksi_bertenant>.find*/update*` tanpa `org_id`. Webhook me-resolve org dari kredensial/endpoint.

### A1-18: Status booking fee bergeser makna; nomor dokumen dan `id` tidak dijamin unik oleh DB
- **Tingkat:** Sedang
- **Koleksi/field:** `deals.booking_fee_status`, `booking_fee_invoices.no|deal_id`, `contracts.number`, `cancellations.number`, `id` di leads/deals/units/customers/contracts
- **Bukti tulis:** `booking_fee.py:23-55` (`create_invoice`) tanpa indeks unik pada `no` atau `(org_id, deal_id)`. Mirror ke `deals.booking_fee_status` menulis `recorded` untuk pembayaran **sebagian** dan `verified` untuk lunas, padahal label enum adalah "Tercatat (bukti ada)" dan "Terverifikasi finance".
- **Bukti baca:** `DealsListTab.js:133-135` dan `LeadUnitsTab.js:138-141` menampilkan `refunded`/`forfeited` sebagai "Belum dibayar". `indexes.py` hanya punya `uq_contract_deal`. Tidak ada indeks unik untuk `contracts.number`, `booking_fee_invoices.no`, `cancellations.number`, maupun `id` (hanya `users.id` dan `portal_users.id`). `ai/indexes.py` membuat indeks `id` non-unik.
- **Akibat:** Booking fee yang sudah dikembalikan atau hangus tampil "Belum dibayar", sehingga sales bisa menagih ulang. Arti `verified` bagi sales (pembayaran lunas) berbeda dengan arti bagi finance (sudah diverifikasi). Pemanggilan ganda atau reset counter (A1-16) bisa menghasilkan nomor dokumen ganda tanpa ada yang menolak.
- **Penyebab:** uniqueness diserahkan ke `sequences.next_seq` dan cek di aplikasi. Mirror status ke deal ditulis tanpa memakai label enum.
- **Perbaikan:** indeks unik `(org_id, no)`/`(org_id, number)` dan `(org_id, id)` untuk koleksi inti, serta unik parsial `(org_id, deal_id)` untuk invoice booking fee aktif. Mirror status memakai nilai sesuai label (`partial` → tambahkan nilai baru, atau jangan dipetakan ke `recorded`). UI memakai `ref.label_of("booking_fee_status")`.

### A1-19: Nilai status "fantom" di filter dan pembacaan
- **Tingkat:** Rendah
- **Bukti:** `routers/work_router.py:401,416,452` (`deals.status="active"`, bentuk quotation lama). `metrics/leads.py:339` (`appointments.status="rescheduled"`, tidak ada di enum). `master_delete.py:32,58,92,133` (`"lost"`). `lead_lifecycle.py:58` (`"sold"` untuk deal). `engine_sweepers.py:16` (`"draft"` untuk deal). `AllUnitsTab.js:96` (`"unpaid"`). `deals_router.py:70` (chip unit tanpa `handed_over`/`blocked`).
- **Akibat:** angka dashboard kerja, metrik appointment, dan hitungan unit sedikit meleset. Kebanyakan cabang kode mati yang menyesatkan pembaca kode.
- **Penyebab/perbaikan:** sama dengan akar masalah R2. Ganti literal dengan konstanta enum dan tambahkan test yang memindai literal status terhadap registri.

### A1-20: `notifications.type` berupa teks bebas; sekitar 40 nilai ditulis sementara enum memuat 5
- **Tingkat:** Rendah
- **Bukti:** `engine.py:25-50` (`create_notification`, `type` bebas). Enum `notification_type` non-strict berisi 5 nilai. `notif_center.py:38-52` (`TYPE_CATEGORY`) tidak mengenal procurement, fund_request, warning, system, follow_up, wa_channel, allin_amendment, ai_*, sehingga tipe-tipe itu jatuh ke kategori entity atau "sistem".
- **Akibat:** pengelompokan dan preferensi notifikasi per kategori tidak bekerja untuk sebagian besar tipe (pengguna tidak bisa membisukan kategori yang benar).
- **Perbaikan:** daftarkan semua tipe di enum dengan kategori, buat `create_notification` memvalidasi, dan test yang gagal bila ada tipe yang tidak terdaftar.

### A1-21: `REF_MAP` di Data Management salah target; validasi enum memakai nilai yang sudah ada di DB
- **Tingkat:** Rendah
- **Bukti:** `data_mgmt_full_schema.py:38` `scheme_id → payment_schemes`, padahal `commissions.scheme_id` merujuk `commission_schemes` (`finance_commission.py:27,49`). `:45` `conversation_id → conversations`, padahal `ai_messages`/`ai_actions.conversation_id` merujuk `ai_conversations`. `data_mgmt_full_validate.py:202-214` (`_enum_values`) membangun daftar nilai sah dari `distinct()` DB, bukan dari `reference.py`.
- **Akibat:** pemeriksa integritas melaporkan FK palsu yatim atau tidak mendeteksi yang asli. Validasi enum menganggap nilai salah yang sudah tersebar (mis. `pending`, `expired`) sebagai sah.
- **Perbaikan:** turunkan dari registri skema (A1-16). Validasi enum ke `reference.GROUPS`.

### A1-22: Periode (bulan) diturunkan dengan memotong string UTC
- **Tingkat:** Rendah
- **Bukti:** `target_store.py:20-58` memakai `str(stamp)[:7]` atas timestamp UTC, padahal ada `core_utils.period_of` (WIB). Di seluruh backend ada 30 situs `[:7]` vs 15 situs `period_of`. `ai/budget.py` `_month()` memakai UTC.
- **Akibat:** booking yang terjadi pada tanggal 1 pukul 00:00-06:59 WIB dihitung ke bulan sebelumnya di capaian target. Kuota AI bulanan bergeser 7 jam.
- **Perbaikan:** wajibkan `period_of()` dan lint untuk pola `[:7]` pada field `*_at`.

### A1-23: Identitas di koleksi AI tidak seragam
- **Tingkat:** Rendah (dugaan dampak pada sinkronisasi kontak)
- **Bukti:** `ai_messages` tanpa `org_id` (diakui di `ai/budget.py`, yang butuh `$lookup`). `ai_conversations.owner_id` polimorfik (`users.id` atau `portal_users.id`) tanpa `owner_type` yang ditegakkan. `ai_drafts.conversation_id` merujuk percakapan CRM, sedangkan `ai_messages`/`ai_actions.conversation_id` merujuk `ai_conversations`. Indeks `id` di `ai/indexes.py` non-unik. `ai/wa_agent.py` menautkan konteks lewat `contact.phone` dan snapshot `contact.lead_id` (**dugaan**: basi setelah nomor lead berubah).
- **Perbaikan:** tambahkan `org_id` ke `ai_messages`, `owner_type` wajib, ganti nama `ai_drafts.conversation_id` menjadi `crm_conversation_id`, dan buat `id` unik.

### A1-24: Inkonsistensi kecil lain
- **Tingkat:** Rendah
- `quotation_engine.py:487` (`_with_expiry`) menurunkan `expired` saat dibaca, tetapi listing `state="expired"` meng-query DB, sehingga hasilnya 0 baris padahal ringkasan menghitung expired. Dampak UI rendah karena `QuotationsTab` tidak memfilter berdasarkan state.
- `routers/customers_router.py` PUT (sekitar `:300`) tidak memeriksa duplikat NIK, padahal create memeriksa. Indeks `uq_customers_nik` (`indexes.py:59`) memicu `DuplicateKeyError`, yang muncul ke pengguna sebagai error 500, bukan pesan validasi.

---

## Akar masalah lintas temuan

| Kode | Akar masalah | Temuan terkait |
|---|---|---|
| R1 | **Tidak ada model penyimpanan.** Pydantic di `models*.py` hanya memvalidasi request. Dokumen MongoDB dibangun sebagai dict bebas di puluhan engine/router, sehingga nama field (`luas_tanah` vs `land_area`, `state` vs `status`) dan bentuk dokumen (`disbursements[]` vs `disbursement{}`) dapat menyimpang tanpa ada yang menolak. | A1-02, A1-06, A1-14, A1-15, A1-23 |
| R2 | **Enum SSOT tidak ditegakkan di jalur tulis dan tidak dipakai sebagai konstanta.** `make_validator` hanya bekerja di model request untuk grup strict. Engine menulis literal (`"expired"`, `"pending"`, `"canceled"`, `"active"`, `"lost"`). `canonicalize` mengembalikan nilai mentah bila tidak dikenal. | A1-03, A1-04, A1-07, A1-11, A1-19, A1-20 |
| R3 | **Satu field state punya banyak penulis, dan jalur lama tidak dipensiunkan.** Tidak ada fungsi transisi tunggal per entitas (deal, unit, legal). Setiap modul menulis langsung dengan aturan "terakhir menang". | A1-01, A1-03, A1-05, A1-10, A1-14, A1-15 |
| R4 | **Registri paralel dipelihara manual** (`DENORM_MAP`, `REF_MAP`, `GROUPS` purge, daftar `force_delete`/`master_delete`, `TYPE_CATEGORY`) tanpa test yang mengikatnya ke koleksi/field nyata. | A1-13, A1-16, A1-20, A1-21 |
| R5 | **Denormalisasi snapshot tanpa pemilik sinkronisasi**, dan salinan dipakai untuk aksi (kirim WA, scope RBAC, login portal). | A1-09, A1-12, A1-13 |
| R6 | **Kunci identitas tidak konsisten:** email sebagai kunci user, `lead_id` skalar vs `lead_ids[]`, portal berbasis phone, `conversation_id` dengan dua makna, `owner_id` polimorfik. | A1-09, A1-12, A1-23 |
| R7 | **Keunikan dijaga di kode aplikasi, bukan di DB**, dan kunci dedup aplikasi berbeda dengan kunci unik DB. | A1-08, A1-10, A1-14, A1-18 |
| R8 | **Konvensi `org_id` tidak ditegakkan oleh lapisan akses data.** | A1-09, A1-17 |
| R9 | **Tanggal berupa string ISO UTC dengan penurunan periode ad hoc.** | A1-22 |

---

## Daftar perbaikan berprioritas

**P0, segera (risiko uang/hukum, perbaikan kecil):**
1. A1-01: blokir pembatalan bila deal/unit sudah AJB/sold. Arahkan `POST /deals/{id}/ppjb|ajb` ke `contracts_engine.legal_advance` (atau matikan dan hapus `DealLegalDialog`), lalu migrasikan `deals.ajb` ke `contracts.legal`.
2. A1-02: perbaiki nama field luas di `docgen.py` dan `customer_hub_router.py`, lalu terbitkan ulang SPR/SPKT yang sudah dicetak bila perlu.
3. A1-06: ubah `status` menjadi `state` di `cancellation_engine.blocks`.
4. A1-04: ubah ejaan `canceled` menjadi `cancelled` (pakai konstanta).
5. A1-10: dedup marketing fee berdasarkan peristiwa kanonis dan audit fee ganda yang sudah terbayar.
6. Catatan keamanan A1-09: hapus default OTP master portal.

**P1, sprint berikutnya (integritas data operasional):**
7. A1-03: satu fungsi `release_unit` + `expired` masuk enum/SLA + rollback stage lead. Bersihkan unit `available` yang masih membawa pengikat pembeli.
8. A1-07 + A1-08: kanonikalisasi source, perbaiki pemetaan TikTok, upsert lead saat nomor sudah ada, klasifikasi `DuplicateKeyError` sebagai data. Migrasikan source lead TikTok lama.
9. A1-05: guard transisi unit (`expected_from`), simpan `prev_status` saat BAST, dan pastikan BAST finance tidak menyetel `paid_off`/`sold` tanpa memeriksa pelunasan.
10. A1-09: sinkronkan `portal_users` saat konversi/ganti nomor, pakai `lead_ids` di `buyer_deals`, tambahkan `org_id` di lookup portal.
11. A1-12: propagasi re-assign ke deal, percakapan, dan tugas terbuka.

**P2, penguatan struktural (mencegah kambuh):**
12. Tambahkan indeks unik: `(org_id, id)` di koleksi inti, nomor dokumen, booking fee aktif per deal, financing aktif per deal (A1-14, A1-18).
13. Buat katalog skema mesin-baca, lalu turunkan registri denorm/REF_MAP/purge/force-delete darinya, plus test drift (A1-13, A1-16, A1-21).
14. Buat helper `scoped(db, org)` dan lint filter tanpa `org_id` (A1-17).
15. Buat model penyimpanan (TypedDict/Pydantic) untuk deals, units, contracts, financing_apps, customers, dipakai oleh fungsi `insert`/`update` bersama. Validasi enum di jalur tulis (`ref.require(group, value)`) (R1, R2).
16. Pensiunkan jalur lama: `projects_router.generate_units`, `financing_router.create` (diganti `ensure_kpr_app`), `marketing_fee.create_agent` (A1-14, A1-15, A1-10).
17. Rapikan hal Rendah: literal fantom, tipe notifikasi, `period_of`, identitas AI (A1-19 s/d A1-24).

---

## Catatan lintas lingkup (singkat, untuk agen finance/keamanan)
- `finance_engine.recognize_revenue` (`finance_engine.py:741-775`, lewat `POST /ar/{deal_id}/bast`) mengubah status unit dan deal sebagai efek samping pengakuan pendapatan (lihat A1-05). Perlu ditinjau dari sisi pengakuan pendapatan (PSAK 72).
- Purge "transaksi" me-reset `counters` sementara sebagian koleksi keuangan tidak ikut terhapus, sehingga ada risiko nomor dokumen keuangan ganda (A1-16).
- OTP master portal memakai nilai bawaan di kode (`portal_router.py:129`), sebuah isu keamanan. Nilainya sengaja tidak dikutip.
