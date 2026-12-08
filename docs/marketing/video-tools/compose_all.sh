#!/bin/bash
# Reads clips.tsv (raw_path<TAB>out_name<TAB>kind<TAB>label<TAB>sub) and writes panel/<out_name>.mp4
# Usage: compose_all.sh [clips.tsv] [outdir]   (defaults: ../clips.tsv, ../panel relative to this script)
# TRANSPARENT=1 → keluaran .webm VP9 alpha (latar transparan); KEY_COLOR=FF00FF → latar solid untuk Chroma Key; JOBS=n → n klip paralel
D="$(cd "$(dirname "$0")" && pwd)"; TSV="${1:-$D/../clips.tsv}"; OUT="${2:-$D/../panel}"
mkdir -p "$OUT"; fail=0; ext=mp4; extra=(); [ "${TRANSPARENT:-0}" = 1 ] && { ext=webm; extra=(--transparent); }
[ -n "${KEY_COLOR:-}" ] && { ext=mp4; extra=(--key-color "$KEY_COLOR"); }
JOBS=${JOBS:-1}
while IFS=$'\t' read -r raw name kind label sub || [ -n "$raw" ]; do
  [[ -z "$raw" || "$raw" == \#* || "$raw" == raw_path ]] && continue
  while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n || fail=1; done
  echo ">> $name ($kind): $label"
  python3 "$D/compose_panel.py" "$raw" "$OUT/$name.$ext" --kind "$kind" --label "$label" ${sub:+--sub "$sub"} "${extra[@]}" || { echo "FAILED $name" >&2; exit 1; } &
done < "$TSV"
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || fail=1; done
exit $fail
