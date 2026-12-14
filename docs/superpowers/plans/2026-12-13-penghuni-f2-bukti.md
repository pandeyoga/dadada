# Bukti F2 (identitas dan rumah tangga)

Rencana: `docs/superpowers/plans/2026-12-13-penghuni-f2-identitas.md` (Task 16). Spec §12.3, baris F2:
"BAST → rumah tangga lewat `estate_scopes` (termasuk BAST lama lewat rekonsiliasi, tanpa undangan otomatis;
batch undangan); hook BAST legacy tanpa transaksi dan tanpa galat; login OTP/kode staf hanya untuk identitas
yang ada; *step-up* dengan kode staf + notifikasi pemilik; refresh berputar + deteksi pakai ulang; lintas
tenant/BOLA semua rute; pembatalan BAST → `suspended`". Kriteria keluar §13: warga diundang, login, melihat
rumah tangga dan anggota.

## Tabel bukti

| Bukti §12.3 F2 | Uji |
|---|---|
| BAST → rumah tangga lewat `estate_scopes` | `backend/tests_estate/test_handover_households.py::test_live_bast_creates_household_and_owner_invite` |
| BAST lama lewat rekonsiliasi, tanpa undangan otomatis | `backend/tests_estate/test_handover_households.py::test_old_bast_via_reconcile_is_backfill_no_invite` |
| Batch undangan | `backend/tests_estate/test_manager_households_api.py::test_batch_flow_invites_owners`, `backend/tests_estate/test_manager_households_api.py::test_batch_resume_after_crash` |
| Hook BAST tanpa transaksi dan tanpa galat | `backend/tests_estate/test_handover_hook.py::test_hook_exception_never_breaks_bast`, `backend/tests_estate/test_handover_hook.py::test_hook_timeout_bounded`, `backend/tests_estate_standalone/test_handover_hook_standalone.py::test_bast_issue_without_replica_set_succeeds_no_event` |
| Login OTP/kode staf hanya untuk identitas yang ada | `backend/tests_estate/test_resident_auth.py::test_otp_request_uniform_for_unknown_phone`, `backend/tests_security/test_portal_otp_purpose.py::test_find_login_does_not_provision` |
| *Step-up* kode staf + notifikasi pemilik | `backend/tests_estate/test_notifications_audit.py::test_step_up_staff_code_notifies_all_owners` |
| Refresh berputar + deteksi pakai ulang | `backend/tests_estate/test_resident_auth.py::test_refresh_rotates_and_reuse_revokes`, `backend/tests_estate/test_resident_auth.py::test_parallel_refresh_one_wins` |
| Lintas tenant/BOLA semua rute | `backend/tests_estate/test_g10_cross_tenant.py::test_cross_tenant_walker`, `backend/tests_estate/test_g10_cross_tenant.py::test_every_authz_label_has_probe` |
| Pembatalan BAST → `suspended` | `backend/tests_estate/test_handover_households.py::test_cancel_suspends_and_revokes_non_owner` |
| Kriteria keluar: diundang, login, lihat rumah tangga dan anggota | `backend/tests_estate/test_resident_members.py::test_exit_criterion_invite_login_see_household` |

Uji pendukung (tidak wajib di tabel, ikut lulus di run yang sama):
- Cakupan dan tautan tertunda: `backend/tests_estate/test_handover_households.py::test_unscoped_bast_pending_then_relinked_as_backfill`,
  `backend/tests_estate/test_handover_households.py::test_missed_hook_caught_by_reconcile`.
- Batch tanpa undangan ganda: `backend/tests_estate/test_manager_households_api.py::test_concurrent_send_no_duplicate_invites`.
- Kode staf: `backend/tests_estate/test_resident_auth.py::test_step_up_code_cannot_login`,
  `backend/tests_estate/test_notifications_audit.py::test_step_up_code_requires_reason`.
- Rumah tangga yang belum aktif tidak buntu (perbaikan tinjauan akhir I-1, I-2):
  `backend/tests_estate/test_household_recovery.py::test_expired_live_owner_invite_recovers_through_new_batch`,
  `backend/tests_estate/test_household_recovery.py::test_suspend_refused_while_pending_activation`.

## Run terakhir

Tanggal: 2026-12-14. Kode: cabang `claude/gifted-planck-e3eoi2` sesudah gelombang perbaikan tinjauan akhir F2
(I-1, I-2, dan Minor: `enabled_at`, login bersamaan, refresh antartab, walker CSRF, lint live, runbook, rencana).
Mongo: replica set `rs0` di 27018, standalone di 27017. Satu proses pytest per direktori suite (AGENTS §4).

| Suite | Perintah | Hasil |
|---|---|---|
| `tests_estate` | `cd backend && MONGO_URL="$RS_URL" python -m pytest tests_estate -q -p no:cacheprovider` | 509 lulus |
| `tests_estate_standalone` | `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_estate_standalone -q -p no:cacheprovider` | 14 lulus |
| `tests_security` | `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_security -q -p no:cacheprovider` | 145 lulus |
| `tests_ai` | `cd backend && MONGO_URL="$SA_URL" python -m pytest tests_ai -q -p no:cacheprovider` | 136 lulus |
| Tes gerbang | `python3 -m pytest scripts/gates/tests -q` | 92 lulus |
| Lint dan gerbang statis | `ruff check && scripts/gates/run.sh` | `All checks passed!`, `GERBANG LULUS` |
| G17 terhadap basis | `python3 scripts/gates/g17_openapi_breaking.py --base origin/main` | Tidak ada perubahan yang memutus |
| Deploy (tekstual) | `bash -n deploy/add_instance.sh`; `docker compose -f deploy/compose.instance.yml -f deploy/compose.instance.rs.yml --env-file deploy/ci/compose-ci.env config -q` | Lulus |
| Frontend | `cd frontend && CI=true yarn test --watchAll=false && yarn lint:live && yarn build` | 568 uji lulus (39 suite), lint bersih (kini juga `surfaces/live` dan `lib/useLive.js`), build sukses (hanya 7 peringatan legacy) |
