# SIPRO — Property Development OS (lanjutan)

## Problem Statement (dari user)
Melanjutkan development dari repo https://github.com/pandeyoga/dadada. Tiga hal:
1. BUG hak akses/role: user biasa (mis. Site Engineer) yang sudah diberi akses tetap tidak
   melihat tombol "Mulai kerjakan"/"Ajukan hasil + bukti" pada jadwal pembangunan unit,
   sementara Admin melihatnya.
2. Hak akses per-halaman lebih detail: khusus RAB/BoQ, ada peran yang hanya boleh melihat
   sebagian bagian (mis. hanya "Umum", atau "Fasum/Fasos" saja, atau beberapa).
3. UI konfigurasi hak akses lebih ramah: pilih SATU peran lalu atur peran itu saja dengan
   grouping per modul + toggle (bukan matriks besar). Backward-compatible dengan data
   produksi hak akses yang sudah ada.

## Arsitektur
- Backend FastAPI (router modular), MongoDB (Motor). RBAC matrix di `rbac.py` +
  `rbac_matrix.py` (DEFAULT_PERMISSIONS) + peran kustom (koleksi `roles`).
- Frontend React + Tailwind + shadcn/ui. Auth JWT (Bearer); `AuthContext.can()` membaca
  izin efektif dari `/auth/me`.
- Preview env: `SEED_DEMO_USERS=true`, `JWT_SECRET`, `SUPERADMIN_*` di backend/.env.

## User Personas
Super Admin/Owner (akses penuh), Sales/Manager/Marketing, Finance/Finance Manager,
Project Manager (verifikator), Site Engineer (pelaksana), + peran kustom.

## Core Requirements (statis)
- Hint UI harus = penegakan backend (`require_permission`).
- RBAC dapat dikonfigurasi admin & mendukung peran kustom.
- Backward compatible dengan data produksi.

## Implemented (2026-06)
- FIX tombol build: `build_router._can()` async & diturunkan dari matriks RBAC
  (`rbac.can`): submit=construction:update, verify=construction:approve,
  configure=construction:create. `BuildItemCard.canWork` mengizinkan item yang BELUM
  ditugaskan (mine || !assigned_to || verify) + hint saat item milik orang lain.
- FITUR akses BAGIAN RAB granular: `backend/rab_sections.py` (key `rab_section_access`,
  bagian: unit/fasum/umum/summary). Default tanpa entri = semua bagian (backward compatible).
  Ditegakkan di `boq_router.list_items` (scope), `rab_router` (templates=unit, summary),
  disurface ke `/auth/me` (`rab_sections`). Frontend `BoQPage` menyembunyikan sub-tab.
  Endpoint admin: GET/PUT `/api/admin/rab-sections`.
- FITUR UI per-peran: `RolePermissionEditor.js` + mode "Per Peran"/"Matriks" di
  `AdminPermissions.js`. Pilih 1 peran → toggle aksi per modul + kartu akses bagian RAB.
  Matriks lama tetap tersedia. Satu tombol Simpan menyimpan matriks + akses RAB.
- Diverifikasi testing agent: 11/11 backend PASS, frontend PASS.

## Backlog / P1-P2
- P2: Sub-akses granular untuk halaman lain (di luar RAB) bila diminta.
- P2: Preset akses bagian RAB (template cepat) & bulk apply antar-peran.
- P2: Ringkasan akses bagian RAB di layar Profil pengguna.

## Test Credentials
Lihat `/app/memory/test_credentials.md`.

## Next Tasks
- Menunggu review user atas 3 perubahan; lanjut per feedback.


## 2026-06 — Impor Leads via Excel (bug fix)
- Template migrasi master kini punya sheet **Leads** (kunci: No. HP) → handler `h_leads` (stage acquisition, auto-assign sales, skor, HP +62, upsert per HP).
- Impor mentah "Semua Data" (sheet `leads`, id kosong) kini mengisi default lead (`_lead_defaults` di data_mgmt_full_session.py).
- `BACKUP_DIR` ditambahkan ke backend/.env (preview). Di VPS sudah diset lewat docker-compose.
- Diverifikasi testing agent: 7/7 pytest lulus (/app/test_reports/iteration_42.json).

## 2026-06 — Impor Leads langsung di halaman Leads
- Tombol **Impor Excel** (/leads, izin leads:create) → dialog unduh template, unggah .xlsx/.csv, pratinjau dry-run (Baris/Baru/Diperbarui/Error), commit.
- Endpoint: `GET /api/leads/import-template.xlsx`, `POST /api/leads/import-file` (multipart, dry_run). Sales cakupan-sendiri → lead ditugaskan ke dirinya.
- Menerima template Leads, CSV (Nama;No. HP), dan sheet `leads` dari ekspor Semua Data.
- Diverifikasi testing agent (iteration_43): backend 8/8 + UI superadmin & sales lulus.

## 2026-10-01 — Pemulihan dari branch `recovery/vps-2026-10-01`
- Repo pandeyoga/dadada (branch `recovery/vps-2026-10-01`; tidak ada branch bernama `recovery` saja) di-clone ke /app.
- Deps backend (tanpa pin emergentintegrations 0.2.0 yang bentrok; 0.2.2 sudah terpasang) + yarn terpasang.
- backend/.env: JWT_SECRET, SUPERADMIN_*, SEED_DEMO_USERS=true, DEFAULT_ORG_ID=org-sipro, PORTAL_MASTER_OTP=<PORTAL_MASTER_OTP dari env>, STORAGE_PROVIDER=mongo, BACKUP_DIR.
- Smoke test iteration_44: backend 18/18, frontend semua halaman inti + 2 dashboard peran LULUS.
- Backlog terbuka (dari plan.md §11 dan PRD): pulihkan tes lama yang bergantung pada data seed lama; tes WA di-skip bila kredensial Meta kosong; audit GL/BI non-lead/portal pembeli; ringkasan notifikasi harian (email/WA); amandemen komponen biaya manual dari UI; impor leads: deteksi duplikat pelanggan, kolom tahap, riwayat impor.

## 2026-10-01 — Edit Kontak (semua jenis)
- Lead: tombol "Edit kontak" di profil lead → `EditLeadDialog` (PUT /api/leads/{id}, leads:update); nama ikut disinkronkan ke `conversations.contact_name`.
- Customer: tombol "Edit kontak" di profil customer → `AddCustomerDialog` mode edit (PUT /api/customers/{id}, customers:update).
- Kontak WA (/wa-capture): ikon pensil per baris → `EditWaContactDialog`; endpoint baru PUT /api/wa/contacts/{cid} (leads:update): nama, HP (validasi +62, 409 duplikat, cocok ulang lead/customer), email, pesan pertama, catatan, opt-out; sinkron ke percakapan.
- Inbox: ikon pensil di header percakapan → `EditConvContactDialog`; endpoint baru PUT /api/inbox/{conv_id}/contact (leads:update) nama + HP, sinkron ke wa_contacts.
- Mitra sudah punya edit sebelumnya (PartnerFormDialog).
- Teruji iteration_45: backend 10/10, frontend semua alur lulus.

## 2026-10-01 — Visibilitas Pengajuan Keuangan
- `fund_request_router._sees_all` = izin `fund_request:approve`. Pemohon (tanpa approve) hanya melihat pengajuannya sendiri (list, summary, detail); approver (finance, finance_manager, owner, super_admin) melihat semua.
- Matriks bawaan: sales_manager & project_manager `fund_request` view_all → view_own.
- Respons list menambah `scope: all|own`; UI menampilkan lencana `fund-requests-scope`.
- Diverifikasi curl: sales/pm hanya miliknya, manager/site 0, finance/owner/superadmin semua.

## 2026-10-01 — Bukti Bayar Pengajuan
- Dialog Cairkan: unggah foto/PDF bukti pembayaran WAJIB (UI); `proof_ids` → `payment_proofs` di dokumen pengajuan.
- POST /api/fund-requests/{id}/payment-proof (fund_request:approve) menambah bukti untuk pengajuan yang sudah dicairkan (riwayat `proof_added`).
- Detail sheet: `PaymentProofSection` (thumbnail, dilihat pemohon; approver bisa menambah). Daftar: "Lihat bukti bayar (n)".
- Fix: `_files` kini mengembalikan `filename` (dari `original_filename`) — nama lampiran sebelumnya kosong.
- Teruji iteration_46: backend + UI 100%.

## 2026-10-02 — Pindah domain estora.id + multi-instance VPS
- `deploy/compose.instance.yml` (mongo+backend+frontend per instance, alias `<inst>-backend/-frontend` di jaringan `sipro_edge`), `deploy/edge/` (Caddy bersama, Caddyfile dibangkitkan dari `deploy/instances/*.env`, volume sertifikat lama `sipro_caddy_data` dipakai ulang).
- `deploy/lib.sh` (fungsi bersama), `migrate_estora.sh` (backup + hitung dokumen → cutover → verifikasi → rollback otomatis; `rollback` manual), `add_instance.sh` (instance baru, `--empty`), `update.sh` (build sekali, update semua instance; mode lama tetap didukung), `backup.sh` (per instance), `install_vps.sh` (instalasi baru multi-instance).
- hl5.portalsipro.com → 308 ke hl5.estora.id; `/api/webhooks/*` domain lama tetap diproksikan.
- Backend: env `START_EMPTY=true` → saat DB pertama kali di-seed, data operasional demo dihapus (purge semua grup); tidak berlaku untuk DB berisi.
- Frontend: `BACKEND_URL` fallback `window.location.origin` → satu image frontend untuk semua domain.
- Panduan: `docs/DOMAIN_ESTORA.md` (DNS A record, langkah, rollback). Simulasi skrip dengan docker tiruan: migrasi, ulang (idempoten), update, backup, rollback, guard data berkurang → semua sesuai.

## 2026-10-02 — Rebrand Estora + Super Admin baru
- Semua teks merek yang terlihat pengguna SIPRO → Estora (judul tab, manifest PWA, login, sidebar, topbar, portal pembeli, nama file ekspor/template, PDF/WA/OTP/notifikasi, API title). Kode internal/testId/logger tidak diubah.
- Super Admin bawaan: email superadmin@estora.id, **tanpa sandi bawaan** (sejak perbaikan keamanan P0). `SUPERADMIN_PASSWORD` hanya dipakai untuk membuat akun super admin di DB kosong dan tidak pernah me-reset akun yang sudah ada; reset sandi lewat CLI `python manage_security.py set-password --email E` (sandi dibaca dari stdin). `ensure_superadmin` me-rename akun super admin lama (SUPERADMIN_RENAME_FROM, default superadmin@sipro.co.id) → id & riwayat tetap.
- VPS: `deploy/set_superadmin.sh` (semua instance, backup env, recreate backend, set-password lewat CLI; sandi diminta tanpa tampil, tanpa nilai bawaan). `add_instance.sh` default superadmin@estora.id dengan sandi acak di env instance (tidak dicetak), org "Estora".
- Fix lib.sh `envget` tidak lagi menghentikan skrip saat kunci env tidak ada (set -e + pipefail).

## 2026-11-28 — Estora AI Tahap 1 (Agen CS + CRM, Claude)
- Paket `backend/ai/`: klien Claude (live/simulasi/palsu untuk uji), anggaran (peringatan 80%, berhenti 100%), registri alat (baca + usulan tulis), putaran agen dengan SSE, `ai_actions` (kartu persetujuan, dieksekusi dengan token penyetuju, tercatat di audit), laporan PDF/XLSX, peran layanan `ai_agent`.
- API `/api/ai/*` (Copilot, aksi, artefak, pengaturan, kunci API terenkripsi, tes koneksi, penggunaan, kanal). RBAC baru: `ai_copilot.use`, `ai_inbox.use`, `ai_settings.manage`.
- WhatsApp: adapter Coexistence (echo pesan HP) dan gateway tidak resmi (tanpa balasan otomatis AI, tanpa broadcast, batas 20/jam, hanya kontak opt-in, tombol matikan). Agen penjualan WA: draf/otomatis/mati per kategori, kategori terkunci ke sales, syarat otomatis akurasi 95%/50 sampel/30 hari, sampel 10%, turun otomatis ke draf.
- Verifikasi identitas pembeli: nomor terdaftar + 4 digit terakhir NIK, 3 salah = kunci 24 jam + CS diberi tahu, berlaku 30 hari. Persetujuan UU PDP: pemberitahuan + STOP/manusia, opt-in YA untuk kanal tidak resmi dan berkas. Bukan klaim kepatuhan; konsultasi hukum dan DPIA disarankan.
- Frontend: `/ai` (Copilot), `/ai/settings`, label/draf/ringkasan AI di Inbox. Ledger pintu `/ai` ditambah (anggaran pintu 32).
- Panduan admin: `docs/ai/README.md`. Uji: `backend/tests_ai/README.md`; gate `scripts/verify_ai.py`.
