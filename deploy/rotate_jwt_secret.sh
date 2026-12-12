#!/usr/bin/env bash
# Rotasi JWT_SECRET satu instance atau semua, beserta enkripsi ulang kredensial channel.
#   bash deploy/rotate_jwt_secret.sh <instance>
#   bash deploy/rotate_jwt_secret.sh --all
# Kunci Fernet kredensial WA/AI di `channel_accounts` diturunkan dari JWT_SECRET, jadi setelah
# backend memakai rahasia baru, CLI `manage_security.py rekey-secrets` mengenkripsi ulang semuanya
# (rahasia lama dikirim lewat stdin, tidak pernah dicetak). Bila rekey gagal, rahasia lama dipulihkan.
# Akibat: semua sesi staf dan pembeli berakhir; pengguna masuk ulang.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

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
  cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
  envset "$f" JWT_SECRET "$(openssl rand -hex 48)"
  dc "$inst" up -d --no-build backend
  wait_healthy "$inst" 6 || {
    envset "$f" JWT_SECRET "$OLD"; dc "$inst" up -d --no-build backend || true
    die "[$inst] backend tidak sehat dengan rahasia baru — rahasia lama dipulihkan"
  }
  if printf '%s' "$OLD" | dc "$inst" exec -T backend python manage_security.py rekey-secrets; then
    ok "[$inst] kredensial channel dienkripsi ulang"
  else
    warn "[$inst] rekey gagal — rahasia lama dipulihkan, tidak ada kredensial yang diubah"
    envset "$f" JWT_SECRET "$OLD"
    dc "$inst" up -d --no-build backend
    wait_healthy "$inst" 6 || true
    die "[$inst] rotasi dibatalkan; periksa field yang disebut di atas"
  fi
  unset OLD
  ok "[$inst] semua sesi staf dan pembeli berakhir; pengguna masuk ulang"
done

say "Selesai. Token lama tidak berlaku lagi; cadangan env lama ada di deploy/instances/<nama>.env.bak-*"
