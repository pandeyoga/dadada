# Estora AI Tahap 2b–2e Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Briefing pagi & laporan mingguan, penjaga anggaran proyek, cek berkas pra-KPR dari foto (staf + WA ber-opt-in), dan analisis progres dari foto lapangan — semuanya default mati, memakai anggaran AI bersama.

**Architecture:** Angka dihitung kode (deterministik) memakai endpoint/mesin yang ada; Claude hanya menulis narasi atau membaca gambar (vision, keluaran JSON terstruktur). Job berkala mengikuti pola `scheduler_p*.py`. Perubahan data hanya lewat `ai_actions` (persetujuan manusia). Frontend menambah panel/dialog di halaman yang ada dan kartu di Pengaturan AI.

**Tech Stack:** FastAPI, Motor/MongoDB, `anthropic` 2.14.0, matplotlib/reportlab/openpyxl (via `ai.reports`), React 19 + Tailwind + shadcn/ui, Jest.

**Spec:** `docs/superpowers/specs/2026-11-29-estora-ai-tahap2b-e-design.md`. Kode dasar: `backend/ai/` (tahap 1 + 2a).

## Global Constraints
- Kunci pengaturan baru (di `ai/settings_defs.py`, tampil di `GET/PUT /api/ai/settings` tanpa awalan `ai.`): `briefing_enabled` False, `briefing_roles` `["owner","sales_manager","finance_manager","project_manager"]`, `weekly_report_enabled` False, `budget_guard_enabled` False, `budget_near_pct` 0.90, `budget_progress_lag_pct` 0.80, `budget_spike_factor` 3.0, `kpr_precheck_enabled` False, `kpr_required_docs` `{"karyawan": ["ktp","kk","npwp","slip_gaji","rekening_koran","sk_kerja"], "wiraswasta": ["ktp","kk","npwp","siup_nib","rekening_koran"]}`, `photo_progress_enabled` False, `photo_progress_daily_limit` 30, `photo_progress_gap_points` 15.
- Jadwal (WIB): penjaga anggaran 05.50 harian; briefing 06.40 harian; laporan mingguan Senin 07.10. Semua job: lewati bila fitur mati atau `budget_state == "stop"`; tangkap galat per job.
- Model: narasi briefing/anggaran `claude-opus-5-5` effort `low` tanpa alat; vision berkas/foto `claude-opus-5-5` effort `medium` dengan `output_format` JSON schema (kwarg `output_format` di `ClaudeLike.turn`). Simulasi: keluaran deterministik berlabel "Mode simulasi".
- Briefing per penerima memakai **token penerima** (`security.create_access_token(user_id, email, role, active_org_id)`) untuk semua GET; disimpan sebagai percakapan Copilot milik penerima + notifikasi `type: "ai_briefing"` dengan tautan `/ai?c=<conversation_id>`.
- Cek berkas: label tetap **"Pemeriksaan awal, bukan keputusan bank"**; NIK hanya 4 digit terakhir; WA hanya bila `consent.state(...).optins.documents` True, selain itu draf meminta izin via `consent.ask_optin(org_id, phone, "documents")`.
- Foto progres: usulan hanya untuk fase manual dengan selisih ≥ `photo_progress_gap_points`; aksi lewat `ai.actions.create_pending` → `POST /api/construction/phases/{id}/progress` (izin `construction.update`); fase `work_category` → saran tanpa aksi.
- Tidak ada penulisan ke `budget_items`/realisasi/`construction_phases` oleh kode AI selain eksekusi aksi yang disetujui.
- Batas berkas `.py` ≤ 800, `.js` ≤ 500; gate kepatuhan tepat **4** pelanggaran lama (`sed 's#^ROOT = "/app"#ROOT = "<root>"#' scripts/validate_compliance.py | python3 -`).
- Mode cepat (pemilik): hanya uji yang disebut; FakeClaude; `export MONGO_URL=mongodb://127.0.0.1:27017`, `AI_TEST_DB` unik per agen; `cd backend && python -m pytest tests_ai -q` hijau; `python3 scripts/verify_ai.py` PASS.
- Teks UI Bahasa Indonesia, tanpa emoji, kontras ≥ 4,5:1, `lucide-react`. Commit diakhiri `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` dan `Claude-Session: https://claude.ai/code/session_01WetgRXmuAJkoYLhyp3fN6g`.

## Review Focus
1. Penerima briefing tanpa izin keuangan → briefing tanpa angka keuangan (token penerima) — uji Task 1 `test_briefing_uses_recipient_token`.
2. Pelanggaran anggaran yang sama terdeteksi tiap hari → satu peringatan `open`, satu notifikasi — uji Task 1 `test_budget_rules_and_dedup`.
3. Pembeli belum opt-in mengirim foto KTP lewat WA → tidak diproses, draf minta izin — uji Task 2 `test_wa_document_requires_optin`.
4. Foto fase otomatis/selisih kecil → tidak ada kartu usulan; selisih ≥ 15 di fase manual → satu usulan `pending`, progres tidak berubah sebelum disetujui — uji Task 3 `test_photo_proposal_rules`.
5. Anggaran AI `stop` → semua job & analisis berhenti tanpa panggilan Claude — uji Task 1 `test_jobs_respect_off_and_budget_stop`.

---

### Task 1: Briefing pagi, laporan mingguan, penjaga anggaran (backend)

**Files:**
- Create: `backend/ai/briefing.py`, `backend/ai/budget_guard.py`, `backend/scheduler_ai.py`, `backend/routers/ai_ops_router.py`, `backend/tests_ai/test_briefing_budget.py`
- Modify: `backend/ai/settings_defs.py` (kunci 2b/2c), scheduler registration (ikuti cara `scheduler_p*.py` didaftarkan di `engine.py`/`server.py`), `backend/ai/tools/catalog.py` (alat `peringatan_anggaran`), `backend/ai/indexes.py`, `backend/server.py`

**Interfaces:**
- Produces: `briefing.collect_facts(user: dict) -> dict` (bagian: `penjualan`, `penagihan`, `komplain`, `proyek`, `anggaran`; bagian yang 403 untuk token penerima dihilangkan), `briefing.run_for_user(user: dict, *, kind: "pagi"|"mingguan") -> {"conversation_id": str}`, `briefing.daily_tick() -> int`, `briefing.weekly_tick() -> int`; `budget_guard.scan_project(org_id, project_id) -> list[dict]`, `budget_guard.daily_tick() -> int`. Koleksi `ai_budget_alerts` (lihat spek §2c). Endpoint: `POST /api/ai/briefing/run-now` `{kind}` (`ai_copilot.use`, untuk pengguna sendiri) → `{"data":{"conversation_id"}}`; `GET /api/ai/budget-alerts?project_id=&status=` → `{"data":[{id, project_id, project_name, item_id, item_name, category, rule: "over_rab"|"near_exhausted"|"spike"|"category_over", severity: "tinggi"|"sedang", numbers: {rab, realisasi, pct, progress_pct?, last7?, weekly_avg?}, explanation, suggestion, status, created_at}]}` (izin baca anggaran yang ada); `POST /api/ai/budget-alerts/{id}/ack|resolve` (izin ubah anggaran yang ada).
- [ ] **Step 1: Uji:** `test_briefing_uses_recipient_token` (pengguna `sales_manager` tanpa izin keuangan → fakta tanpa `penagihan`), `test_briefing_stored_as_conversation_and_notified` (percakapan milik penerima + notifikasi bertautan `/ai?c=`; teks Claude dari FakeClaude, fakta tersimpan di pesan), `test_budget_rules_and_dedup` (fixture item: lewat RAB, 92% dengan progres 50%, lonjakan, kategori >100% → 4 peringatan; jalankan dua kali → tetap 4, notifikasi tidak bertambah), `test_jobs_respect_off_and_budget_stop` (fitur mati / budget `stop` → 0 panggilan Claude, 0 dokumen).
- [ ] **Step 2: Implementasi.** **Step 3:** suite hijau, `verify_ai` PASS, gate 4. **Step 4: Commit** `feat(ai): briefing pagi, laporan mingguan, penjaga anggaran`.

### Task 2: Cek berkas pra-KPR (staf + WhatsApp ber-opt-in) (backend)

**Files:**
- Create: `backend/ai/kpr_precheck.py`, `backend/routers/ai_kpr_router.py`, `backend/tests_ai/test_kpr_precheck.py`
- Modify: `backend/ai/settings_defs.py` (kunci 2d), `backend/ai/wa_agent.py` (pesan media gambar/dokumen → precheck bila opt-in, selain itu draf minta izin), `backend/routers/ai_inbox_router.py` (tampilan percakapan menambah `kpr_precheck` dan `documents_optin`), `backend/ai/simulated.py` (keluaran precheck deterministik), `backend/server.py`

**Interfaces:**
- Produces: `kpr_precheck.run(*, org_id, files: list[dict{file_id, content_type, data|storage}], profile: "karyawan"|"wiraswasta", lead_id=None, customer_id=None, source: "staff"|"wa", actor: str) -> dict` → dokumen `ai_kpr_prechecks` `{id, status: "lengkap"|"kurang", documents: [{file_id, jenis, label, terbaca, nama, periode, berlaku, masalah: [str]}], missing: [label], name_mismatch: bool, note: "Pemeriksaan awal, bukan keputusan bank", mode, lead_id, customer_id, source, created_at}` (NIK & nomor rekening dimasker sebelum disimpan). Endpoint: `POST /api/ai/kpr-precheck` multipart (`files[]` ≤ 10, total ≤ 8 MB, `lead_id`|`customer_id`, `profile`) → `{"data": <precheck>}`; `GET /api/ai/kpr-precheck?lead_id=|customer_id=` → `{"data":[...]}` (terbaru dulu). Izin: `ai_copilot.use` + akses lihat lead/pelanggan itu (pakai pemeriksaan yang ada).
- [ ] **Step 1: Uji:** `test_precheck_masks_nik_and_label` (FakeClaude mengembalikan NIK 16 digit → tersimpan `************1234`; `note` tepat), `test_precheck_missing_docs` (profil karyawan dengan KTP+KK saja → `kurang`, `missing` berisi NPWP/slip gaji/rekening koran/SK kerja), `test_wa_document_requires_optin` (gambar dari kontak tanpa opt-in → tidak ada `ai_kpr_prechecks`, draf berisi permintaan izin + `pending_optin == "documents"`; setelah YA dan gambar lagi → precheck dibuat).
- [ ] **Step 2: Implementasi.** **Step 3:** suite hijau, `verify_ai` PASS, gate 4. **Step 4: Commit** `feat(ai): cek berkas pra-KPR dari foto (staf & WA ber-izin)`.

### Task 3: Analisis progres dari foto lapangan (backend)

**Files:**
- Create: `backend/ai/photo_progress.py`, `backend/routers/ai_photo_router.py`, `backend/tests_ai/test_photo_progress.py`
- Modify: `backend/ai/settings_defs.py` (kunci 2e), `backend/ai/tools/catalog.py` (alat `analisis_foto_progres(log_id)`), `backend/ai/simulated.py` (keluaran deterministik), job harian di `backend/scheduler_ai.py` **bila sudah ada** (dibuat Task 1; bila belum, buat `backend/scheduler_ai_photo.py`), `backend/server.py`

**Interfaces:**
- Produces: `photo_progress.analyze(*, org_id, project_id, phase_id, photo_b64: str, log_id=None, unit_id=None, actor: str, user: dict|None) -> dict` → `ai_photo_insights` `{id, project_id, phase_id, unit_id, log_id, stage_seen, progress_range: [lo, hi], recorded_progress, items_seen: [str], issues: [{type: "mutu"|"k3", text}], suggestion, action_id: str|None, mode, created_at}`; usulan dibuat via `ai.actions.create_pending(... resource="construction", permission="update", method="POST", path=f"/api/construction/phases/{phase_id}/progress", json={"progress": mid, "note": ..., "photo": None})` hanya bila fase manual & `|mid - recorded| ≥ gap`. `photo_progress.daily_tick() -> int` (log berfoto baru, maks `photo_progress_daily_limit`). Endpoint: `POST /api/ai/photo-progress/analyze` `{log_id}` → `{"data": <insight>}`; `GET /api/ai/photo-progress?project_id=&phase_id=` → `{"data":[...]}` (izin lihat konstruksi yang ada). Persetujuan memakai `/api/ai/actions/{id}/approve|reject` tahap 1.
- [ ] **Step 1: Uji:** `test_photo_proposal_rules` (fase manual progres 20, perkiraan 45–55 → satu aksi `pending`, `construction_phases.progress` tetap 20; fase `work_category` → tanpa aksi; selisih < 15 → tanpa aksi), `test_photo_daily_limit` (limit 2, 3 log berfoto → 2 dianalisis).
- [ ] **Step 2: Implementasi.** **Step 3:** suite hijau, `verify_ai` PASS, gate 4. **Step 4: Commit** `feat(ai): analisis progres dari foto lapangan dengan usulan`.

### Task 4: Frontend (pengaturan, panel anggaran, dialog cek berkas, panel foto, tautan briefing)

**Files:**
- Create: `frontend/src/components/ai/ops/` (`BudgetAlertsPanel.js`, `KprPrecheckDialog.js`, `KprPrecheckResult.js`, `PhotoInsightPanel.js`, `opsApi.js`), `frontend/src/components/ai/settings/AiOpsSettingsCard.js`, tes Jest `frontend/src/components/ai/ops/__tests__/*.test.js`
- Modify: halaman anggaran proyek (temukan halaman yang memanggil `/api/budget/...`) untuk `BudgetAlertsPanel`; `frontend/src/pages/LeadProfilePage.js` dan `CustomerProfilePage.js` (tombol "Cek berkas KPR (AI)"); `frontend/src/pages/ConstructionPage.js` (panel "Analisis AI" pada log berfoto); `frontend/src/components/ai/inbox/AiInsightsPanel.js` (hasil precheck + status izin dokumen); `frontend/src/pages/AiSettingsPage.js` (kartu); `frontend/src/pages/AiCopilotPage.js` (buka percakapan dari `?c=`)

**Interfaces:**
- Consumes: endpoint Task 1–3 (Produces), `/api/ai/actions/{id}/approve|reject`, `/api/ai/settings`.
- Produces: panel peringatan (badge keparahan, angka, penjelasan, saran, tombol "Tandai ditangani"/"Selesai"); dialog unggah berkas (pilih profil karyawan/wiraswasta, ≤ 10 berkas, ≤ 8 MB) + hasil (status, tabel dokumen, daftar kurang, label "Pemeriksaan awal, bukan keputusan bank"); panel foto (tahap terlihat, rentang %, progres tercatat, temuan mutu/K3, tombol Setujui/Tolak usulan bila `action_id`); kartu Pengaturan untuk semua kunci Global Constraints; banner "Mode simulasi" bila tidak live.
- [ ] **Step 1: Uji Jest (hanya ini):** `BudgetAlertsPanel` memanggil ack sekali; `KprPrecheckResult` selalu menampilkan label tetap dan daftar kurang; `PhotoInsightPanel` menampilkan Setujui/Tolak hanya bila `action_id`; `AiCopilotPage` membuka percakapan dari `?c=`.
- [ ] **Step 2: Implementasi.** **Step 3:** Jest `src/components/ai` + build. **Step 4: Commit** `feat(ai): panel anggaran, cek berkas KPR, analisis foto, pengaturan operasi AI`.

### Task 5: Gate, panduan, tangkapan layar

**Files:** Modify `scripts/verify_ai.py`, `docs/ai/README.md`; add `docs/ai/screens/09-briefing-pagi.png`, `10-peringatan-anggaran.png`, `11-cek-berkas-kpr.png`, `12-analisis-foto.png`, `13-pengaturan-operasi.png`.

**Interfaces:**
- Produces: invarian baru `verify_ai.py`: (9) tidak ada `ai_kpr_prechecks` bersumber `wa` dari kontak tanpa opt-in `documents`; (10) `construction_phases`/`budget_items` tidak berubah oleh AI tanpa `ai_actions` executed; (11) percakapan briefing hanya dimiliki penerimanya dan faktanya tidak memuat bagian yang 403 bagi penerima.
- [ ] **Step 1:** invarian + bukti bisa GAGAL lalu PASS. **Step 2:** panduan (setiap fitur: apa, kapan jalan, cara menyalakan, biaya, batasan). **Step 3:** tangkapan layar Playwright 1440×900 @2x mode simulasi. **Step 4:** suite, `verify_ai`, gate 4, Jest, build. **Step 5: Commit** `docs(ai): gate & panduan operasi AI, tangkapan layar`.
