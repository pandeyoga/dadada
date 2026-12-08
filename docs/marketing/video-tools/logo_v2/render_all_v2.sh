#!/usr/bin/env bash
# Render final logo v2: intro/outro × putih/teal × 1080x1440 & 1920x1080, latar transparan (+ pratinjau berlatar).
set -euo pipefail
OUT=${1:?folder keluaran}; HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
for kind in intro outro; do
  dur=4.5; [ "$kind" = outro ] && dur=5.0
  for size in 1080x1440 1920x1080; do
    w=${size%x*}; h=${size#*x}
    for variant in white teal; do
      fr="$OUT/_frames_${kind}_${variant}_${size}"; rm -rf "$fr"
      node "$HERE/render_v2.js" "$fr" "$w" "$h" "$variant" 0 "$kind" "$dur" 30 >/dev/null
      base="$OUT/logo-${kind}_${variant}_${size}_transparan"
      ffmpeg -v error -y -framerate 30 -i "$fr/f%04d.png" -c:v libvpx-vp9 -pix_fmt yuva420p -b:v 0 -crf 28 -row-mt 1 -auto-alt-ref 0 "$base.webm"
      ffmpeg -v error -y -framerate 30 -i "$fr/f%04d.png" -c:v prores_ks -profile:v 4444 -pix_fmt yuva444p10le -alpha_bits 8 -qscale:v 11 -vendor apl0 "$base.mov"
      (cd "$fr" && zip -q -r "$base-png.zip" .)
      rm -rf "$fr"
    done
    # pratinjau berlatar teal (mp4), tulisan putih
    fr="$OUT/_frames_${kind}_bg_${size}"; rm -rf "$fr"
    node "$HERE/render_v2.js" "$fr" "$w" "$h" white 1 "$kind" "$dur" 30 >/dev/null
    ffmpeg -v error -y -framerate 30 -i "$fr/f%04d.png" -c:v libx264 -pix_fmt yuv420p -crf 16 -preset slow -movflags +faststart "$OUT/logo-${kind}_latar-teal_${size}.mp4"
    rm -rf "$fr"
  done
done
