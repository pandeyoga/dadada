#!/usr/bin/env bash
# Rotasi JWT_SECRET satu instance atau semua, beserta enkripsi ulang kredensial channel.
#   bash deploy/rotate_jwt_secret.sh <instance>
#   bash deploy/rotate_jwt_secret.sh --all
# Kunci Fernet kredensial WA/AI di `channel_accounts` diturunkan dari JWT_SECRET, jadi setelah
# backend memakai rahasia baru, CLI `manage_security.py rekey-secrets` mengenkripsi ulang semuanya
# (rahasia lama dikirim lewat stdin, tidak pernah dicetak).
# Sebelum restart, rahasia LAMA disalin ke <env>.bak-<waktu> dan rahasia BARU ke <env>.jwt-baru-<waktu>
# (keduanya chmod 600), jadi tidak ada kunci yang bisa hilang.
# - `docker compose up` gagal → rahasia lama dipulihkan; cadangan rahasia BARU dibiarkan (disebut di layar).
# - rekey keluar 3 (gagal SEBELUM ada penulisan) → rahasia lama dipulihkan.
# - rekey gagal dengan kode lain → rahasia BARU dipertahankan; ulangi rekey (aman diulang).
# Akibat: semua sesi staf dan pembeli berakhir; pengguna masuk ulang.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

REKEY_NOTHING_WRITTEN=3  # = manage_security.EXIT_REKEY_NOTHING_WRITTEN

[ -n "$(inst_list)" ] || die "belum multi-instance — jalankan deploy/migrate_estora.sh dulu"
case "${1:-}" in
  --all) TARGETS="$(inst_list)" ;;
  "") die "pakai: bash deploy/rotate_jwt_secret.sh <instance|--all>" ;;
  *) TARGETS="$1" ;;
esac

for inst in $TARGETS; do
  f="$(inst_env "$inst")"; [ -f "$f" ] || die "instance '$inst' tidak ada"
  say "[$inst] Rotasi JWT_SECRET"
  OLD="$(envget "$f" JWT_SECRET)"
  [ -n "$OLD" ] || die "[$inst] JWT_SECRET lama kosong di $f"
  stamp="$(date +%Y%m%d%H%M%S)"
  bak="$f.bak-$stamp"; newbak="$f.jwt-baru-$stamp"
  cp -p "$f" "$bak"; chmod 600 "$bak"
  NEW="$(openssl rand -hex 48)"
  ( umask 077; printf 'JWT_SECRET=%s\n' "$NEW" > "$newbak" ); chmod 600 "$newbak"
  envset "$f" JWT_SECRET "$NEW"
  unset NEW
  if ! dc "$inst" up -d --no-build backend; then
    # `up` sendiri gagal (bukan sekadar tidak sehat): pulihkan rahasia lama dan nyalakan lagi.
    # Cadangan rahasia BARU tidak dihapus: bila backend sempat jalan dengannya, kuncinya tetap ada.
    envset "$f" JWT_SECRET "$OLD"
    dc "$inst" up -d --no-build backend || true
    warn "[$inst] cadangan JWT_SECRET baru tetap di $newbak (chmod 600); hapus dengan shred -u setelah login terverifikasi"
    die "[$inst] 'docker compose up' gagal dengan rahasia baru — rahasia lama dipulihkan"
  fi
  if ! wait_healthy "$inst" 6; then
    envset "$f" JWT_SECRET "$OLD"; rm -f "$newbak"
    dc "$inst" up -d --no-build backend || true
    die "[$inst] backend tidak sehat dengan rahasia baru — rahasia lama dipulihkan"
  fi
  if printf '%s' "$OLD" | dc "$inst" exec -T backend python manage_security.py rekey-secrets; then
    rc=0
  else
    rc=$?
  fi
  case "$rc" in
    0)
      ok "[$inst] kredensial channel dienkripsi ulang" ;;
    "$REKEY_NOTHING_WRITTEN")
      warn "[$inst] rekey berhenti sebelum ada yang ditulis — rahasia lama dipulihkan, kredensial tidak berubah"
      envset "$f" JWT_SECRET "$OLD"; rm -f "$newbak"
      dc "$inst" up -d --no-build backend || true
      wait_healthy "$inst" 6 || true
      die "[$inst] rotasi dibatalkan; periksa field yang disebut di atas" ;;
    *)
      warn "[$inst] rekey GAGAL setelah penulisan mungkin dimulai (kode $rc)."
      echo "  JWT_SECRET BARU tetap dipakai: ada di $f, cadangannya di $newbak."
      echo "  JANGAN pulihkan JWT_SECRET lama: sebagian kredensial mungkin sudah memakai kunci baru."
      echo "  JWT_SECRET lama ada di $bak. Ulangi rekey (aman diulang):"
      echo "    bash -c 'source deploy/lib.sh; envget \"$bak\" JWT_SECRET | dc $inst exec -T backend python manage_security.py rekey-secrets'"
      die "[$inst] rotasi belum selesai; instance lain belum dirotasi" ;;
  esac
  unset OLD
  ok "[$inst] semua sesi staf dan pembeli berakhir; pengguna masuk ulang"
done

say "Selesai. Token lama tidak berlaku lagi."
echo "  Setelah login dan WhatsApp terverifikasi, hapus cadangan yang memuat rahasia:"
echo "    deploy/instances/<nama>.env.bak-* dan deploy/instances/<nama>.env.jwt-baru-*"
