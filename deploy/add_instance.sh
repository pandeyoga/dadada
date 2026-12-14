#!/usr/bin/env bash
# Tambah instance SIPRO baru (domain + database sendiri) ke VPS multi-instance.
#   bash deploy/add_instance.sh <nama> <domain> [--empty] [--demo-users] [--org-name "Nama PT"]
#   contoh: bash deploy/add_instance.sh demo demo.estora.id --empty --demo-users
#     --empty          database dimulai kosong (akun + konfigurasi saja, tanpa data contoh)
#     --demo-users     KHUSUS instance demo: DEMO_MODE=true, akun demo per peran, dan OTP master;
#                      sandi demo & OTP master dibangkitkan acak. Bawaan: mati (instance pelanggan).
#     --no-demo-users  diterima demi kompatibilitas (sudah bawaan, tanpa efek)
# Rahasia (JWT, sandi Super Admin, pepper OTP, token webhook) dibangkitkan acak dan TIDAK dicetak.
# Sandi Super Admin bisa diberikan sendiri lewat SA_PASSWORD=... (minimal 12 karakter).
# Aman diulang: env yang sudah ada TIDAK ditimpa, data tidak disentuh.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

NAME="${1:-}"; DOMAIN="${2:-}"
[ -n "$NAME" ] && [ -n "$DOMAIN" ] || die "pakai: bash deploy/add_instance.sh <nama> <domain> [--empty] [--demo-users]"
[[ "$NAME" =~ ^[a-z][a-z0-9]{1,19}$ ]] || die "nama instance harus huruf kecil/angka (mis. demo, trial)"
shift 2
START_EMPTY=false; DEMO_USERS=false; ORG_NAME="Estora"
while [ $# -gt 0 ]; do
  case "$1" in
    --empty) START_EMPTY=true ;;
    --demo-users) DEMO_USERS=true ;;
    --no-demo-users) ;;
    --org-name) ORG_NAME="$2"; shift ;;
    *) die "opsi tidak dikenal: $1" ;;
  esac
  shift
done

rand_pw() { openssl rand -base64 24 | tr -d '/+=' | cut -c1-20; }

[ -f "$EDGE_ENV" ] || { [ -n "${ACME_EMAIL:-}" ] || die "set ACME_EMAIL=... (belum ada $EDGE_ENV)"; mkdir -p "$EDGE_DIR"; printf 'ACME_EMAIL=%s\n' "$ACME_EMAIL" > "$EDGE_ENV"; }
mkdir -p "$INST_DIR"; chmod 700 "$INST_DIR"
ENV_FILE="$(inst_env "$NAME")"

for other in $(inst_list); do
  [ "$other" = "$NAME" ] && continue
  [ "$(envget "$(inst_env "$other")" DOMAIN)" = "$DOMAIN" ] && die "domain $DOMAIN sudah dipakai instance '$other'"
done

if [ -f "$ENV_FILE" ]; then
  say "Instance '$NAME' sudah ada — env dipakai apa adanya (tidak ditimpa)"
else
  if [ -n "${SA_PASSWORD:-}" ]; then
    [ "${#SA_PASSWORD}" -ge 12 ] || die "SA_PASSWORD minimal 12 karakter"
    case "$SA_PASSWORD" in *'$'*|*' '*|*'#'*|*\\*|*'"'*|*"'"*) die "SA_PASSWORD jangan memuat \$, spasi, #, \\, atau tanda kutip (dibaca dari file env)";; esac
  fi
  # Jalan pintas demo hanya untuk instance demo (--demo-users), selalu dengan nilai acak.
  DEMO_MODE=false; DEMO_PW=""; MASTER_OTP=""
  if [ "$DEMO_USERS" = "true" ]; then
    DEMO_MODE=true; DEMO_PW="$(rand_pw)"; MASTER_OTP="$(shuf -i 100000-999999 -n 1)"
  fi
  say "Membuat $ENV_FILE"
  umask 077
  cat > "$ENV_FILE" <<EOF
INSTANCE=$NAME
COMPOSE_PROJECT_NAME=sipro_$NAME
DOMAIN=$DOMAIN
REDIRECT_FROM=
DB_NAME=sipro
DEFAULT_ORG_ID=org-sipro
DEFAULT_ORG_NAME=$ORG_NAME
JWT_SECRET=$(openssl rand -hex 48)
SUPERADMIN_EMAIL=${SUPERADMIN_EMAIL:-superadmin@estora.id}
SUPERADMIN_PASSWORD=${SA_PASSWORD:-$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-20)}
PORTAL_OTP_PEPPER=$(openssl rand -hex 32)
APP_TOKEN_SECRET=$(openssl rand -hex 32)
ESTATE_FIELD_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
WHATSAPP_VERIFY_TOKEN=$(openssl rand -hex 16)
DEMO_MODE=$DEMO_MODE
SEED_DEMO_USERS=$DEMO_USERS
DEMO_USER_PASSWORD=$DEMO_PW
PORTAL_MASTER_OTP=$MASTER_OTP
START_EMPTY=$START_EMPTY
STORAGE_PROVIDER=mongo
MONGO_TOPOLOGY=replset
EMERGENT_LLM_KEY=
WHATSAPP_TOKEN=
WHATSAPP_PHONE_ID=
WHATSAPP_APP_SECRET=
META_PIXEL_ID=
EOF
fi
chmod 600 "$ENV_FILE"

dns_ok "$DOMAIN" || warn "Instance tetap dijalankan; HTTPS aktif otomatis begitu DNS $DOMAIN mengarah ke VPS."

ensure_edge_infra
if ! docker image inspect sipro-app-backend:latest >/dev/null 2>&1 || ! docker image inspect sipro-app-frontend:latest >/dev/null 2>&1; then
  say "Build image (sekali untuk semua instance)"
  dc "$NAME" build --pull
fi

say "Jalankan instance '$NAME'"
dc "$NAME" up -d --no-build --remove-orphans
wait_healthy "$NAME" 8 || die "backend '$NAME' tidak sehat"

say "Daftarkan $DOMAIN ke Caddy"
edge_up
https_ok "$DOMAIN" 20 || true

echo
echo "Instance '$NAME' → https://$DOMAIN"
echo "  Kredensial ada di $ENV_FILE (SUPERADMIN_EMAIL/SUPERADMIN_PASSWORD); tidak dicetak."
if [ "$(envget "$ENV_FILE" DEMO_MODE)" = "true" ]; then
  echo "  Instance DEMO: akun demo per peran (owner@, manager@, ... @sipro.co.id) memakai DEMO_USER_PASSWORD,"
  echo "                 OTP master di PORTAL_MASTER_OTP (berkas yang sama). Jangan isi data pelanggan nyata."
fi
