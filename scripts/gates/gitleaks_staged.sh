#!/usr/bin/env bash
# Hook pre-commit: pindai berkas staged. Dilewati dengan peringatan bila gitleaks belum terpasang (CI tetap memblokir; R17).
set -euo pipefail
cd "$(dirname "$0")/../.."
if ! command -v gitleaks >/dev/null 2>&1; then
  echo "PERINGATAN: gitleaks tidak terpasang; pindai rahasia dilewati (CI tetap memblokir)." >&2
  exit 0
fi
exec gitleaks protect --staged --redact --config .gitleaks.toml
