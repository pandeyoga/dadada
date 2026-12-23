#!/usr/bin/env bash
# Backup / restore MongoDB SIPRO.
#   bash deploy/backup.sh                              -> backup SEMUA instance (simpan 14 hari)
#   bash deploy/backup.sh hl5                          -> backup satu instance
#   bash deploy/backup.sh restore hl5 <arsip.gz>       -> pulihkan arsip ke instance (data saat ini ditimpa)
# Stack lama (sebelum migrasi): bash deploy/backup.sh [restore <arsip.gz>]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
KEEP_DAYS=14
STAMP="$(date +%Y-%m-%d_%H%M)"

# Dipanggil di dalam `if`, jadi `set -e` tidak berlaku di fungsi ini: setiap langkah diperiksa sendiri.
backup_cid() {  # backup_cid <container> <db> <folder> <prefix> [topology]
  local out="$3/$4-${STAMP}.archive.gz" part
  part="$out.partial"
  [ -n "$2" ] || { warn "DB_NAME kosong"; return 1; }
  mkdir -p "$3" || return 1
  if [ "${5:-}" = "replset" ]; then
    docker exec "$1" mongodump --oplog --archive --gzip > "$part"   # dump penuh (--oplog tak boleh dengan --db)
  else
    docker exec "$1" mongodump --db "$2" --archive --gzip > "$part"
  fi || { rm -f "$part"; warn "mongodump gagal, arsip terpotong dihapus"; return 1; }
  gzip -t < "$part" || { rm -f "$part"; warn "arsip rusak, dihapus"; return 1; }
  mv "$part" "$out" || return 1
  find "$3" -maxdepth 1 -name "$4-*.archive.gz" -mtime "+$KEEP_DAYS" -delete   # hanya setelah arsip baru sah
  echo "Backup: $out ($(du -h "$out" | cut -f1))"
}

restore_cid() {  # restore_cid <container> <db> <arsip> [topology]
  local archive="$3"
  [ -f "$REPO_DIR/$archive" ] && archive="$REPO_DIR/$archive"
  [ -f "$archive" ] || die "arsip '$3' tidak ditemukan"
  gzip -t < "$archive" || die "arsip '$archive' rusak, tidak ada yang dipulihkan"   # sebelum --drop
  if [ "${4:-}" = "replset" ]; then
    echo "Memulihkan $archive: SEMUA database di arsip (data saat ini akan ditimpa)..."
    docker exec -i "$1" mongorestore --archive --gzip --drop --oplogReplay < "$archive"
  else
    [ -n "$2" ] || die "DB_NAME kosong"
    echo "Memulihkan $archive ke DB '$2' (data saat ini akan ditimpa)..."
    docker exec -i "$1" mongorestore --archive --gzip --drop --nsInclude="${2}.*" < "$archive"
  fi
}

backup_inst() {  # backup_inst <instance>: 0 berhasil, 1 gagal, 3 mongo tidak jalan
  local cid topo
  [ -f "$(inst_env "$1")" ] || { warn "instance '$1' tidak ada"; return 1; }
  topo="$(inst_topology "$1")" || return 1
  cid="$(dc "$1" ps -q mongo)" || return 1
  [ -n "$cid" ] || { warn "mongo '$1' tidak jalan"; return 3; }
  backup_cid "$cid" "$(envval "$(inst_env "$1")" DB_NAME)" "$DEPLOY_DIR/backups/$1" "sipro-$1" "$topo"
}

# ---- Stack lama
if [ -z "$(inst_list)" ]; then
  ENV_FILE="$DEPLOY_DIR/.env"
  [ -f "$ENV_FILE" ] || die "$ENV_FILE tidak ada"
  DB_NAME="$(envval "$ENV_FILE" DB_NAME)"; DB_NAME="${DB_NAME:-sipro}"
  cd "$DEPLOY_DIR"
  CID="$(docker compose ps -q mongo)"; [ -n "$CID" ] || die "container mongo tidak jalan"
  if [ "${1:-}" = "restore" ]; then
    restore_cid "$CID" "$DB_NAME" "${2:-}"; echo "Restart backend: cd $DEPLOY_DIR && docker compose restart backend"
  else
    backup_cid "$CID" "$DB_NAME" "$DEPLOY_DIR/backups" sipro || die "backup gagal"
  fi
  exit 0
fi

# ---- Multi-instance
if [ "${1:-}" = "restore" ]; then
  INST="${2:-}"; [ -f "$(inst_env "$INST")" ] || die "pakai: backup.sh restore <instance> <arsip.gz>"
  TOPO="$(inst_topology "$INST")"
  CID="$(dc "$INST" ps -q mongo)"; [ -n "$CID" ] || die "mongo '$INST' tidak jalan"
  restore_cid "$CID" "$(envval "$(inst_env "$INST")" DB_NAME)" "${3:-}" "$TOPO"
  dc "$INST" restart backend
  exit 0
fi

# Satu instance gagal tidak menghentikan instance berikutnya; kode keluar tetap non-nol di akhir.
DONE=0; FAILED=""
for inst in ${1:-$(inst_list)}; do
  rc=0; backup_inst "$inst" || rc=$?
  if [ "$rc" = 0 ]; then DONE=$((DONE + 1))
  elif [ "$rc" = 3 ] && [ -z "${1:-}" ]; then warn "'$inst' dilewati"   # instance yang sengaja dimatikan
  else FAILED="$FAILED $inst"; fi
done
[ -z "$FAILED" ] || die "backup gagal:$FAILED ($DONE instance lain berhasil)"
[ "$DONE" -gt 0 ] || die "tidak ada instance yang ter-backup"
