#!/bin/bash
# Reads clips.tsv (raw_path<TAB>out_name<TAB>kind<TAB>label<TAB>sub) and writes panel/<out_name>.mp4
# Usage: compose_all.sh [clips.tsv] [outdir]   (defaults: ../clips.tsv, ../panel relative to this script)
D="$(cd "$(dirname "$0")" && pwd)"; TSV="${1:-$D/../clips.tsv}"; OUT="${2:-$D/../panel}"
mkdir -p "$OUT"; fail=0
while IFS=$'\t' read -r raw name kind label sub || [ -n "$raw" ]; do
  [[ -z "$raw" || "$raw" == \#* || "$raw" == raw_path ]] && continue
  echo ">> $name ($kind): $label"
  python3 "$D/compose_panel.py" "$raw" "$OUT/$name.mp4" --kind "$kind" --label "$label" ${sub:+--sub "$sub"} || { echo "FAILED $name" >&2; fail=1; }
done < "$TSV"
exit $fail
