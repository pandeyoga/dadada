#!/usr/bin/env bash
# Atur email & sandi Super Admin di SEMUA instance (atau instance tertentu) lewat CLI backend.
#   bash deploy/set_superadmin.sh                       → sandi diminta di terminal (tidak tampil), semua instance
#   SA_EMAIL=x@estora.id bash deploy/set_superadmin.sh hl5
#   SA_PASSWORD dari env juga diterima (otomasi). Tidak ada sandi bawaan; minimal 12 karakter.
# Akun super admin lama di-rename (id, riwayat & audit tetap), bukan dibuat akun baru. Data lain tidak disentuh.
# Startup backend tidak pernah me-reset sandi akun yang ada, jadi sandi disetel lewat
# `manage_security.py set-password` (sandi dikirim lewat stdin, tidak pernah dicetak).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

SA_EMAIL="$(echo "${SA_EMAIL:-superadmin@estora.id}" | tr 'A-Z' 'a-z')"
[ -n "$(inst_list)" ] || die "belum multi-instance — jalankan deploy/migrate_estora.sh dulu"
SA_PASSWORD="${SA_PASSWORD-}"  # tanpa nilai bawaan
if [ -z "$SA_PASSWORD" ]; then
  if [ -t 0 ]; then
    read -rs -p "Sandi baru Super Admin ($SA_EMAIL): " SA_PASSWORD; echo
    read -rs -p "Ulangi sandi: " again; echo
    [ "$SA_PASSWORD" = "$again" ] || die "kedua sandi tidak sama"
    unset again
  else
    read -rs SA_PASSWORD || true
  fi
fi
[ "${#SA_PASSWORD}" -ge 12 ] || die "sandi minimal 12 karakter"
case "$SA_PASSWORD" in *'$'*|*' '*|*'#'*) die "sandi jangan memuat \$, spasi, atau # (dibaca dari file env)";; esac

TARGETS="${1:-$(inst_list)}"
for inst in $TARGETS; do
  f="$(inst_env "$inst")"; [ -f "$f" ] || die "instance '$inst' tidak ada"
  old="$(envget "$f" SUPERADMIN_EMAIL)"; old="${old:-superadmin@sipro.co.id}"
  say "[$inst] Super Admin: $old → $SA_EMAIL"
  cp -p "$f" "$f.bak-$(date +%Y%m%d%H%M%S)"
  prev="$(envget "$f" SUPERADMIN_RENAME_FROM)"
  rename="$(printf '%s\n' superadmin@sipro.co.id $old ${prev//,/ } | tr 'A-Z' 'a-z' | { grep -vx "$SA_EMAIL" || true; } | sort -u | paste -sd, -)"
  envset "$f" SUPERADMIN_EMAIL "$SA_EMAIL"
  envset "$f" SUPERADMIN_PASSWORD "$SA_PASSWORD"
  envset "$f" SUPERADMIN_RENAME_FROM "$rename"
  dc "$inst" up -d --no-build backend
  wait_healthy "$inst" 6 || die "backend '$inst' tidak sehat — env lama ada di $f.bak-*"
  hasil="$(printf '%s' "$SA_PASSWORD" | dc "$inst" exec -T backend python manage_security.py set-password --email "$SA_EMAIL")" \
    || die "[$inst] set-password gagal (lihat pesan di atas); env lama ada di $f.bak-*"
  echo "  $hasil"
  case "$hasil" in
    *"(peran super_admin)"*) ok "[$inst] sandi $SA_EMAIL disetel" ;;
    *) warn "[$inst] $SA_EMAIL bukan super admin. Bila memang dimaksud: dc $inst exec -T backend python manage_security.py grant --email $SA_EMAIL" ;;
  esac
done

say "Selesai"
for inst in $TARGETS; do echo "  https://$(envget "$(inst_env "$inst")" DOMAIN)  →  $SA_EMAIL (sandi tidak dicetak)"; done
