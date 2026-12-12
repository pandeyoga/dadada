# R1 — Akar Penyebab dan Kesenjangan terhadap Standar: Integritas Lapisan Data Estora

Audit skema data putaran 2, sudut **akar penyebab + standar/ideal**. Tanggal 12 Desember 2026, HEAD `0ad7275`.
Dasar: laporan putaran 1 `docs/audit/2026-12-12-audit-skema-data.md` (E-01..E-50, AM-1..AM-9) dan laporan rinci A1/A2/B/C.
Semua rujukan kode relatif terhadap `backend/` kecuali disebut lain. Laporan ini tidak memuat nilai rahasia, kunci, kata sandi bawaan, atau OTP.

Konvensi:
- **R1-xx** = temuan baru putaran ini. **AM-10..AM-14** = akar masalah baru (melengkapi AM-1..AM-9).
- **[dugaan]** = mekanismenya terlihat di kode/dokumen, tetapi frekuensi, dampak produksi, atau tafsir hukumnya belum terbukti.
- Kematangan (0–4): **0** tidak ada · **1** ad hoc, per modul · **2** pola benar ada di sebagian tempat, tidak wajib · **3** ditegakkan terpusat di satu lapisan dan diuji di CI · **4** dijamin platform/DB dan dipantau di produksi.

---

## 1. Ringkasan untuk pemilik

**Pertanyaan pemilik:** mengapa kelas-kelas masalah di audit putaran 1 bisa terjadi, dan seperti apa idealnya menurut standar yang diakui.

**Jawaban singkat:** ke-50 temuan bukan 50 kecerobohan terpisah. Semuanya tumbuh dari **lima akar terdalam**. Masing-masing berlapis dari teknis ke desain lalu ke proses:

1. **Lapisan data tanpa kontrak yang bisa dieksekusi.** Pydantic hanya dipakai untuk request. **96% (821 dari 854)** situs tulis membangun dokumen sebagai dict tangan, dan **0** koleksi punya validator DB. "Registri entitas" hanya berupa dokumen prosa yang mencakup **20%** koleksi. Saat audit September 2026 menemukan pola yang sama ("Pola B"), perbaikannya berupa dokumen `FIELD_MAP.md` plus 2 regex, bukan constraint. Kelas yang sama muncul lagi di Desember (E-07, E-09, E-21).
2. **Platform DB tidak mampu menjamin atomisitas.** Produksi menjalankan `mongod` **standalone** (tanpa replica set), sehingga transaksi multi-dokumen, *retryable writes*, dan *change streams* mustahil. Akibatnya spesifikasi desain sendiri memilih *"unique-ish check + atomic update"*. Keunikan, idempotensi, dan transisi status menjadi logika aplikasi yang tidak pernah diuji paralel.
3. **GL ditempelkan sebagai proyeksi dari "worksheet" yang bisa diubah.** GL dibangun di Fase 13 *"no changes to finance_engine"*. Dokumen kerja (AR, pajak, kuitansi) tetap bisa di-*replace*, dihapus, dan ditimpa, termasuk lewat impor/restore/purge generik. Buku besar tidak pernah menjadi catatan imutabel. Ini akar dari E-02, E-03, E-04, E-16, dan E-17.
4. **Model waktu satu sumbu.** NFR hanya berbunyi "simpan UTC, tampil WIB". Tidak ada konsep **tanggal bisnis/efektif**. Akibatnya kuitansi tidak punya tanggal transaksi, jurnal bertanggal saat *dispatcher* jalan, periode diambil dari potongan string UTC, dan nomor dokumen dari jam server UTC (E-05, E-33, R1-01, R1-02).
5. **Proses aditif per fase dengan pengaman perilaku, bukan pengaman struktur.** Fase 13 s/d 101 dikerjakan agen AI dan diterima lewat "testing agent" dan 75 skrip gate lokal di atas seed 1-tenant, tanpa CI dan tanpa ADR. Riwayat VCS sebelum 2026-10-01 hilang. Modul baru dipasang di samping jalur lama. Perbaikan bersifat lokal, misalnya pelepasan unit di Fase 58 diperbaiki di 1 dari 5 salinan, lalu muncul lagi sebagai E-10. Pengetahuan tersimpan di **1.157 komentar "Fase NN"**.

**Kematangan rata-rata saat ini 1,2 dari 4** (18 area; rincian §8). Terendah ada di retensi/arsip (0), atomisitas (1), skema (1), dan waktu (1). Target realistis 12 bulan: rata-rata ±3.

**Lima kesenjangan terbesar terhadap standar:**
1. **Tanpa atomisitas multi-dokumen.** Ini bertentangan dengan anjuran MongoDB *"Always use a replica set in production"*, dan transaksi hanya tersedia di replica set atau sharded cluster.
2. **Buku besar tidak imutabel.** Jurnal bisa dihapus fisik atau diedit lewat `force_delete`, purge, impor "Semua Data", restore, dan migrasi baris. `audit_logs` pun bisa ditulis ulang. Praktik standar adalah koreksi hanya lewat reversal, dan UU KUP Ps. 28(11) mewajibkan simpan 10 tahun.
3. **Tanpa skema penyimpanan.** Belum ada `$jsonSchema` maupun model penyimpanan. 303 grup enum (281 bertanda *strict*) hanya ditegakkan di request.
4. **Keunikan dan idempotensi tidak dijamin DB.** `source_event` tidak unik, **17 koleksi uang/legal tanpa indeks unik**, dan tidak ada `Idempotency-Key`. Kegagalan membuat indeks unik hanya dicatat sebagai peringatan, sehingga *constraint drift* antar-instance tidak terlihat.
5. **Tanpa tanggal efektif dan *tax point* yang benar.** Pisah batas (*cut-off*) pendapatan/kas tidak terjamin (PSAK 72). Pajak dicatat **satu baris per deal**, padahal faktur uang muka dan PPh final terutang per penerimaan. Nomor faktur dibangkitkan sendiri, padahal di Coretax NSFP diberikan DJP.

**Keputusan baru yang dibutuhkan** (lihat §11): ADR model tenancy (DB per instance vs `org_id`), migrasi ke replica set, kebijakan retensi/arsip, sumber tanggal efektif kuitansi, dan butir pajak per penerimaan.

---

## 2. Metode dan batasan

| Pendekatan | Cara | Keluaran |
|---|---|---|
| Arkeologi git | `git log/--follow/-S` atas berkas lapisan data, pola pesan commit, penulis | Semua berkas inti hanya punya **satu** commit: impor `7c4ef86` (2026-10-01, **1.758 berkas, 301.026 baris**). Riwayat sebelumnya tidak ada di repo, sehingga `git blame` tidak bisa memberi tanggal asal |
| Rekonstruksi pra-riwayat | `memory/` (PRD, AUDIT_SINTESIS 2026-09-06, VERIFIKASI 2026-09-06, plan_archive_*), `docs/analysis/01–19` (spesifikasi "SIPRO Rebuild"), `docs/v2/20–52`, `test_reports/iteration_1..46.json`, komentar "Fase NN" di kode | Garis waktu keputusan desain (§3) |
| Pengukuran statis (AST) | Skrip baca-saja `tools/write_sites.py` + `tools/cas.py` (lampiran A) atas **920 situs tulis aplikasi** (`insert/update/replace/delete/find_one_and_*`, di luar test/seed). Juga AST `create_index(unique=True)`, pemindai daftar koleksi manual, dan grep terarah | Tabel angka §4 |
| Riset standar | Dokumen resmi MongoDB, IETF, Stripe, pola microservices.io/Fowler, praktik ledger (Modern Treasury, ERPNext), IFRS 15/PSAK 72, DJP/Coretax, UU KUP, UU 8/1997, UU PDP, kerangka mutu data DAMA/UK Gov | §7, §8, daftar sumber |

**Batasan:**
- Hitungan AST adalah **batas bawah**: tulisan lewat `db[nama_dinamis]` (158 tempat) dan helper bertingkat tidak semuanya teratribusi ke koleksi. Klasifikasi "dict tangan" berarti *bentuk* dokumen ditentukan di situs tulis. Nilainya boleh berasal dari request yang sudah divalidasi.
- Tidak ada akses ke DB produksi. Status indeks unik per instance tidak diketahui **[dugaan]**.
- Tafsir pajak dan akuntansi di sini adalah pembanding standar, **bukan opini pajak/akuntan**. Wajib dikonfirmasi konsultan.
- Test suite aplikasi tidak dijalankan. Tidak ada perubahan pada repo.

---

## 3. Bagaimana dan kapan kelas masalah masuk (arkeologi)

Karena riwayat git terputus pada 2026-10-01, urutan berikut direkonstruksi dari artefak pra-riwayat dan penanda fase di kode. Nomor fase bukan tanggal. Tanggal hanya ditulis bila ada di dokumen.

| Tahap | Bukti | Keputusan/kejadian | Kelas masalah yang lahir |
|---|---|---|---|
| **Spesifikasi "SIPRO Rebuild"** (dok 01–19; sebagian desain di-*clone/port* dari basis kode pendahulu) | `docs/analysis/09_CRITICAL_REVIEW…:40` *"ENTITY_REGISTRY sesungguhnya belum ada … Ini blocker #1"*; `11_ENTITY_REGISTRY.md:356` *"Dok ini = kontrak data … WAJIB update dok ini … sebelum kode berubah"* | Skema dijadikan **dokumen markdown**, bukan artefak yang dieksekusi | AM-1, AM-7 (kontrak data tanpa penegak) |
| | `17_NFR…:12` *"Simpan UTC ISO-8601; tampil WIB"* | Hanya ada aturan untuk *instant*; tanggal bisnis tidak didefinisikan | AM-6, **AM-10** |
| | `17_NFR…:17` *"Booking unit atomic (`find_one_and_update`)"* | Satu-satunya NFR konkurensi, dan **memang diterapkan dengan benar** (`sales_reserve.py:62-64`) | (kontrol positif: yang tertulis di NFR, dibangun) |
| | `12_STATE_MACHINES…:41` *"Enforce via unique-ish check + atomic update"*; `13_ENGINE_SPEC.md:17` *"Alternatif sederhana fase awal: dispatch synchronous in-request"* | Keunikan & idempotensi **sengaja** di lapisan aplikasi | AM-4, AM-3 |
| | `17_NFR…:22` *"Seed realistis (1 org …) untuk demo & test"*; `:23` batas ukuran berkas (router ≤800, util ≤300) | Data uji satu tenant; berkas dipecah berdasarkan ukuran | AM-5 (tak teruji), fragmentasi model (`models_pNN`) |
| | `15_FINANCE_MODEL_AND_TAX.md:6` *"worksheet-level … GL double-entry penuh & e-Faktur = fase lanjut"* | Keuangan dibangun sebagai **worksheet yang bisa diubah** | AM-9, **AM-12** |
| **Fase 13 (EPIC 3.4)** | `gl_engine.py:1-5` *"Journals are auto-posted from the existing event outbox (no changes to finance_engine)"* | GL menjadi **proyeksi** dari event subledger; idempotensi `ev:<event_id>` | E-02, E-03, E-04, E-16, E-17 |
| **"Audit forensik"** (sebelum Fase 27) | `sequences.py:1-12` (9 tempat `count_documents()+1`), `indexes.py:1-9` (*"23 natural key tanpa proteksi DB"*), `migrations.py:1-10` (kanonikalisasi enum saat startup) | Constraint ditambahkan **reaktif**. Indeks yang gagal dibuat dilaporkan tanpa menggagalkan startup | AM-4 (sebagian), AM-2 (normalisasi pasca-fakta), **R1-07** |
| **Fase 25–65** | 1.157 penanda "Fase/Phase NN" di kode; `indexes.py` ditambah per fase (27, 31, 39, 43, 44, 45, 47, 48, 50, 51B, 53, 65); 30 `models_pNN.py`, 36 `reference_pNN.py`, 27 `seed_phaseNN.py`, 5 `scheduler_pNN.py` | Pola **aditif per fase**: model/enum/seed/scheduler baru per fase. Jalur baru (mis. `contracts_engine` legal) dibangun di samping jalur lama (`deals_router` legal) | AM-3, E-06, E-12, E-28, E-29 |
| **2026-09-06: audit SIPRO** | `memory/AUDIT_SINTESIS.md:135-163`: Pola A (aturan di docstring), Pola B (nama field mirip), Pola C (satu konsep banyak tempat; *"4 salinan `period_of`"*) | Pencegahan dipilih berupa `FIELD_MAP.md` + `verify_field_names.py` (**2 regex atas nama variabel**), `verify_card_drilldown.py`, dan perluasan audit form UI (`:340-349`) | Pola B dan C **kambuh** sebagai AM-1 dan AM-6 (E-05, E-07, E-09, E-21) |
| **Fase 58** (sesi 2026-09-06) | `plan.md:17-35`: unit kembali ke stok tapi masih "terjual"; diperbaiki di `cancellation_engine._release_unit` | Perbaikan di **1 dari 5** implementasi pelepas unit | E-10 (sweeper `engine_sweepers.py:13-26` masih hanya `status: available`) |
| **Pemulihan repo** | `memory/PRD.md` §2026-10-01; `memory/VERIFIKASI…:3-6` (*"Lingkungan ini dipulihkan dari kode repo, BUKAN salinan database produksi"*) | Kode pindah lewat beberapa repositori/branch pemulihan. Riwayat commit tidak ikut | Hilangnya jejak keputusan (*blame*, alasan); proses |
| **2026-10-01** | `7c4ef86` impor 301.026 baris (penulis `emergent-agent-e1`); `.emergent/emergent.yml` (image `fastapi_react_mongo_shadcn_base_image…`) | Baseline. Semua berkas inti lapisan data (`indexes.py`, `seed_indexes.py`, `gl_engine.py`, `core_utils.py`, `numbering.py`, `force_delete.py`, `data_mgmt_purge.py`, `deploy/*.yml`) hanya punya commit ini | — |
| **2026-11-28/29: Estora AI** | 17 koleksi `ai_*` baru; **82/82** situs tulis dict tangan; 3/17 berindeks unik; `ai/indexes.py:61-63` turun ke indeks biasa bila unik gagal | Pola lama berlanjut pada kode baru dari penulis lain (Claude). Akar ada di **default platform dan proses**, bukan orangnya | AM-1, AM-4, R1-07 |
| | `247294f`, `6d6c9d8`, `f7e1dda`: *"pecah … agar ≤ 800 baris (tanpa perubahan perilaku)"* | Pemecahan berkas dipicu metrik ukuran, bukan batas agregat | Kohesi model/aturan per koleksi tetap tidak ada |

**Inti arkeologi:** masalah tidak masuk karena satu keputusan buruk. Masalah masuk karena empat keputusan awal yang masuk akal untuk demo/MVP (schemaless + dokumen-sebagai-kontrak, atomisitas di aplikasi, keuangan worksheet dulu, waktu = UTC) **tidak pernah ditinjau ulang** saat sistem berubah menjadi buku besar resmi multi-tenant. Penyebabnya tidak ada mekanisme yang memaksa peninjauan, seperti ADR, *definition of done* data, atau CI dengan gate struktural.

---

## 4. Angka kunci (kuantifikasi akar)

| Ukuran | Nilai | Catatan/bukti |
|---|---|---|
| Situs tulis aplikasi (di luar test/seed) | **920** (532 `update_one`, 235 `insert_one`, 59 `update_many`, 66 delete, 17 `find_one_and_update`, …) | `tools/sites.json` |
| Situs tulis non-delete yang membangun bentuk dokumen dengan tangan | **821/854 = 96,1%** (insert: 240/243) | Hanya 31 (3,6%) memakai `model_dump()`, dan itu pun model **request** |
| Model penyimpanan (`*Doc`) / koleksi ber-`$jsonSchema` | **0 / 0** | `grep collMod\|\$jsonSchema\|create_collection` = 0 |
| Kelas Pydantic | 448 (354 di `models*.py`, tersebar di 36 berkas) | semuanya DTO request/response |
| Koleksi yang ditulis aplikasi | **188** (+14 berkas dengan koleksi dinamis) | putaran 1 menghitung 192 koleksi dari 3.598 operasi |
| Koleksi tertulis yang disebut di "kontrak data" `11_ENTITY_REGISTRY.md` | **37/188 = 20%** | dokumen tidak berubah sejak impor |
| Penggunaan transaksi (`start_session`/`with_transaction`) | **0** | — |
| Write/read concern eksplisit, `retryWrites` | **0** | `db.py:17` klien default |
| Topologi Mongo produksi | **standalone**, `--logpath /dev/null` | `deploy/docker-compose.yml:5`, `deploy/compose.instance.yml:8` |
| Update yang men-`$set` field siklus hidup dengan filter yang menjaga nilai asal (compare-and-set) | **24/187 = 13%** (units 1/14, deals 0/7, contracts 0/5, ar_invoices 0/4, purchase_orders 0/4, cash_advances 0/5, booking_fee_invoices 0/4) | `tools/cas.py` |
| Field versi (*optimistic lock*) / `arrayFilters` | **0 / 0** | `$inc` dipakai di 33 situs |
| Penulis `units.status` | **12 berkas, 14 situs**, 5 literal + 2 ekspresi | lihat §5 AM-3 |
| Implementasi "lepaskan unit" | **5** (`cancellation_engine`, `deal_cancel`, `engine_sweepers`, `force_delete`, `data_mgmt_purge`) | hanya 1 yang mengosongkan `sold_by_deal` |
| Penulis `ar_invoices` (semua / `items`) | 10 situs di 7 berkas / 7 situs di 5 berkas | E-03, E-17 |
| Penulis `contracts` | 12 situs di 7 berkas | — |
| Koleksi dengan ≥1 indeks unik (selain `_id`) | **98/188 = 52%** (sebagian hanya pada `id`/token) | AST `create_index(unique=True)` + registri |
| Koleksi uang/legal **tanpa** indeks unik apa pun | **17**: `receipts`, `ap_invoices`, `payments_out`, `cash_vouchers`, `cash_transfers`, `booking_fee_invoices`, `cancellations`, `tax_records`, `commissions`, `deals`, `events`, `customer_deposits`, `pdc_instruments`, `refund_debts`, `loan_payments`, `bank_matches`, `payment_intakes` | E-01, E-02, E-12, E-34 |
| Berkas yang membuat indeks | 14 berkas (80 panggilan di `seed_indexes.py`) | registri indeks terpecah |
| Grup enum / bertanda *strict* / terikat validator request / ditegakkan di jalur simpan | **303 / 281 / ±156 / 0** | `reference*.py`; `make_validator` hanya di model request |
| Fungsi ber-default `org_id=ORG_ID` / fallback `user.get("org_id", ORG_ID)` | **348 / 709** | AM-5 |
| Pemotongan string tanggal `[:7]` / `[:10]` / `[:4]` vs pemanggilan `period_of` | **33 / 210 / 47** vs **17** | AM-6 |
| Definisi WIB | 4 cara: `core_utils.py:54` (offset tetap), `wa_compliance.py:19` (offset tetap), `ai/budget_guard.py:21` (`ZoneInfo`), `+timedelta(hours=7)` ad hoc (≥3 tempat) | AM-6 |
| Daftar koleksi yang dirawat tangan | **26 daftar di 17 berkas** | AM-7 |
| Pemanggilan `audit_log(...)` | 313 situs; insert terpisah, tanpa before/after standar | `rbac.py:496-502` |
| Fungsi uji / gate / CI | **1.168** fungsi test; **75** skrip gate (`scripts/run_all_gates.sh`); **0** pipeline CI (`.github/` tidak ada) | — |
| Uji yang menjalankan permintaan paralel | 2 berkas (keduanya AI) + `scripts/poc_35.py` (antrean offline); **0** untuk alur uang | — |
| Uji/gate yang memakai org kedua | **0** (seed membuat `org-nusa` di `seed.py:127`) | AM-5 |
| Laporan *testing agent* yang menyebut tenant kedua | 0/46 | `test_reports/` |
| Penanda "Fase/Phase NN" / komentar "dulu…/sebelum ini…" di kode | **1.157 / 295** | memori proyek ada di komentar |

---

## 5. Rantai sebab per akar masalah (5-whys, teknis → desain → proses)

Format per akar: **gejala → why 1..5**, lalu bukti kuantitatif dan temuan yang dijelaskan.

### AM-1 · Tidak ada skema penyimpanan
| Lapis | Sebab |
|---|---|
| Gejala | Nama field API ≠ nama simpan (`land_area` vs `luas_tanah`, `status` vs `state`, `amount` vs `revenue`) → nol/"belum ditetapkan" yang diam (E-07, E-09, E-21) |
| Why 1 (teknis) | Setiap modul membangun dict sendiri: 96% situs tulis; Motor menerima dict apa pun; DB tanpa `$jsonSchema` |
| Why 2 (teknis) | Pydantic dipakai sebagai DTO FastAPI (pola bawaan image template `fastapi_react_mongo_shadcn_base_image`), tidak sebagai model penyimpanan; tak ada lapisan *repository* |
| Why 3 (desain) | Spesifikasi menetapkan skema sebagai **dokumen** (`11_ENTITY_REGISTRY.md`, "kontrak data") yang mencakup 20% koleksi. Aturan governance "update dok sebelum kode" tidak punya penegak |
| Why 4 (desain) | Model dipecah per fase dan per batas ukuran berkas (`models_p27..p85`, refactor "≤800 baris"), sehingga tidak ada satu "rumah" per koleksi |
| Why 5 (proses) | Audit 2026-09-06 sudah menamai kelas ini (Pola B). Tindak lanjutnya adalah pengaman **detektif** (2 regex bergantung nama variabel `it`/`inv`), bukan pengaman **preventif** di batas data. Gate dijalankan manual di DB seed, tanpa CI. Kelas yang sama lolos lagi |
| Bukti | `scripts/verify_field_names.py:13-18`; `memory/FIELD_MAP.md` (5 bentuk); kode baru AI 82/82 dict tangan |
| Menjelaskan | E-07, E-09, E-16, E-21, E-28, E-29, E-43, E-44, E-48; R1-10 |

### AM-2 · Enum/status sebagai literal bebas
| Lapis | Sebab |
|---|---|
| Gejala | `expired`, `cancelled`, `void`, `pending`, `canceled` ditulis/dibaca di luar kamus (E-10, E-11, E-19, E-25, E-41) |
| Why 1 | Engine menulis string literal. Tidak ada modul konstanta. `canonicalize` mengembalikan nilai mentah bila tak dikenal (`reference.py:125-148`) |
| Why 2 | Kamus (303 grup, 281 *strict*) hanya terikat ke model **request** lewat `_opt/_req` (`reference.py:186-191`). Proses latar dan engine tidak melewati request |
| Why 3 (desain) | Kamus dirancang sebagai **SSOT label UI/dropdown** (bahkan ada grup `dynamic` yang menerima nilai dari DB), bukan sebagai constraint domain. "Strict" bermakna "divalidasi saat input", bukan "dijamin di data" |
| Why 4 | Normalisasi dilakukan pasca-fakta saat setiap startup (`migrations.py:1-10`), sehingga nilai liar dianggap wajar dan "dibersihkan nanti" |
| Why 5 (proses) | Gate kosakata yang dibuat (`audit_forms_deep.py`, Pola C) memindai **frontend**. Tidak ada pemindai literal status di backend dan tidak ada CI |
| Menjelaskan | E-10, E-11, E-15, E-18, E-19, E-25, E-31, E-41, E-42 |

### AM-3 · Banyak penulis per status; jalur lama tetap hidup
| Lapis | Sebab |
|---|---|
| Gejala | Unit `handed_over` tertimpa `sold`; AJB lewat jalur lama tak dikenali pembatalan; unit "tersedia" membawa pembeli lama (E-06, E-08, E-10) |
| Why 1 | `units.status` ditulis 14 situs di 12 berkas; hanya 1/14 memakai guard nilai asal; ada 5 implementasi pelepas unit |
| Why 2 | Tidak ada modul transisi per agregat. Dokumen `12_STATE_MACHINES_AND_INVARIANTS.md` ada, tetapi hanya sebagai prosa |
| Why 3 (desain) | Pengembangan aditif: "sumber kebenaran" baru (`contracts_engine`) dibangun **di samping** jalur lama. Tidak ada kebijakan pensiun endpoint (410/delegasi) |
| Why 4 (proses) | Perbaikan bug bersifat lokal di fungsi yang ditemukan bermasalah. Contoh nyata: Fase 58 memperbaiki `cancellation_engine._release_unit` (`plan.md:23-33`), tetapi `engine_sweepers.reservation_expiry_sweeper` tetap hanya men-set `status: available` (`engine_sweepers.py:20-22`). Kelas bug yang sama muncul lagi sebagai E-10 |
| Why 5 (organisasi) | Tidak ada pemilik domain/arsitek data yang menolak penulis kedua. Penerimaan fase = gate perilaku fitur baru lulus |
| Menjelaskan | E-06, E-08, E-10, E-12, E-14, E-28, E-29, E-46 |

### AM-4 · Keunikan dan idempotensi hanya di kode aplikasi
| Lapis | Sebab |
|---|---|
| Gejala | Jurnal ganda, nomor kembar, fee ganda, komisi ganda, lead ganda (E-01, E-02, E-12, E-14, E-34) |
| Why 1 | Pola cek-lalu-insert. `journal_entries(org_id, source_event)` tidak unik (`seed_indexes.py:128`). 17 koleksi uang/legal tanpa indeks unik. Dispatcher tanpa klaim (`engine.py:638-653`) |
| Why 2 | Tidak ada transaksi: 0 pemakaian. Event ditulis terpisah dari perubahan bisnis (`engine.py:16-22`) |
| Why 3 (platform) | `mongod` standalone (`deploy/*.yml`), padahal transaksi, *retryable writes*, dan *change streams* butuh replica set. Pilihan atomisitas tinggal "satu dokumen + cek aplikasi" |
| Why 4 (desain) | Spesifikasi menulis keputusan itu secara eksplisit: *"unique-ish check + atomic update"*, *"dispatch synchronous in-request"*. Satu-satunya NFR konkurensi hanya untuk booking, dan itu **benar diterapkan**. Pola idempotensi yang baik dipasang per kasus saat ada insiden (`client_ref` antrean offline, `fingerprint` mutasi bank, `dedup_key` WA, indeks kontrak per deal di Fase 53) dan tidak diangkat menjadi standar lintas modul |
| Why 5 (proses) | Konkurensi tidak pernah diuji untuk uang (0 uji paralel alur uang). Uvicorn `--workers 1` (`deploy/Dockerfile.backend:25`) membuat race jarang terlihat di demo, meski `asyncio` tetap menyisipkan coroutine di setiap `await` **[frekuensi: dugaan]**. Indeks unik yang gagal dibuat hanya di-*log* (R1-07) |
| Menjelaskan | E-01, E-02, E-12, E-14, E-17, E-32, E-34, E-37, E-39; R1-07, R1-09, R1-11 |

### AM-5 · `org_id` tidak ditegakkan terpusat
| Lapis | Sebab |
|---|---|
| Gejala | Tenant kedua tanpa jam tahap; lookup portal/deal tanpa org (E-13, E-24) |
| Why 1 | 348 fungsi ber-default `org_id=ORG_ID`; 709 fallback `user.get("org_id", ORG_ID)` |
| Why 2 | Tidak ada repository ber-scope; `db.py:1-4` *"SIPRO runs internal-first with a single default org"* |
| Why 3 (desain, R1-14) | Ada **dua model tenancy tanpa ADR**: produksi memakai **instance per domain dengan DB sendiri** (`deploy/add_instance.sh:2`, `compose.instance.yml`), sementara kode memakai `org_id` dalam satu DB. Karena tiap instance praktis satu org, kebocoran tidak pernah terlihat |
| Why 4 (proses) | NFR menetapkan seed 1 org untuk demo dan test. Seed kemudian menambah `org-nusa`, tetapi 0 uji/gate memakainya |
| Menjelaskan | E-10, E-13, E-24, E-43 |

### AM-6 · Konvensi waktu tidak tunggal → diperdalam menjadi **AM-10**
| Lapis | Sebab |
|---|---|
| Gejala | Bulan tertutup berubah; periode kas ≠ periode GL; SLA/target bergeser 7 jam (E-05, E-33) |
| Why 1 | `[:7]` di 33 tempat vs `period_of` 17 panggilan; 4 definisi WIB; `date` jurnal berformat campuran |
| Why 2 | Tidak ada tipe tanggal di model; tanggal disimpan sebagai string bebas |
| Why 3 (desain) | NFR hanya mengatur **instant** ("simpan UTC") dan tidak mendefinisikan **tanggal kalender bisnis** (tanggal kuitansi, tanggal BAST, tanggal jurnal) yang hidup di zona Asia/Jakarta. Lihat AM-10 |
| Why 4 (proses) | Audit 2026-09-06 menemukan "4 salinan `period_of`, 2 perilaku" (CFG-01). Perbaikannya menyatukan **fungsi**, tetapi tidak menetapkan **konvensi penyimpanan**. Kode yang memotong string tetap bertambah |
| Menjelaskan | E-05, E-33, E-45 (+C-A08); R1-01, R1-02 |

### AM-7 · Registri manual yang menyimpang
| Lapis | Sebab |
|---|---|
| Why 1 | 26 daftar koleksi tangan di 17 berkas (`force_delete`, `data_mgmt_purge` ×4, `gl_project_cash` ×2, `master_delete` ×2, `projects_router` ×3, …); `verify_data_integrity.SCOPED` hanya 31 koleksi |
| Why 2 | Tidak ada katalog skema yang bisa dibaca mesin (AM-1). Setiap fitur yang butuh "daftar koleksi" membuatnya sendiri |
| Why 3 (proses) | Menambah koleksi tidak memicu kewajiban memperbarui daftar-daftar itu, karena tidak ada uji yang membandingkan daftar dengan koleksi nyata |
| Menjelaskan | E-16, E-27, E-30, E-35, E-38, E-42, E-49 |

### AM-8 · Impor/ekspor/seed melewati normalisasi → diperdalam menjadi **AM-11**
| Lapis | Sebab |
|---|---|
| Why 1 | Impor menulis dict langsung ke DB; konversi sel generik; 187 situs tulis seed/migrasi |
| Why 2 (desain) | Kebutuhan pemilik (migrasi dari Excel, backup/restore, reset demo) dibangun sebagai **CRUD generik atas koleksi mentah**, bukan atas API domain |
| Why 3 | Karena DB tidak punya constraint, jalur generik ini tidak punya "jaring terakhir" (AM-11, R1-05) |
| Menjelaskan | E-14, E-23, E-25, E-27, E-41, E-50; R1-05 |

### AM-9 · Satu wadah banyak makna → akar desainnya **AM-12**
| Lapis | Sebab |
|---|---|
| Why 1 | `receipts` dua arah, `ar_invoices.items` milik 5 berkas/7 situs, `units.status` 3 dimensi, akun dari prefix kode |
| Why 2 (desain) | Keuangan dirancang sebagai worksheet (`15_FINANCE…:6`). GL ditambahkan kemudian tanpa memecah worksheet (AM-12) |
| Why 3 (proses) | Penyederhanaan awal tidak pernah dipecah karena setiap fase hanya menambah kolom/jenis item di wadah yang sama |
| Menjelaskan | E-03, E-04, E-08, E-13, E-18, E-20, E-22, E-26, E-27, E-36, E-38, E-39, E-47 |

### AM-10 (baru) · Tanggal efektif bisnis tidak dimodelkan (model waktu satu sumbu)
| Lapis | Sebab |
|---|---|
| Gejala | Kuitansi tidak punya tanggal transaksi; jurnal penerimaan/pendapatan bertanggal saat *dispatcher* jalan; nomor dokumen bertahun/bulan UTC server; pajak per periode `created_at` |
| Why 1 | `ReceiptCreate` tidak punya field tanggal (`models.py:373-382`). Dokumen kuitansi hanya punya `created_at` (`finance_engine.py:558-573`). `_gl_payment_received` tidak mengirim `date=` (`gl_engine.py:263-284`), sehingga `d = date or ts` (`:161`). `recognize_revenue` memakai `now` (`finance_engine.py:760-766`). `numbering._now()` UTC (`numbering.py:152-153, 254-267`) |
| Why 2 | Event outbox tidak membawa `effective_date`; GL adalah proyeksi event (AM-12) sehingga mewarisi waktu proses, bukan waktu bisnis |
| Why 3 (desain) | Tidak ada pembedaan **valid time** (kapan terjadi secara bisnis) vs **transaction time** (kapan direkam), konsep dasar sistem akuntansi bitemporal |
| Why 4 (proses) | NFR waktu hanya satu baris. Uji memakai seed yang ditulis "sekarang", jadi entri terlambat tidak pernah diuji |
| Menjelaskan | E-05, E-33, (E-22 tanggal upah = `period_end`); R1-01, R1-02, R1-04 |

### AM-11 (baru) · Jalur administratif generik melewati semua invarian domain
| Lapis | Sebab |
|---|---|
| Gejala | Impor "Semua Data" dapat insert/update/delete mentah di semua koleksi kecuali 5, termasuk `journal_entries`, `accounting_periods`, `counters`, `audit_logs`. Restore dari JSON unggahan tanpa checksum. Purge menghapus seluruh jurnal/pajak. `force_delete` menghapus jurnal fisik |
| Why 1 | `data_mgmt_full_schema.py:15` (`EXCLUDED` hanya 5 koleksi); `data_mgmt_full_session.py:193,209,219`; `data_mgmt_backup.py:153-176`; `data_mgmt_purge.py:17-36` |
| Why 2 | DB tidak punya validator, constraint imutabilitas, maupun peran DB per koleksi. Mongo tanpa autentikasi (`MONGO_URL: mongodb://mongo:27017`), sehingga aplikasi memegang semua hak |
| Why 3 (desain) | Kebutuhan operasional (reset demo sebelum go-live, migrasi Excel, pemulihan) dijadikan **fitur produk permanen** tanpa membedakan mode "setup" dan "operasional" |
| Why 4 (proses) | Penerimaan fitur menilai "bisa memulihkan/mengimpor", bukan "tidak boleh merusak buku yang sudah ditutup" |
| Menjelaskan | E-16, E-23, E-30; R1-05, R1-06 |

### AM-12 (baru) · Buku besar sebagai proyeksi dari dokumen kerja yang bisa diubah
| Lapis | Sebab |
|---|---|
| Gejala | GL ≠ subledger setelah replace/hapus/klik ganda (E-02, E-03, E-04, E-16, E-17) |
| Why 1 | Subledger bersifat *mutable* dan sebagian *replace* (`tax_records.delete_many` lalu insert ulang, `finance_engine.py:393-398`; `_recalc_invoice` menulis ulang `items`). GL di-*append* lewat event |
| Why 2 | Tidak ada invarian "subledger hanya berubah lewat posting" dan tidak ada transaksi yang mengikat keduanya |
| Why 3 (desain) | Fase 13 menambahkan GL *"no changes to finance_engine"*. Keputusan ini menjaga stabilitas jangka pendek tetapi mengunci impedansi: dokumen bisa diedit, buku tidak bisa, dan tidak ada pihak yang memiliki rekonsiliasinya |
| Why 4 (proses) | Rekonsiliasi `finance_audit.reconcile` dibuat setelahnya sebagai detektor (dan tidak mencakup 1-1300) |
| Menjelaskan | E-02, E-03, E-04, E-16, E-17, E-18, E-36, E-37 |

### AM-13 (baru, proses) · Siklus koreksi lokal tanpa gate struktural
| Lapis | Sebab |
|---|---|
| Gejala | Kelas temuan Sept 2026 kambuh di Des 2026; bug yang sudah diperbaiki muncul lagi di salinan lain |
| Why 1 | Pengaman berupa 75 skrip gate perilaku di DB seed, dijalankan manual (`scripts/run_all_gates.sh`). Tidak ada CI. Gate struktural tidak ada atau dangkal (2 regex) |
| Why 2 | Penerimaan per fase oleh *testing agent* (46 iterasi; ringkasan berupa smoke/lulus-N, misalnya `iteration_44.json`) |
| Why 3 | Tidak ada ADR. Keputusan tersimpan di 1.157 komentar "Fase NN" dan 295 komentar "dulu…". Riwayat VCS pra-2026-10-01 hilang |
| Why 4 (organisasi) | Pengembangan cepat oleh agen AI (penulis commit `emergent-agent-e1`, lalu `Claude`) dengan pemilik sebagai satu-satunya penentu prioritas. Tidak ada peran arsitek data atau reviewer finansial yang memegang hak veto struktural **[dugaan: tidak ada reviewer manusia teknis; berdasarkan artefak]** |
| Menjelaskan | Semua AM sebagai pemungkin; R1-10, R1-15 |

### AM-14 (baru, platform) · Topologi dan operasi DB tidak mendukung integritas
| Lapis | Sebab |
|---|---|
| Bukti | `mongod` standalone tanpa `--replSet`, log ke `/dev/null` (`deploy/docker-compose.yml:5`, `compose.instance.yml:8`); `mongodump --db … --archive` tanpa `--oplog`, simpan 14 hari (`deploy/backup.sh:9,15`); Mongo tanpa autentikasi di jaringan internal; `SEED_DEMO_USERS` default `true` di compose produksi (`:32`/`:37`) |
| Why (desain) | Compose dibuat untuk "satu VPS, satu perintah" (`docs/DEPLOY_VPS.md`). Standalone adalah default image Mongo, tanpa keputusan tertulis |
| Akibat | Transaksi, *retryable writes*, *change streams* (untuk outbox/CDC/audit), dan PITR tidak tersedia. Validator mode `warn` tidak akan terlihat karena log dibuang. Backup tidak konsisten saat scheduler menulis tiap 8 detik |
| Menjelaskan | E-02, E-17 (tak bisa diperbaiki dengan transaksi tanpa ini); R1-08 |

### Diagram Ishikawa ringkas — "Integritas data Estora rapuh"

| Tulang | Sebab utama |
|---|---|
| **Metode (proses)** | Pengembangan aditif per fase; perbaikan lokal; penerimaan berbasis smoke/gate perilaku; tanpa ADR; tanpa *definition of done* data (migrasi, indeks, validator) |
| **Mesin (platform)** | Mongo standalone tanpa auth/log; Motor menerima dict bebas; uvicorn 1 worker menyembunyikan race; scheduler in-process + dispatch inline ±28 tempat |
| **Material (data)** | Seed 1 tenant "jalur bahagia"; impor Excel generik; backup tidak konsisten 14 hari |
| **Manusia/organisasi** | Agen AI sebagai pengembang utama; pemilik non-teknis sebagai satu-satunya pemutus; tak ada peran arsitek data/akuntan sistem |
| **Pengukuran** | Gate regex/perilaku di seed; tanpa CI; tanpa metrik mutu data produksi; kegagalan indeks unik hanya di log |
| **Lingkungan/manajemen** | Tekanan fitur dan demo (prototipe, pitch, riset kompetitor di Nov); batas ukuran berkas sebagai metrik kualitas; repo berpindah dan riwayat hilang |

---

## 6. Temuan baru putaran ini (R1-xx)

| ID | Judul | Sev | Bukti (file:baris) | Akibat | Akar | Terkait |
|---|---|---|---|---|---|---|
| **R1-01** | Kuitansi tanpa tanggal transaksi; jurnal kas/pendapatan bertanggal saat *dispatch*, bukan tanggal bisnis | **Tinggi** | `models.py:373-382` (tanpa field tanggal); `finance_engine.py:558-573` (hanya `created_at`); `payment_intake.py:70,131-134` (`transfer_date` hanya masuk ke **teks catatan**); `bank_match.py:209` (tanggal mutasi tidak diteruskan); `gl_engine.py:161,263-284`; `finance_engine.py:760-766` (`recognized_at` = waktu klik) | Uang yang tiba 31 Des tetapi dicatat 2 Jan masuk Januari (*cut-off* kas, PPN uang muka, PPh final). BAST 30 Des yang diklik 3 Jan memindahkan pendapatan ke tahun berikutnya. Denda dihitung terhadap "hari ini" sehingga keterlambatan input bisa menjadi denda pembeli **[dugaan dampak]** | AM-10, AM-12 | E-05, E-33, E-03, E-22 |
| **R1-02** | Nomor dokumen mengambil tahun/bulan dan periode reset dari jam server UTC, bukan tanggal dokumen (WIB) | Sedang | `numbering.py:152-153,254-267` (`_now()` UTC → `render(..., dt)` dan `_period(reset, dt)`); `gl_engine.py:173` (`year=ts[:4]`); `tax_engine.py:117-120` (`datetime.now()` naif; counter `faktur` **tanpa** scope tahun) | Kuitansi 1 Jan 00:00–06:59 WIB bernomor tahun lalu dan memakai counter tahun lalu. Dokumen mundur-tanggal bernomor tahun berjalan. Urutan nomor ≠ urutan tanggal, padahal pemeriksa memakainya sebagai bukti kelengkapan | AM-10 | E-01, E-05 |
| **R1-03** | Nomor faktur pajak dibangkitkan sendiri berformat NSFP lama; tidak ada field NSFP resmi/status Coretax | Sedang (kepatuhan) | `tax_engine.py:117-120,168,187` (*"Kode & No. Seri Faktur"* tercetak dari counter internal); `grep nsfp` = 0 | Di Coretax, NSFP diberikan DJP otomatis setelah faktur ditandatangani dan berhasil diunggah. Nomor internal yang mirip NSFP bisa tertukar dengan nomor resmi. Rekonsiliasi SPT Masa PPN ↔ Coretax tidak punya kunci | AM-1, AM-4 | E-01, E-04 |
| **R1-04** | Butir data pajak = satu baris per deal (PPN, PPh, BPHTB), bukan per *tax point* (penerimaan/termin) | **Tinggi** (kepatuhan) **[tafsir pajak: dugaan, perlu konsultan]** | `finance_engine.py:393-398` (3 baris per deal, `status: pending`, `base = price`); `tax_engine.py:141-171` (faktur per deal); `finance_engine.py:84-86` (PPN = harga × tarif float, tanpa DPP nilai lain/fasilitas) | Faktur uang muka dibuat saat penerimaan sebelum penyerahan (PER-11/PJ/2025 Ps. 31(2)b menurut DJP). PPh final pengalihan dibayar atas penerimaan. Model per deal tidak bisa menghasilkan kewajiban per masa secara benar, dan replace AR menghapus/menulis ulang (E-04) | AM-9, AM-12 | E-04 |
| **R1-05** | Impor "Semua Data" dan restore unggahan dapat menulis/menghapus mentah buku besar, periode, counter, dan jejak audit | **Tinggi** | `data_mgmt_full_schema.py:15,64-67`; `data_mgmt_full_session.py:186-219` (mode `replace` menghapus baris yang tak ada di berkas); `data_mgmt_backup.py:153-176`; `routers/data_mgmt_router.py:169-177` (restore dari unggahan, tanpa checksum/tanda tangan); audit hanya agregat (`routers/data_mgmt_full_router.py:129-130`) | Jurnal periode tertutup, `accounting_periods`, `counters`, dan `audit_logs` bisa diubah tanpa jejak per baris. Imutabilitas buku besar dan *tamper-evidence* audit tidak bisa diklaim | AM-11 | E-23, E-16 |
| **R1-06** | Purge "transaksi" menghapus seluruh jurnal, pajak, faktur, bukti potong, periode akuntansi, dan counter tanpa syarat go-live/periode tertutup; backup hanya 14 hari | **Tinggi** (retensi) | `data_mgmt_purge.py:17-36,93-117`; snapshot bawaan aktif tetapi bisa dimatikan (`routers/data_mgmt_router.py:190-206`, `snapshot: bool = True`); `deploy/backup.sh:9` | Bertentangan dengan kewajiban simpan 10 tahun (UU KUP Ps. 28(11); UU 8/1997 Ps. 11) begitu sistem dipakai sebagai pembukuan resmi | AM-11, AM-14 | E-30, E-16 |
| **R1-07** | Constraint unik bersifat "anjuran": kegagalan membuat indeks unik hanya di-*log*, startup berlanjut; modul AI turun ke indeks biasa | Sedang | `indexes.py:219-222`; `server.py:192-194`; `ai/indexes.py:61-63` | Instance dengan data kembar lama berjalan **tanpa** constraint yang diyakini ada. Status constraint berbeda antar-instance (*constraint drift*) dan tidak tampak di `/health` **[dugaan: belum diketahui instance mana yang terdampak]** | AM-4, AM-13 | E-01, E-32 |
| **R1-08** | DB produksi standalone, log dibuang, backup tanpa `--oplog` | **Tinggi** (pemungkin) | `deploy/docker-compose.yml:5,24`; `compose.instance.yml:8,28`; `deploy/backup.sh:15` | Transaksi/*retryable writes*/*change streams*/PITR tidak tersedia. Dump saat scheduler menulis tiap 8 detik bisa tidak konsisten (jurnal ada, subledger belum) | AM-14 | E-02, E-17 |
| **R1-09** | Dispatcher outbox mengulang **semua** handler bila satu gagal; setelah 3 kali menjadi `failed` (posting GL bisa hilang); tanpa klaim/lease | Sedang–Tinggi | `engine.py:638-653`; dispatch inline ±28 tempat + scheduler tiap 8 detik; pemantauan hanya hitungan di `finance_audit.py:57-58` | Handler yang sudah sukses diulang, sehingga idempotensinya bergantung pada cek-lalu-insert (E-02). Event yang gagal permanen menghilangkan jurnal tanpa alarm | AM-4, AM-12 | E-02 |
| **R1-10** | "Kontrak data" hanya prosa dan basi: 20% koleksi; tidak berubah sejak impor; 17 koleksi `ai_*` baru tanpa entri | Sedang (proses) | `docs/analysis/11_ENTITY_REGISTRY.md:356`; `git log` dokumen = 1 commit | Tidak ada sumber yang bisa dipakai untuk validator, purge, dan katalog | AM-1, AM-7, AM-13 | E-35 |
| **R1-11** | Transisi status dan akumulator tanpa compare-and-set atau versi: 13% update status ber-guard; 0 field versi; 0 `arrayFilters` | **Tinggi** | `tools/cas.py` (rincian per koleksi §4) | Mekanisme umum di balik "terakhir menang" (E-08) dan *lost update* (E-17) | AM-3, AM-4 | E-08, E-17, E-02 |
| **R1-12** | Pengakuan pendapatan: 6 tulisan non-atomik; nilai = total AR (termasuk denda); tanggal = klik | Sedang (akuntansi) | `finance_engine.py:741-782` | Pendapatan bisa tercatat tanpa jurnal (atau sebaliknya) bila proses terputus. Denda (bukan pendapatan dari kontrak penjualan) ikut 4-1100 (E-03). *Cut-off* (R1-01) | AM-12, AM-10 | E-03, E-08 |
| **R1-13** | Kebijakan pembulatan dan representasi tarif tidak tertulis: `round()` (banker's) di 271 tempat, tarif pajak `float`, `Decimal` hanya di `ads_engine.py` | Rendah–Sedang | `finance_engine.py:55-60,84-86`; `tax_engine.py:35,44,157-159` | Selisih Rp1 antara faktur, jurnal, dan SPT. Hasil berbeda dari aturan setengah-ke-atas yang lazim dipakai manusia/Excel **[dugaan besaran]** | — | E-45 |
| **R1-14** | Dua model tenancy tanpa keputusan tertulis (instance-per-domain vs `org_id`) | Sedang (arsitektur) | `deploy/add_instance.sh:2`; `db.py:1-4,20`; 348 default `ORG_ID` | Investasi penegakan `org_id` (P1-9 putaran 1) tidak punya dasar keputusan. K-09 tidak bisa dijawab tanpa ADR | AM-5 | E-24, E-13 |
| **R1-15** | Gate struktural dan konkurensi absen: 0 CI; uji paralel hanya modul AI dan antrean offline; gate dijalankan di seed | Sedang (proses) | `scripts/run_all_gates.sh`; `scripts/verify_field_names.py:13-18`; `scripts/verify_data_integrity.py:41-47` (daftar 31 koleksi tangan) | Kelas E-02/E-17/E-24 tidak bisa terdeteksi oleh pengaman yang ada | AM-13 | E-02, E-17, E-24 |

**Kekuatan yang perlu dipertahankan** (kontrol positif untuk arsitektur target): `post_journal` adalah satu-satunya penyisip jurnal dan memeriksa keseimbangan, akun, serta periode tertutup. Posting otomatis ke periode tertutup **digeser** ke periode terbuka dengan catatan, mirip praktik ERPNext (`gl_engine.py:113-185`). `revenue_recognitions`, `contract_liabilities`, dan `contracts` unik per deal. Booking unit memakai CAS atomik. `counters` memakai `$inc` atomik. Kunci natural ada untuk `ad_spend`, `bank_transactions.fingerprint`, `wa_reminders.dedup_key`, dan `offline_intake.client_ref`. Uang disimpan sebagai integer rupiah. Tim jelas **mengenal** polanya. Yang hilang adalah **penerapan wajib lintas modul**.

---

## 7. Standar dan praktik ideal (ringkasan riset)

| Area | Yang dikatakan standar/praktik | Sumber |
|---|---|---|
| Transaksi | Operasi satu dokumen atomik. Transaksi multi-dokumen didukung di replica set dan sharded cluster. *"availability of distributed transactions should not be a replacement for effective schema design"* | MongoDB Transactions |
| Topologi | *"Use a standalone mongod instance for testing and development … Always use a replica set in production."* Konversi standalone → replica set mempertahankan data di node awal | MongoDB Convert Standalone to Replica Set |
| Retryable writes / change streams | Keduanya butuh replica set/sharded cluster (*retryable*: *"Not supported on standalone instances"*) | MongoDB Retryable Writes; Change Streams |
| Validasi skema | `$jsonSchema` (draft 4 + `bsonType`; tanpa `$ref`/`format`/`integer`). `validationLevel` `strict`/`moderate` (moderate tidak memaksa dokumen lama yang sudah melanggar). `validationAction` `error`/`warn` (*warn* mencatat ke log mongod)/`errorAndLog` (8.1+) | MongoDB Schema Validation; Specify Validation Level; Handle Invalid Documents; `$jsonSchema` |
| Keunikan bersyarat | Indeks unik + `partialFilterExpression`: keunikan hanya berlaku untuk dokumen yang cocok filter (`$exists`, `$type`, `$eq`, `$in`, …; **tanpa** `$ne`/`$nin`) | MongoDB Partial Indexes |
| Uang | Biner floating point *"unsuitable for monetary arithmetic"*; pilih `Decimal128` atau integer berskala | MongoDB Model Monetary Data |
| Write concern | Default implisit `w: majority`; dengan journaling, `majority` dapat berarti `j: true` | MongoDB Write Concern |
| Backup | `--oplog` membuat dump mencerminkan *"a single moment in time"*, hanya pada node ber-oplog (replica set) | MongoDB `mongodump` |
| Hak akses DB | Privilege bisa dibatasi per koleksi (mis. `find`+`insert` tanpa `remove`) | MongoDB Collection-Level Access Control |
| Idempotensi API | `Idempotency-Key` unik, jangan dipakai ulang dengan payload berbeda (422). Permintaan bersamaan dengan kunci sama → 409. Fingerprint payload opsional. Kebijakan kedaluwarsa dipublikasikan (draft-09, 2026-11-21). Stripe menyimpan status dan body respons pertama, membandingkan parameter, dan menghapus kunci setelah ≥24 jam | IETF draft-ietf-httpapi-idempotency-key-header; Stripe Idempotent Requests |
| Outbox / inbox | Pesan disimpan **dalam transaksi yang sama** dengan perubahan bisnis. Relay bisa mengirim lebih dari sekali sehingga konsumen harus idempoten dengan mencatat ID pesan yang sudah diproses | microservices.io Transactional Outbox; Idempotent Consumer |
| Konkurensi | *Optimistic Offline Lock*: deteksi konflik (versi) lalu batalkan | Fowler, P of EAA |
| Buku besar | Transaksi *mutable* saat pending, **imutabel** setelah posted; koreksi dengan transaksi pembalik (Modern Treasury). Pembatalan menambah baris lawan dan tidak menghapus. Penghapusan GL Entry bukan cara koreksi. Periode tertutup memblokir pembatalan (ERPNext). Square Books: basis data akuntansi double-entry yang imutabel | Modern Treasury; ERPNext; Square |
| Pendapatan properti (PSAK 72 = IFRS 15) | Pendapatan diakui saat kewajiban pelaksanaan terpenuhi (pengendalian beralih). *Over time* hanya bila salah satu kriteria ¶35 terpenuhi (mis. hak tagih yang dapat dipaksakan atas pekerjaan selesai). Bila tidak, *point in time* (¶38). Agenda IFRIC Mar 2018 untuk kontrak real estat. Untuk rumah tapak di Indonesia praktiknya umumnya saat serah terima | IFRS 15; IFRIC Mar 2018; Bisnis/PwC; KPMG |
| Retensi | Buku, catatan, dokumen dasar pembukuan, termasuk hasil pengolahan pembukuan elektronik/aplikasi online, **disimpan 10 tahun** di Indonesia (UU KUP Ps. 28(11)); sanksi Ps. 39. UU 8/1997 Ps. 11: 10 tahun sejak akhir tahun buku | DDTC; DJP (SDSN UU KUP); UU 8/1997; Hukumonline |
| Data pribadi | Data dihapus/dimusnahkan setelah masa retensi **kecuali ditentukan lain oleh peraturan** (UU PDP). Retensi pajak/dokumen perusahaan termasuk "ditentukan lain" | UU 27/2022 (pasal.id, JDIH Komdigi) |
| Faktur pajak | Coretax memberikan **NSFP otomatis** setelah faktur ditandatangani dan berhasil diunggah (tidak perlu permintaan manual). Format 17 digit (PER-11/PJ/2025 Ps. 37). Faktur uang muka wajib dibuat saat pembayaran diterima sebelum penyerahan (PER-11/PJ/2025 Ps. 31(2)b) | DJP Coretaxpedia; DDTC; IKPI |
| PPh final pengalihan | PP 34/2016: 2,5% (umum), 1% (rumah sederhana/RSS) atas nilai bruto bagi pelaku usaha pokok. Kewajiban terkait penerimaan pembayaran dan dibayar sebelum akta ditandatangani | DJP/Setkab/DDTC |
| Waktu | Simpan *instant* dalam UTC (ISO 8601). Untuk nilai yang dimasukkan manusia sebagai waktu/tanggal lokal, simpan nilai lokal + zona sebagai sumber dan UTC sebagai turunan (*"Storing UTC is not a silver bullet"*) | Skeet; ISO 8601; Python `zoneinfo` |
| Mutu data | Enam dimensi: akurasi, kelengkapan, konsistensi, ketepatan waktu, keunikan, validitas (DAMA UK; diadopsi UK Gov Data Quality Framework) | UK Gov DQF; IBM |

---

## 8. Matriks kesenjangan (standar → kondisi kini → target)

Kolom "Kini/Target" adalah skala kematangan 0–4 (§ konvensi).

| # | Standar / praktik ideal | Estora kini (bukti) | Kesenjangan | Risiko | Menjelaskan | Target konkret untuk codebase ini | Kini → Target |
|---|---|---|---|---|---|---|---|
| 1 | **Skema penyimpanan** ditegakkan DB (`$jsonSchema`) + model penyimpanan tunggal | 0 validator; 96% dict tangan; DTO request saja (`models*.py`) | Tidak ada penegak bentuk dokumen | Nol/kosong yang diam di dokumen legal & laporan | E-07, E-09, E-21, E-28, E-29, E-48 | `backend/storage/models/<koleksi>.py` (Pydantic `*Doc`, `extra="forbid"` untuk inti); generator `$jsonSchema` (inline `$ref`, `int`→`bsonType:["int","long"]`, enum dari kamus) dijalankan saat deploy; inti ke `moderate`+`warn`, lalu `error`; CI: AST situs tulis ke koleksi inti wajib lewat repository | 1 → 3 (inti keuangan 4) |
| 2 | **Kosakata terkendali** di jalur simpan | 303 grup, ±156 terikat request, 0 di simpan; `canonicalize` mengembalikan mentah | Literal liar & filter negatif | Tagihan ke pembeli batal; hitungan salah | E-10, E-11, E-19, E-25, E-41, E-42 | Konstanta ter-*generate* dari kamus (`enums.DEAL.CANCELLED`); `enum` di validator DB; pemindai literal CI; konstanta filter positif (`AR_OPEN`) | 1 → 3 |
| 3 | **Keunikan kunci bisnis & nomor dokumen** oleh indeks unik (parsial) | 52% koleksi punya ≥1 unik; 17 koleksi uang/legal tanpa; kegagalan di-*log* saja (R1-07) | Duplikat mungkin; constraint *drift* | Kuitansi kembar, fee/komisi ganda | E-01, E-12, E-32, E-34, E-39 | Satu `index_registry.py` (semua indeks + alasan + filter parsial); readiness `/health` **merah** bila indeks wajib absen; daftar unik minimum di §9.3 | 2 → 4 |
| 4 | **Idempotensi** API (Idempotency-Key) & konsumen event (inbox) | `source_event` tidak unik; tanpa header; kunci UUID per panggilan (`loan.pay:`) | Retry/klik ganda menggandakan uang | Jurnal ganda | E-02, E-12, E-14, E-37 | Koleksi `idempotency_keys(org_id,key)` unik + fingerprint + respons tersimpan + TTL 7 hari, wajib di POST uang; `event_consumptions(event_id, handler)` unik; kunci bisnis deterministik (`ap.approve:<bill>`, `rcpt:<receipt_id>`) | 1 → 3 |
| 5 | **Atomisitas multi-dokumen** (transaksi pada replica set) | 0 transaksi; standalone | Tulisan berangkai bisa terputus di tengah | GL ≠ subledger | E-02, E-03, E-04, E-17; R1-08, R1-12 | Replica set (minimal 1 anggota, idealnya 3); `with_transaction` untuk: kuitansi+alokasi+liabilitas+outbox; AP approve/pay; pembatalan; pengakuan pendapatan; replace AR | 1 → 3 |
| 6 | **Konkurensi optimistik / CAS** | 13% transisi ber-guard; 0 versi; 0 `arrayFilters` | *Last-writer-wins* | Status & saldo salah | E-08, E-17; R1-11 | Field `version` (int) pada agregat inti; `update_one({id, version}, {$set…, $inc:{version:1}})`, `modified_count==0` → 409; `arrayFilters` untuk item; `$inc` untuk akumulator | 1 → 3 |
| 7 | **Mesin status** satu pemilik per agregat | `units.status` 12 berkas; 5 pelepas unit; jalur legal ganda | Penulis paralel | Jual ganda unit ber-AJB | E-06, E-08, E-10, E-12, E-28, E-29 | `domain/<agregat>/transitions.py` (tabel `ALLOWED[from]→to`, guard, emit) satu-satunya penulis field status; uji CI "penulis tunggal" (AST: `$set` ke `units.status` di luar modul = gagal); endpoint lama 410/delegasi | 1 → 3 |
| 8 | **Buku besar imutabel**, koreksi lewat reversal, double-entry, periode tertutup | Seimbang dicek; periode tertutup + geser otomatis ✔; tetapi hapus fisik (`force_delete.py:87,177`), purge, impor/restore, edit baris (`cash_bank.py:101`) | Imutabilitas tidak dijamin | Neraca periode tertutup berubah; audit pajak gagal | E-02, E-16, E-30; R1-05, R1-06 | Kebijakan *reversal-only*: `journal_entries` tanpa update/delete (peran DB tanpa `remove`/`update` setelah auth aktif; validator `status ∈ {posted}`); `reverse_journal(id, reason, date)`; hapus jurnal dari purge/impor/restore; hash berantai per org (opsional, kematangan 4) | 2 → 4 |
| 9 | **Waktu**: instant UTC + **tanggal bisnis** lokal + periode turunan | Hanya instant; `[:7]` 33×; kuitansi tanpa tanggal; nomor dari jam UTC | *Cut-off* & periode salah | Laporan tertutup berubah; pajak salah masa | E-05, E-33; R1-01, R1-02 | Konvensi §9.4 (`*_at` BSON Date UTC; `*_date` `YYYY-MM-DD` zona org/proyek; `period` disimpan saat tulis); `value_date` wajib di kuitansi/pembayaran; event membawa `effective_date`; nomor dokumen dari `doc_date`; lint `[:7]`/`[:10]` pada `*_at` | 1 → 3 |
| 10 | **Uang**: tipe pasti + aturan pembulatan eksplisit | Integer IDR ✔; `round()` banker's 271×; tarif `float` | Selisih Rp1; aturan tak terdokumentasi | Ketidakcocokan faktur ↔ jurnal | E-45; R1-13 | `money.py`: `Decimal` + `ROUND_HALF_UP` (atau aturan DJP yang dikonfirmasi) untuk pajak/proporsi; tarif sebagai basis poin `int` (1200 = 12%); validator `bsonType: long` | 2 → 3 |
| 11 | **Multi-tenancy** dengan keputusan tertulis | 348 default `ORG_ID`; instance-per-DB di produksi | Model ganda | Kebocoran bila >1 org per DB | E-13, E-24; R1-14 | ADR: (a) DB per tenant → hapus kompleksitas `org_id` bertahap, **atau** (b) `org_id` wajib → `scoped(db, org)` + uji 2 tenant di CI | 1 → 3 |
| 12 | **Integritas referensial & katalog** mesin-baca | 26 daftar tangan; registri prosa 20% | Daftar menyimpang | Yatim, PII tertinggal | E-16, E-27, E-30, E-35, E-38 | `schema_catalog.yaml` ter-*generate* + diverifikasi AST (koleksi, FK, kebijakan hapus, grup retensi, PII, denorm); semua registri diturunkan darinya | 1 → 3 |
| 13 | **Jejak audit** tahan ubah, lengkap (siapa/kapan/sebelum/sesudah) | `audit_logs` insert terpisah, 313 situs, tanpa diff standar; bisa ditimpa impor/restore | Tidak lengkap & bisa diubah | Sengketa tak bisa dibuktikan | E-16, E-23; R1-05 | Audit dari *change streams* (pasca replica set) ke koleksi append-only di DB/peran terpisah; diff before/after; impor/restore tidak menyentuh audit | 1 → 3 |
| 14 | **Retensi 10 tahun** (UU KUP, UU 8/1997) + minimisasi PII (UU PDP) | Purge hapus semua; backup 14 hari; tanpa arsip | Tidak patuh begitu jadi pembukuan resmi | Sanksi Ps. 39 UU KUP; kehilangan bukti | E-30; R1-06 | `retention_policy` per kelas koleksi; purge hanya di mode `setup` (belum ada periode tertutup/posting nyata); arsip bulanan imutabel (ekspor bertanda tangan + checksum ke object storage WORM) disimpan ≥10 tahun; PII non-finansial dihapus sesuai PDP | 0 → 3 |
| 15 | **Model data pajak** per *tax point*; NSFP dari Coretax | 3 baris per deal; nomor faktur internal mirip NSFP | Masa & nomor salah | Kurang/lebih bayar; sanksi administrasi | E-04; R1-03, R1-04 | `tax_events(org_id, source_receipt_id, tax_type)` unik; `tax_point_date`, `period`, `status pending→reported→paid` (balik via koreksi); `faktur.internal_ref` + `nsfp` (nullable, diisi dari Coretax) + `coretax_status`; aturan dikonfirmasi konsultan | 1 → 3 |
| 16 | **Data pengakuan pendapatan** (PSAK 72) | Model liabilitas kontrak ✔; *point-in-time* BAST ✔; idempoten per deal ✔; tanggal = klik; denda ikut; 6 tulisan non-atomik | *Cut-off* & ukuran | Laba antarperiode salah | E-03, E-08; R1-12 | `recognized_date` = tanggal BAST (dari `unit_handovers`); transaksi tunggal; denda ke pendapatan lain-lain/akun terpisah; ADR kebijakan *point in time* vs *over time* per jenis kontrak | 2 → 3 |
| 17 | **Pengukuran mutu data** (6 dimensi DAMA) di produksi | 75 gate di seed, manual; `finance_audit.reconcile` (tanpa 1-1300) | Tidak ada metrik produksi | Masalah baru terlihat saat diaudit | semua | Job harian `dq_checks` per dimensi (keunikan nomor, validitas enum, kelengkapan `value_date`, konsistensi GL↔subledger termasuk 1-1300, ketepatan waktu event pending/failed) → koleksi `dq_findings` + kartu di dashboard | 2 → 3 |
| 18 | **Tata kelola perubahan**: CI, ADR, migrasi berversi | 0 CI; 0 ADR; migrasi idempoten tiap startup; riwayat pra-Okt hilang | Keputusan tak tercatat; regresi lolos | Kambuh | semua; R1-10, R1-15 | CI (GitHub Actions) menjalankan gate struktural + uji 2 tenant + uji paralel + ekspor-impor round-trip; `docs/adr/` (mulai: replica set, tenancy, reversal-only, tanggal bisnis, butir pajak); migrasi bernomor sekali jalan di `migration_runs` | 1 → 3 |
| 19 | **Platform DB**: replica set, auth, log, backup PITR | Standalone, tanpa auth, log `/dev/null`, dump 14 hari | Tidak ada fondasi untuk 4/5/13 | Kehilangan data; tak bisa transaksi | R1-08 | `--replSet rs0` + keyfile/auth; user aplikasi berperan terbatas; log ke stdout/berkas dengan rotasi; `mongodump --oplog` (atau snapshot volume) + retensi berjenjang (harian 14, bulanan 12, tahunan 10) | 1 → 3 |

**Ringkasan kematangan (18 area tata kelola data; baris 19 = pemungkin platform):** kini rata-rata **1,2** (0 = 1 area, 1 = 12 area, 2 = 5 area). Target 12 bulan rata-rata **3,1**, dengan buku besar, keunikan, dan skema inti keuangan di level 4.

---

## 9. Arsitektur target lapisan data

### 9.1 Prinsip
1. **DB adalah penjaga terakhir.** Setiap invarian yang menyangkut uang, nomor resmi, atau hukum dijamin oleh indeks unik, validator, atau transaksi, bukan hanya oleh kode.
2. **Satu penulis per fakta.** Setiap field status/akumulator punya satu modul pemilik. Penulis lain memanggil modul itu.
3. **Buku besar = sumber kebenaran finansial yang imutabel.** Subledger boleh berupa proyeksi/agregat, tetapi perubahan uang selalu lahir dari posting. Koreksi hanya lewat reversal.
4. **Dua sumbu waktu.** Semua fakta bisnis membawa tanggal efektif (WIB/zona proyek) **dan** instant rekam (UTC).
5. **Kontrak data dieksekusi.** Model penyimpanan → JSON Schema → validator DB → katalog → registri turunan, semuanya dari satu sumber dan diverifikasi CI.

### 9.2 Lapisan

```
API (FastAPI, DTO request)  ──►  Layanan domain per agregat (deal, unit, contract, ar, receipt,
                                  ap, journal, tax, fee) : transitions.py, invariants, idempotency
                                        │  (satu-satunya pemanggil repository)
                                        ▼
                    Repository ber-scope  scoped(db, org)  +  StorageModel *Doc  (validasi Pydantic)
                    + version (CAS)  + session (transaksi)  + outbox.add(event) dalam transaksi yang sama
                                        ▼
            MongoDB replica set: $jsonSchema (moderate→strict/error), indeks unik parsial (registri tunggal),
            peran DB per koleksi (journal_entries: find+insert saja), change streams → audit append-only
                                        ▼
       Relay outbox (klaim find_one_and_update + lease) ──► handler idempoten (event_consumptions unik)
       DQ job harian (6 dimensi) ──► dq_findings ; Arsip bulanan imutabel (≥10 tahun)
```

### 9.3 Daftar minimum constraint unik (tambahan/ubahan)
| Koleksi | Kunci | Filter parsial |
|---|---|---|
| `journal_entries` | `(org_id, source_event)` | `source_event: {$type: "string"}` |
| `receipts` | `(org_id, receipt_no)` | `receipt_no` string |
| `booking_fee_invoices` | `(org_id, no)` | string |
| `cash_vouchers`, `cash_transfers`, `cancellations`, `payments_out` | `(org_id, no/number)` | string |
| `deals` | `(org_id, unit_id)` | `status: {$in: ["reserved","booked"]}` (aktif) |
| `commissions` | `(org_id, deal_id, assignee, rule_id)` | `status: {$in: ["pending","approved","paid"]}` |
| `marketing_fees` | `(org_id, deal_id, agent_id, trigger_event)` | status terbuka/dibayar |
| `tax_events` (baru) | `(org_id, source_receipt_id, tax_type)` | — |
| `ap_invoices` | `(org_id, vendor_id, vendor_invoice_no)` | `vendor_invoice_no` string |
| `events` | `(org_id, dedup_key)` | `dedup_key` string |
| `event_consumptions` (baru) | `(event_id, handler)` | — |
| `idempotency_keys` (baru) | `(org_id, key)` | — (+TTL) |
| Semua koleksi inti | `(org_id, id)` | — (E-32) |
| Ganti `agents(org_id,name)`, `workers(org_id,name)` | telepon/NIK | string (nama bukan identitas) |

### 9.4 Konvensi waktu dan uang (normatif)
- `*_at`: instant, **BSON Date UTC** (bukan string). String ISO hanya di API.
- `*_date`: tanggal kalender `YYYY-MM-DD` dalam zona `orgs.timezone`/`projects.timezone` (bawaan `Asia/Jakarta`). Wajib di dokumen finansial: `value_date` (kuitansi, pembayaran, mutasi), `doc_date` (dokumen bernomor), `bast_date`, `journal.date`.
- `period`: `YYYY-MM`, dihitung **sekali saat tulis** dari `*_date`. Dipakai posting, kunci, laporan, dan closing.
- Nomor dokumen: token tahun/bulan dan scope counter dari `doc_date`, bukan jam server.
- Posting ke periode tertutup: `date` tetap tanggal efektif asli dicatat sebagai `original_date`; `date` jurnal = tanggal pertama periode terbuka (praktik yang sudah ada dijadikan field, bukan teks memo).
- Uang: `long` rupiah. Perhitungan proporsional/pajak memakai `Decimal` dengan aturan pembulatan terdokumentasi. Tarif dalam basis poin.

### 9.5 Dari pola ke kode (contoh penamaan)
- `domain/units/transitions.py::transition(org, unit_id, expected_from, to, *, by, reason, session)` yang meng-update `{id, org_id, status: expected_from, version}`, lalu `outbox.add("unit.status_changed")`.
- `domain/ledger/post.py::post(org, business_key, effective_date, lines, *, session)` dengan indeks unik `business_key`, plus `reverse(journal_id, reason, effective_date)`.
- `domain/receipts/service.py::record_receipt(..., value_date, idempotency_key)` yang dalam satu transaksi menulis kuitansi, alokasi, liabilitas kontrak, `tax_events`, dan outbox.
- `infra/outbox.py::claim(batch, lease_s)` dengan `find_one_and_update({status:"pending"}→{status:"processing", lease_until})` dan handler dicatat di `event_consumptions`.
- `infra/idempotency.py` sebagai dependency FastAPI untuk POST uang (respons tersimpan, 409 saat sedang diproses, 422 saat payload berbeda).

---

## 10. Strategi migrasi (aman untuk data produksi)

Prinsip: **amati dulu, perbaiki data, baru tegakkan.** Setiap langkah tulis didahului *dry-run* berupa laporan yang disetujui finance. Koreksi historis dibukukan sebagai jurnal koreksi di periode berjalan (rekomendasi K-11 putaran 1).

| Tahap | Isi | Gerbang keluar |
|---|---|---|
| **T0 — Fondasi (1–2 minggu)** | (1) Backup penuh + uji restore. (2) Ubah `mongod` → `--replSet rs0` (satu anggota dulu), `rs.initiate()`, `MONGO_URL …?replicaSet=rs0`. (3) Aktifkan auth + user aplikasi. (4) Log mongod ke stdout. (5) `mongodump --oplog`. (6) `SEED_DEMO_USERS=false` di produksi. (7) Tulis 5 ADR pertama (replica set, tenancy, reversal-only, tanggal bisnis, butir pajak) | Transaksi uji lulus di staging; restore PITR teruji |
| **T1 — Observasi (2–3 minggu)** | Generator katalog + model `*Doc` untuk ±15 koleksi inti (deals, units, contracts, ar_invoices, receipts, payments_out, ap_invoices, journal_entries, tax_records, events, counters, booking_fee_invoices, cash_vouchers, commissions, marketing_fees). Validator `moderate` + `warn`, **plus** job "validator bayangan" di aplikasi yang menulis pelanggaran ke `dq_findings` (karena log mongod mudah terlewat). Job DQ 6 dimensi. `/health` menampilkan indeks wajib yang absen | Peta pelanggaran per koleksi & jumlah; daftar duplikat per kunci unik calon |
| **T2 — Perbaikan data (2–4 minggu, per koleksi)** | Skrip bernomor sekali jalan (`migration_runs`), *dry-run* → persetujuan → tulis: dedupe nomor (K-03), `source_event` ganda → reversal (E-02), backfill `receipts.value_date` dari `payment_intakes.transfer_date` / `bank_transactions` / `created_at` WIB (tandai `value_date_source`), backfill `status/direction` kuitansi, normalisasi `journal_entries.date` + `period`, `tax_events` dari jurnal pajak, `version: 0` | Pelanggaran T1 = 0 untuk koleksi itu; rekonsiliasi GL↔subledger (termasuk 1-1300) hijau |
| **T3 — Penegakan bertahap** | Indeks unik parsial dibuat (startup **gagal readiness** bila absen); validator inti → `strict` + `error` (Mongo 7 belum punya `errorAndLog`); peran DB tanpa `remove`/`update` di `journal_entries`; purge dibatasi mode `setup`; impor/restore dikeluarkan dari koleksi buku/pajak/audit | Tidak ada error validator 2 minggu berturut-turut |
| **T4 — Refactor penulis (bertahap per agregat)** | Modul transisi + repository + transaksi + outbox transaksional + `Idempotency-Key`. **Dual-write** untuk pemecahan wadah: mis. `ar_items` (koleksi baru) ditulis bersamaan `ar_invoices.items` selama N minggu, job rekonsiliasi malam membandingkan, lalu pembaca dipindah, lalu tulisan lama dimatikan. Hal yang sama untuk `receipts` → `payments_out` (refund), `tax_records` → `tax_events` | CI "penulis tunggal" hijau; selisih dual-write = 0 selama periode uji |
| **T5 — Kematangan 4** | Audit lewat *change streams* ke koleksi append-only; hash berantai jurnal per org; arsip bulanan WORM ≥10 tahun; dashboard DQ | Audit eksternal/konsultan menerima jejak |

**Pengaman sepanjang migrasi:** feature flag per perubahan perilaku; snapshot sebelum tiap skrip tulis; skrip idempoten dengan kunci `migration_id`; laporan "sebelum/sesudah" per periode tertutup ke finance; tidak ada perubahan di periode yang sudah dilaporkan pajak tanpa keputusan tertulis.

**Urutan terhadap peta jalan putaran 1:** T0 adalah prasyarat P0-4 (indeks + transaksi), P1-2 (CAS), dan P2-1 (validator). P0-5/P0-6 sebaiknya langsung memakai model `tax_events`/`value_date` agar tidak membangun ulang dua kali.

---

## 11. Keputusan yang dibutuhkan (tambahan putaran 2)

| # | Pertanyaan | Pilihan (saran ★) |
|---|---|---|
| K-R1-1 | Model tenancy produksi? | ★ DB per developer (instance) sebagai model resmi; `org_id` tetap ada tetapi wajib & teruji · satu DB multi-org (`scoped(db, org)` wajib, P1-9 naik ke P0) |
| K-R1-2 | Pindah ke replica set? | ★ Ya: satu anggota dulu (transaksi), tiga anggota saat ≥2 developer aktif · tetap standalone (transaksi & audit stream tidak mungkin) |
| K-R1-3 | Sumber `value_date` kuitansi lama? | ★ Tanggal transfer dari bukti/mutasi bank bila ada, selain itu `created_at` WIB + penanda · semua = `created_at` |
| K-R1-4 | Kebijakan retensi & purge? | ★ Purge hanya sebelum go-live (mode `setup`); setelahnya arsip ≥10 tahun · purge tetap tersedia dengan snapshot wajib |
| K-R1-5 | Butir pajak & nomor faktur? | ★ Per penerimaan (`tax_events`), NSFP diisi dari Coretax; konfirmasi konsultan pajak · tetap per deal sebagai worksheet (dinyatakan non-resmi) |
| K-R1-6 | Aturan pembulatan resmi | ★ Half-up ke rupiah untuk semua turunan pajak/proporsi (konfirmasi konsultan) · biarkan banker's |
| K-R1-7 | Siapa pemegang hak veto struktural? | ★ Satu peran "penjaga data" (manusia atau konsultan) menyetujui ADR & perubahan skema inti · tetap pemilik saja |

---

## 12. Sumber

**MongoDB (resmi)**
- Transactions: https://www.mongodb.com/docs/manual/core/transactions/
- Convert a Standalone to a Replica Set: https://www.mongodb.com/docs/manual/tutorial/convert-standalone-to-replica-set/
- Retryable Writes: https://www.mongodb.com/docs/manual/core/retryable-writes/
- Change Streams: https://www.mongodb.com/docs/manual/changeStreams/
- Schema Validation: https://www.mongodb.com/docs/manual/core/schema-validation/
- Specify Validation Level: https://www.mongodb.com/docs/manual/core/schema-validation/specify-validation-level/
- Handle Invalid Documents: https://www.mongodb.com/docs/manual/core/schema-validation/handle-invalid-documents/
- `$jsonSchema`: https://www.mongodb.com/docs/manual/reference/operator/query/jsonSchema/
- Partial Indexes: https://www.mongodb.com/docs/manual/core/index-partial/
- Model Monetary Data: https://www.mongodb.com/docs/manual/tutorial/model-monetary-data/
- Write Concern: https://www.mongodb.com/docs/manual/reference/write-concern/
- mongodump: https://www.mongodb.com/docs/database-tools/mongodump/
- Collection-Level Access Control: https://www.mongodb.com/docs/manual/core/collection-level-access-control/

**Idempotensi, pola integrasi, konkurensi**
- IETF draft-ietf-httpapi-idempotency-key-header (draft-09, 2026-11-21): https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
- Stripe, Idempotent requests: https://docs.stripe.com/api/idempotent_requests
- Transactional Outbox: https://microservices.io/patterns/data/transactional-outbox.html
- Idempotent Consumer: https://microservices.io/patterns/communication-style/idempotent-consumer.html
- Fowler, Optimistic Offline Lock: https://martinfowler.com/eaaCatalog/optimisticOfflineLock.html
- Fowler, Event Sourcing: https://martinfowler.com/eaaDev/EventSourcing.html

**Buku besar**
- Modern Treasury, Enforcing Immutability in your Double-Entry Ledger: https://www.moderntreasury.com/journal/enforcing-immutability-in-your-double-entry-ledger
- Modern Treasury, How to Scale a Ledger (Part II): https://moderntreasury.com/journal/how-to-scale-a-ledger-part-ii
- ERPNext, Immutable Ledger: https://docs.frappe.io/erpnext/user/manual/en/immutable-ledger-in-erpnext
- Square, Books: an immutable double-entry accounting database service: https://developer.squareup.com/blog/books-an-immutable-double-entry-accounting-database-service/

**Pendapatan (PSAK 72 / IFRS 15)**
- IFRS 15: https://www.ifrs.org/issued-standards/list-of-standards/ifrs-15-revenue-from-contracts-with-customers/
- IFRIC agenda decision Mar 2018 (real estate contract): https://www.ifrs.org/content/dam/ifrs/supporting-implementation/agenda-decisions/2018/ifrs-15-revenue-recognition-in-a-real-estate-contract-mar-18.pdf
- Bisnis.com, PSAK 72 real estat (PwC): https://ekonomi.bisnis.com/read/20200113/47/1189647/psak-72-perusahaan-real-estat-jual-barang-atau-jasa-ini-kata-pwc
- KPMG India, revenue recognition in real estate: https://assets.kpmg.com/content/dam/kpmgsites/in/pdf/2025/09/chapter-1-revenue-recognition-in-realestate-companies.pdf.coredownload.pdf

**Pajak, retensi, data pribadi (Indonesia)**
- DDTC, dokumen pembukuan wajib disimpan 10 tahun (UU KUP Ps. 28(11)): https://news.ddtc.co.id/berita/nasional/1805429/alasan-dokumen-dasar-pembukuan-wajib-disimpan-selama-10-tahun
- DJP, Susunan Dalam Satu Naskah UU KUP s.t.d.t.d. UU HPP: https://www.pajak.go.id/sites/default/files/2021-11/SDSN%20UU%20KUP%20stdtd%20UU%20HPP.pdf
- UU 8/1997 Dokumen Perusahaan: https://peraturan.go.id/files/uu8-1997.pdf
- Hukumonline, jangka waktu penyimpanan dokumen perusahaan: https://www.hukumonline.com/klinik/a/jangka-waktu-penyimpanan-dokumen-perusahaan-lt646efc4036ca5
- DJP Coretaxpedia, Nomor Seri Faktur Pajak: https://pajak.go.id/id/coretaxpedia/nomor-seri-faktur-pajak
- DDTC, PER-11/PJ/2025 kode & nomor seri faktur: https://news.ddtc.co.id/berita/nasional/1811127/per-11pj2025-pertegas-ketentuan-kode-dan-nomor-seri-faktur-pajak
- IKPI, format NSFP 17 digit: https://ikpi.or.id/?p=17446
- DJP, Faktur pajak uang muka & pelunasan di Coretax (terindeks di pencarian; diakses 404 saat diperiksa): https://www.pajak.go.id/id/artikel/cara-membuat-faktur-pajak-uang-muka-dan-pelunasan-di-coretax-djp
- DDTC, pembayaran uang muka di faktur: https://news.ddtc.co.id/berita/nasional/1811513/ada-pembayaran-uang-muka-kolom-nama-barang-di-faktur-ada-penyesuaian
- DJP, PP 34/2016: https://pajak.go.id/id/peraturan/pajak-penghasilan-atas-penghasilan-dari-pengalihan-hak-atas-tanah-danatau-bangunan-dan
- Setkab, PP 34/2016: https://setkab.go.id/pp-no-342016-pph-pengalihanjual-beli-tanahbangunan-25-di-bawah-rp-60-juta-dikecualikan/
- DDTC, pajak atas pengalihan hak tanah/bangunan: https://news.ddtc.co.id/literasi/kelas-pajak/10211/pajak-atas-pengalihan-hak-atas-tanah-danatau-bangunan
- UU 27/2022 PDP: https://pasal.id/peraturan/uu/uu-no-27-tahun-2022 ; https://jdih.komdigi.go.id/produk_hukum/view/id/832/t/undangundang+nomor+27+tahun+2022

**Waktu dan mutu data**
- Jon Skeet, Storing UTC is not a silver bullet: https://codeblog.jonskeet.uk/2019/03/27/storing-utc-is-not-a-silver-bullet/
- ISO 8601: https://www.iso.org/iso-8601-date-and-time-format.html
- Python `zoneinfo`: https://docs.python.org/3/library/zoneinfo.html ; `decimal`: https://docs.python.org/3/library/decimal.html ; `round()` (pembulatan ke genap): https://docs.python.org/3/library/functions.html#round
- UK Government Data Quality Framework (dimensi DAMA): https://www.gov.uk/government/publications/the-government-data-quality-framework/the-government-data-quality-framework
- IBM, Data quality dimensions: https://ibm.com/docs/SSQNUZ_5.2.x/wsj/quality/dq-dimensions.html

---

## Lampiran A — Alat dan data mentah (baca-saja)

Semua di `/tmp/claude-0/-home-user-dadada/4c43c2dd-1aa7-553c-9e9f-59508645de56/scratchpad/audit-skema/round2/tools/`:
- `write_sites.py`: ekstraktor AST situs tulis (koleksi, operasi, kategori app/seed/test, asal dokumen model/dict, field, literal status). Keluaran: `sites.json` (1.245 situs; 920 aplikasi).
- `summ.py`: ringkasan (asal dokumen, penulis per koleksi, delete di koleksi keuangan).
- `cas.py`: proporsi update status yang ber-guard nilai asal (compare-and-set), field versi.
- `unique_colls.json`: koleksi ber-indeks unik (AST `create_index(unique=True)` + registri `indexes.py`/`ai/indexes.py`).
- `new_files.txt`: berkas backend yang ditambahkan setelah 2026-10-02 (untuk membandingkan kode baru vs lama).
- `reg_all.txt`: nama koleksi yang disebut di `docs/analysis/11_ENTITY_REGISTRY.md`.

Cara pakai: `python3 -I write_sites.py <repo>/backend sites.json`, lalu `python3 -I summ.py sites.json` dan `python3 -I cas.py <repo>/backend`.
