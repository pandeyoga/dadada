# Gap: Biaya per pertanyaan Copilot staf — Rencana perbaikan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** GAP tercatat 29 Nov 2026. **Task 1–4 selesai 12 Des 2026** (commit 7b4e7ad..ae6f325 di branch `claude/gifted-planck-e3eoi2`; tests_ai 136 lulus, `scripts/verify_ai.py` lulus). **Task 5:** skrip `scripts/ai_cost_bench.py` dan `docs/ai/benchmark-biaya.md` siap (13 Des 2026; cek `--simulasi` lulus di `7b4e7ad^` dan HEAD). **Run live belum** — butuh `ANTHROPIC_API_KEY`; target ≤ Rp1.500/pertanyaan belum terbukti. Pertanyaan terbuka `serahkan_ke_cs` di bawah masih menunggu keputusan pemilik.

**Goal:** Menurunkan biaya rata-rata satu pertanyaan Copilot staf dari ±Rp2.900 (uji live) ke ≤ Rp1.500 tanpa menurunkan ketepatan jawaban, dan membuat biaya per pertanyaan bisa diukur.

**Temuan uji live (29 Nov 2026, Opus 5.5, effort Copilot `high`):** 6 pertanyaan Copilot ≈ Rp17.600 (rata-rata ±Rp2.900). Yang mahal adalah pertanyaan dengan banyak langkah alat:
- "Catat catatan … pada lead dengan skor tertinggi" → 8 langkah (7× `cari_lead` + usulan) — termahal; tidak ada alat "lead teratas menurut skor".
- "Berapa jumlah lead per tahap?" → 7 langkah (`funnel_penjualan` + `cari_endpoint` + 5× `api_get`) — `funnel_penjualan` belum cukup lengkap sehingga AI mencari sendiri.
- "Buat laporan funnel" → 1 langkah tetapi keluaran panjang.
- Pertanyaan lanjutan tanpa alat ≈ murah (2 detik).
Biaya terbesar = token berpikir + keluaran Opus (USD 20/MTok); input sistem + alat sebagian besar sudah ter-cache. Per-pertanyaan tidak tercatat (hanya total per model/kanal).

**Architecture:** Ukur dulu (biaya per giliran disimpan & ditampilkan), lalu kurangi langkah (alat yang langsung menjawab pertanyaan umum + batas langkah + putaran akhir tanpa alat), lalu turunkan effort bawaan Copilot ke `medium`. Diverifikasi dengan benchmark live 10 pertanyaan tetap.

**Tech Stack:** `backend/ai/` (agent, budget, tools), FastAPI, React (`frontend/src/components/ai/`), `anthropic` 2.14.0.

**Spec:** `docs/superpowers/specs/2026-11-28-estora-ai-agent-cs-crm-design.md` (§6 batasan) + catatan uji live di `docs/ai/README.md` ("Catatan teknis: alat strict").

## Global Constraints
- Tidak mengubah aturan keamanan: fakta hanya dari alat, aksi tulis lewat kartu persetujuan, RBAC token pengguna.
- `tool_choice` paksa (`any`/`tool`) tidak didukung Opus 5.5 — putaran akhir memakai `tool_choice: {"type": "none"}` (bukan memaksa alat).
- Batas API alat `strict` (maks 20 alat, 24 parameter opsional, grammar) tetap dihormati (`registry.STRICT_KINDS`).
- Riwayat aman *preserved thinking* tidak boleh rusak: system + tools tetap selama satu giliran; mengurangi alat di putaran akhir = memakai `tool_choice: none`, **bukan** membuang alat dari `tools`.
- Target: rata-rata ≤ Rp1.500/pertanyaan Copilot, tidak ada pertanyaan benchmark > Rp3.000, jawaban benchmark tetap benar (angka sama dengan data).

## Review Focus
1. Pertanyaan yang memang butuh banyak data (laporan lintas modul) terpotong batas langkah → AI harus memberi jawaban sebagian + menyebut apa yang belum dibaca, bukan diam/galat — uji Task 3.
2. Alat baru `lead_teratas` dipakai staf sales `view_own` → hanya lead miliknya — uji Task 2.
3. Effort `medium` membuat jawaban analitis dangkal → benchmark membandingkan kualitas, pemilik bisa menaikkan kembali di Pengaturan — Task 4/5.
4. Biaya per giliran salah hitung saat ada fallback model / riset web → memakai tarif yang sama dengan `budget.cost_usd` — uji Task 1.
5. `tool_choice: none` di putaran akhir mengubah prefiks? Tidak — `tool_choice` di luar bagian yang dibandingkan; diverifikasi di benchmark live dengan mode binding `error`.

---

### Task 1: Ukur biaya per giliran
**Files:** Modify `backend/ai/agent.py`, `backend/ai/budget.py`, `backend/routers/ai_router.py`, `frontend/src/components/ai/AiMessage.js`; Test `backend/tests_ai/test_cost_per_turn.py`
- Produces: setiap giliran menyimpan `usage_summary` di pesan asisten `{calls, input_tokens, output_tokens, cache_read_tokens, web_searches, cost_idr}` (jumlah dari semua panggilan dalam giliran); event `done.usage` membawa ringkasan yang sama; `GET /api/ai/usage?detail=turns&limit=50` (ai_settings.manage) → daftar giliran termahal; di UI Copilot, admin melihat "≈ RpX" kecil di bawah jawaban.
- [ ] Uji: dua panggilan FakeClaude dalam satu giliran → `cost_idr` = jumlah keduanya sesuai `budget.cost_usd`; fallback model memakai tarif model yang menjawab.
- [ ] Implementasi · suite hijau · commit `feat(ai): biaya per giliran Copilot`.

### Task 2: Alat yang langsung menjawab pertanyaan umum
**Files:** Modify `backend/ai/tools/read_tools.py` (atau berkas baru `backend/ai/tools/summary_tools.py` bila > 800 baris), `backend/ai/prompts.py`; Test `backend/tests_ai/test_summary_tools.py`
- Produces: `lead_teratas(urut: "skor"|"terbaru"|"nilai", tahap?: str, sumber?: str, batas: int ≤ 20)`; `funnel_penjualan` diperkaya (jumlah per tahap + konversi antartahap + periode); `ringkasan_stok(proyek_id?)` (unit per status & tipe). Deskripsi alat & prompt sistem: "pakai alat ringkas ini dulu; `api_get` hanya bila tidak ada alat khusus".
- [ ] Uji: sales `view_own` → `lead_teratas` hanya lead miliknya; urutan skor benar; `funnel_penjualan` cocok dengan endpoint funnel yang ada.
- [ ] Implementasi · suite hijau · commit `feat(ai): alat ringkas lead teratas, funnel, stok`.

### Task 3: Batas langkah per pertanyaan + putaran akhir tanpa alat
**Files:** Modify `backend/ai/agent.py`, `backend/ai/settings_defs.py`, `backend/ai/config.py`; Test tambah ke `backend/tests_ai/test_agent.py`
- Produces: pengaturan `ai.copilot_max_tool_rounds` (default 6, rentang 2–12; WA/portal tetap memakai batasnya sendiri). Saat batas tercapai, satu panggilan terakhir dengan `tool_choice: {"type": "none"}` + pesan sistem singkat "jawab dengan data yang sudah ada, sebutkan yang belum terbaca".
- [ ] Uji: FakeClaude yang terus meminta alat → berhenti di 6 putaran, panggilan ke-7 membawa `tool_choice none`, event `done` (bukan `error`); `tools` di panggilan terakhir identik dengan panggilan sebelumnya.
- [ ] Implementasi · suite hijau · commit `feat(ai): batas langkah Copilot dengan jawaban akhir`.

### Task 4: Effort bawaan Copilot `medium`
**Files:** Modify `backend/ai/settings_defs.py` (default `ai.effort_copilot` = `medium`), `docs/ai/README.md` (kapan menaikkan ke `high`)
- [ ] Ubah default (nilai yang sudah disimpan pengguna tidak ditimpa) · commit `chore(ai): effort Copilot bawaan medium`.

### Task 5: Benchmark biaya live
**Files:** Create `scripts/ai_cost_bench.py`, `docs/ai/benchmark-biaya.md`
- Produces: skrip in-process (pola `backend/tests_ai/conftest.py`) yang menjalankan 10 pertanyaan tetap (6 pertanyaan uji live di atas + 4 pertanyaan analitis) dengan kunci dari env `ANTHROPIC_API_KEY` (tidak pernah dicetak/disimpan), mode binding *preserved thinking* `error`, lalu mencetak tabel: pertanyaan · langkah · detik · Rp · jawaban (ringkas). Sebelum/sesudah Task 1–4.
- [ ] Jalankan sebelum & sesudah; target di Global Constraints tercapai; simpan tabel di `docs/ai/benchmark-biaya.md` · commit `docs(ai): benchmark biaya Copilot`.
- Butuh kunci API: pemilik memasang `ANTHROPIC_API_KEY` di lingkungan uji, atau benchmark dijalankan di server Estora.

## Pertanyaan terbuka untuk pemilik (dari uji live)
- Agen portal sempat membuat tiket CS sendiri (alat `serahkan_ke_cs`) saat progres rumah terlambat, tanpa diminta pembeli. Pilihan: biarkan proaktif, atau batasi alat itu hanya dipakai bila pembeli meminta / AI tidak bisa menjawab. Bila dibatasi: ubah deskripsi alat + prompt `buyer_cs`, tambah satu uji.
  - **Diputuskan 12 Des 2026:** pemilik menjawab "ya". Jawaban ini dibaca sebagai: perilaku sekarang dipertahankan, agen boleh membuat tiket proaktif. Kode tidak diubah.
