"""Vektorkan logo Estora (mark + wordmark) dari PNG brand → SVG path tajam, dan ambil warna gradasi mark."""
import json, sys
import numpy as np
from PIL import Image
import potrace

BRAND = "/home/user/dadada/docs/superpowers/specs/assets/brand/"
UP = 4

def trace(mask, scale):
    bm = potrace.Bitmap(~mask)  # potracer memperlakukan False sebagai isi
    plist = bm.trace(turdsize=8, turnpolicy=potrace.POTRACE_TURNPOLICY_MINORITY, alphamax=1.0, opticurve=True, opttolerance=0.2)
    parts = []
    for curve in plist:
        s = curve.start_point
        d = [f"M{s.x/scale:.2f},{s.y/scale:.2f}"]
        for seg in curve.segments:
            if seg.is_corner:
                d.append(f"L{seg.c.x/scale:.2f},{seg.c.y/scale:.2f}L{seg.end_point.x/scale:.2f},{seg.end_point.y/scale:.2f}")
            else:
                d.append(f"C{seg.c1.x/scale:.2f},{seg.c1.y/scale:.2f} {seg.c2.x/scale:.2f},{seg.c2.y/scale:.2f} {seg.end_point.x/scale:.2f},{seg.end_point.y/scale:.2f}")
        d.append("Z")
        parts.append("".join(d))
    return " ".join(parts)

# --- mark ---
m = Image.open(BRAND + "estora_mark.png").convert("RGBA")
W, H = m.size
a = m.split()[3].resize((W * UP, H * UP), Image.LANCZOS)
mask = np.array(a) > 140
mark_d = trace(mask, UP)
arr = np.array(m).astype(int)
def col(x, y, r=10):
    blk = arr[y-r:y+r, x-r:x+r]
    blk = blk[blk[..., 3] > 250][:, :3]
    c = blk.mean(axis=0).astype(int)
    return "#%02X%02X%02X" % tuple(c)
samples = {"tl": col(70, 150), "top": col(250, 40), "tr": col(440, 150), "mid": col(300, 260), "rm": col(450, 300), "leaf_l": col(200, 440), "leaf_r": col(380, 380), "bl": col(60, 330)}

# --- wordmark: huruf "estora" saja (tanpa tagline bawaan) ---
w = Image.open(BRAND + "estora_wordmark.png").convert("RGBA")
ww, wh = w.size
g = np.array(w.convert("L")).astype(int)
alpha = np.array(w.split()[3]).astype(int)
ink = (alpha > 128) & (g < 140)
rows = np.where(ink.any(axis=1))[0]
# cari celah horizontal antara huruf besar dan tagline
gaps = [y for y in range(rows.min(), rows.max()) if not ink[y].any()]
cut = gaps[0] if gaps else int(wh * 0.75)
letters = ink[:cut]
ys, xs = np.where(letters)
x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
crop = Image.fromarray((letters[y0:y1, x0:x1] * 255).astype(np.uint8)).resize(((x1 - x0) * UP, (y1 - y0) * UP), Image.LANCZOS)
word_d = trace(np.array(crop) > 128, UP)
out = {"mark": {"w": W, "h": H, "d": mark_d}, "word": {"w": int(x1 - x0), "h": int(y1 - y0), "d": word_d}, "colors": samples}
json.dump(out, open("logo_paths.json", "w"))
print("mark path chars", len(mark_d), "word path chars", len(word_d), "word box", out["word"]["w"], out["word"]["h"])
print(samples)
