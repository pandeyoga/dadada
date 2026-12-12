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
# Aturan karakter sama dengan add_instance.sh: nilainya ditulis ke file env.
case "$SA_PASSWORD" in *'$'*|*' '*|*'#'*|*\\*|*'"'*|*"'"*) die "sandi jangan memuat \$, spasi, #, \\, atau tanda kutip (dibaca dari file env)";; esac
if [[ "$SA_PASSWORD" =~ [[:cntrl:]] ]]; then die "sandi jangan memuat karakter kontrol"; fi

TARGETS="${1:-$(inst_list)}"
for inst in $TARGETS; do [ -f "$(inst_env "$inst")" ] || die "instance '$inst' tidak ada"; done
# Pemeriksaan yang SAMA dengan startup (daftar blokir, ragam karakter) SEBELUM env disentuh, supaya
# backend tidak gagal start. Sandi lewat stdin, tidak pernah lewat argv. Keluar 7 = sandi lemah.
WEAK_PY='import sys, runtime_config as rc; sys.exit(7 if rc.is_weak_secret(sys.stdin.read(), 12) else 0)'
for first in $TARGETS; do break; done  # image backend sama untuk semua instance
if printf '%s' "$SA_PASSWORD" | dc "$first" run --rm --no-deps -T backend python -c "$WEAK_PY"; then
  ok "sandi lolos pemeriksaan startup"
else
  rc=$?
  [ "$rc" = 7 ] && die "sandi ditolak: terlalu monoton atau termasuk daftar sandi lemah"
  die "pemeriksaan sandi gagal dijalankan (kode $rc); env belum diubah"
fi

for inst in $TARGETS; do
  f="$(inst_env "$inst")"
  old="$(envget "$f" SUPERADMIN_EMAIL)"; old="${old:-superadmin@sipro.co.id}"
  say "[$inst] Super Admin: $old → $SA_EMAIL"
  bak="$f.bak-$(date +%Y%m%d%H%M%S)"
  cp -p "$f" "$bak"
  prev="$(envget "$f" SUPERADMIN_RENAME_FROM)"
  rename="$(printf '%s\n' superadmin@sipro.co.id $old ${prev//,/ } | tr 'A-Z' 'a-z' | { grep -vx "$SA_EMAIL" || true; } | sort -u | paste -sd, -)"
  envset "$f" SUPERADMIN_EMAIL "$SA_EMAIL"
  envset "$f" SUPERADMIN_PASSWORD "$SA_PASSWORD"
  envset "$f" SUPERADMIN_RENAME_FROM "$rename"
  if ! dc "$inst" up -d --no-build backend || ! wait_healthy "$inst" 6; then
    cp -p "$bak" "$f"
    dc "$inst" up -d --no-build backend || true
    die "[$inst] backend tidak sehat dengan env baru — env lama dipulihkan dari $bak"
  fi
  hasil="$(printf '%s' "$SA_PASSWORD" | dc "$inst" exec -T backend python manage_security.py set-password --email "$SA_EMAIL")" \
    || die "[$inst] set-password gagal (lihat pesan di atas); env lama ada di $bak"
  echo "  $hasil"
  case "$hasil" in
    *"(peran super_admin)"*) ok "[$inst] sandi $SA_EMAIL disetel" ;;
    *) warn "[$inst] $SA_EMAIL bukan super admin. Bila memang dimaksud: dc $inst exec -T backend python manage_security.py grant --email $SA_EMAIL" ;;
  esac
done

say "Selesai"
for inst in $TARGETS; do echo "  https://$(envget "$(inst_env "$inst")" DOMAIN)  →  $SA_EMAIL (sandi tidak dicetak)"; done
echo "  Setelah login terverifikasi, hapus cadangan yang memuat sandi lama: deploy/instances/<nama>.env.bak-*"
