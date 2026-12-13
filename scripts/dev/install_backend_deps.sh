#!/usr/bin/env bash
# Pasang dependensi backend + alat dev. Paket privat (emergentintegrations, litellm) disaring, sama dengan Dockerfile dan G13.
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
grep -vE '^(emergentintegrations|litellm)([=<>@ ]|$)' backend/requirements.txt > "$tmp" || true
python3 -m pip install -r "$tmp" -r backend/requirements-dev.txt
