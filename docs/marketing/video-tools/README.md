# Alat video Estora: logo motion & komposit panel

Butuh: ffmpeg, Python 3 (Pillow, numpy), Node + `playwright` (Chromium), font Inter (opsional, fallback DejaVu).
Video hasil tidak di-commit; bangun ulang dengan perintah di bawah.

## Logo motion
- `logo_anim.html`: animasi deterministik, waktu dikendalikan `window.setT(t)`. Query: `mode=intro|outro&bg=grad|alpha&w=&h=`.
- `assets/`: mark dan wordmark putih (tagline bawaan wordmark dipotong, diganti "a better way to live").
- `render_logo.js`: screenshot per frame 30 fps lewat Playwright, di-pipe ke ffmpeg.

```bash
export NODE_PATH=$(npm root -g)
./render_all_logo.sh out/logo    # intro 4.5 s, outro 5 s: mp4 1920x1080, mov ProRes 4444 alpha, mp4 1080x1440
```

## Panel komposit (kiri frame 16:9, 1080x1440)
```bash
python3 compose_panel.py raw.mp4 out.mp4 --kind mobile|desktop --label "Site plan real-time" [--sub "Data contoh"]
./compose_all.sh clips.tsv panel/   # TSV: raw_path, out_name, kind, label, sub (tab)
```
Aset (background, bingkai, mask, pill label) digambar PIL sekali dan di-cache di `assets/` di samping skrip; ffmpeg yang menyusun.
Mobile: layar 576x1248 (letterbox bila rasio beda). Desktop: lebar 1000, tinggi mengikuti rasio (420-880).
