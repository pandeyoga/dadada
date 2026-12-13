#!/usr/bin/env bash
# G12: gitleaks atas pohon kerja (tanpa histori; R17). Nilai rahasia selalu disamarkan (--redact).
set -euo pipefail
cd "$(dirname "$0")/../.."
if ! command -v gitleaks >/dev/null 2>&1; then
  echo "G12: biner gitleaks tidak ditemukan di PATH (pasang gitleaks v8.21.2)" >&2
  exit 2
fi
exec gitleaks detect --no-git --redact --source . --config .gitleaks.toml \
  --gitleaks-ignore-path .gitleaksignore --exit-code 1
