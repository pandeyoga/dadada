#!/bin/bash
# Usage: render_all_logo.sh <outdir>   (needs node+playwright, ffmpeg)
set -e; D="$(cd "$(dirname "$0")" && pwd)"; O="${1:-./logo}"; mkdir -p "$O"
for m in intro outro; do
 node "$D/render_logo.js" $m grad 1920 1080 "$O/logo-${m}_1920x1080.mp4"
 node "$D/render_logo.js" $m alpha 1920 1080 "$O/logo-${m}_alpha_1920x1080.mov"
 node "$D/render_logo.js" $m grad 1080 1440 "$O/logo-${m}_1080x1440.mp4"
done
