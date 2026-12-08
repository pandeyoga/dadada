#!/usr/bin/env python3
"""Compose a raw screen recording into a 1080x1440 (3:4) branded panel.

python3 compose_panel.py <raw.mp4|webm> <out.mp4> --kind mobile|desktop \
        --label "Site plan real-time" [--sub "Data contoh"]

Assets (background, device frame, screen mask, label pill) are drawn with PIL
once and cached in ./assets next to this script; ffmpeg does the compositing.
"""
import argparse, hashlib, json, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1440
HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
SS = 3  # supersample factor for smooth rounded shapes
TEAL1, TEAL2, GREEN = (0, 69, 77), (0, 98, 132), (32, 159, 89)

FONT_DIRS = ["/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/inter",
             os.path.expanduser("~/.fonts"), os.path.join(HERE, "fonts")]


def font(weight, size):
    for d in FONT_DIRS:
        for ext in ("otf", "ttf"):
            p = os.path.join(d, f"Inter-{weight}.{ext}")
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def rrect_mask(w, h, r, scale=SS):
    m = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], r * scale, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def background(path):
    import numpy as np
    y, x = np.mgrid[0:H, 0:W].astype("float32")
    t = (x / W * 0.45 + y / H * 0.55)  # diagonal gradient
    c1, c2 = np.array(TEAL1, "float32"), np.array(TEAL2, "float32")
    img = c1 + (c2 - c1) * t[..., None]
    # soft green glow behind the device
    d = ((x - W / 2) ** 2 / (W * 0.62) ** 2 + (y - H * 0.52) ** 2 / (H * 0.42) ** 2)
    g = np.clip(1 - d, 0, 1)[..., None] ** 2 * 0.16
    img = img * (1 - g) + np.array(GREEN, "float32") * g
    Image.fromarray(img.clip(0, 255).astype("uint8"), "RGB").save(path)


def shadow_under(canvas, box, radius, blur=34, dy=22, alpha=130):
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + dy, x1, y1 + dy], radius, fill=(0, 20, 28, alpha))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))


def device(kind, in_w, in_h, shadow=True):
    """Return (frame.png, mask.png, screen_x, screen_y, screen_w, screen_h)."""
    if kind == "mobile":
        sw, sh, bez, rs, rb = 576, 1248, 10, 46, 56
        bx, by = (W - sw - 2 * bez) // 2, 112
        key = f"mobile_{sw}x{sh}" + ("" if shadow else "_ns")
    else:
        sw = 1000
        sh = max(420, min(880, round(sw * in_h / in_w)))
        sh -= sh % 2
        top = 46
        bx, by = (W - sw) // 2, (H - (sh + top)) // 2 + 10
        key = f"desktop_{sw}x{sh}" + ("" if shadow else "_ns")
    fp, mp = os.path.join(ASSETS, key + "_frame.png"), os.path.join(ASSETS, key + "_mask.png")
    if kind == "mobile":
        sx, sy = bx + bez, by + bez
    else:
        sx, sy = bx, by + top
    if not (os.path.exists(fp) and os.path.exists(mp)):
        os.makedirs(ASSETS, exist_ok=True)
        fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if kind == "mobile":
            bw, bh = sw + 2 * bez, sh + 2 * bez
            if shadow:
                shadow_under(fr, (bx, by, bx + bw, by + bh), rb)
            body = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            # outer metal rim + dark bezel
            body.paste(Image.new("RGBA", (bw, bh), (58, 66, 72, 255)), (0, 0), rrect_mask(bw, bh, rb))
            inner = rrect_mask(bw - 4, bh - 4, rb - 2)
            body.paste(Image.new("RGBA", (bw - 4, bh - 4), (8, 11, 13, 255)), (2, 2), inner)
            fr.alpha_composite(body, (bx, by))
            # punch the screen hole
            hole = rrect_mask(sw, sh, rs)
            a = fr.getchannel("A")
            a.paste(0, (sx, sy), hole)
            fr.putalpha(a)
            # dynamic-island style pill
            ImageDraw.Draw(fr).rounded_rectangle([W // 2 - 44, sy + 14, W // 2 + 44, sy + 14 + 26], 13, fill=(4, 6, 7, 255))
            mask = Image.new("L", (sw, sh), 0)
            mask.paste(hole, (0, 0))
        else:
            tw, th, r = sw, sh + top, 18
            if shadow:
                shadow_under(fr, (bx, by, bx + tw, by + th), r)
            win = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            bar = Image.new("RGBA", (tw, th), (30, 38, 44, 255))
            d = ImageDraw.Draw(bar)
            d.rectangle([0, top - 1, tw, top], fill=(14, 19, 22, 255))
            for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
                cx = 24 + i * 22
                d.ellipse([cx - 6, top // 2 - 6, cx + 6, top // 2 + 6], fill=c)
            d.rounded_rectangle([tw // 2 - 170, 10, tw // 2 + 170, top - 10], 12, fill=(48, 58, 66, 255))
            win.paste(bar, (0, 0), rrect_mask(tw, th, r))
            fr.alpha_composite(win, (bx, by))
            a = fr.getchannel("A")
            a.paste(0, (sx, sy), Image.new("L", (sw, sh), 255))
            fr.putalpha(a)
            mask = rrect_mask(sw, sh + 40, r).crop((0, 40, sw, sh + 40))  # rounded bottom corners
        fr.save(fp)
        mask.save(mp)
    return fp, mp, sx, sy, sw, sh


def wrap(draw, text, fnt, maxw):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if draw.textlength(t, font=fnt) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w_
    return lines + [cur]


def labels(label, sub, kind, pill_y, sub_y, solid=False):
    key = hashlib.md5(json.dumps([label, sub, kind, pill_y, sub_y, solid, 'opaque-v2']).encode()).hexdigest()[:10]
    p = os.path.join(ASSETS, f"label_{key}.png")
    if os.path.exists(p):
        return p
    os.makedirs(ASSETS, exist_ok=True)
    big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    f = font("SemiBold", 30 * SS)
    tw = d.textlength(label, font=f) / SS
    ph, padx, dot = 56, 30, 14
    pw = int(min(W - 80, tw + padx * 2 + dot + 16))
    px, py = (W - pw) // 2, pill_y
    pill_fill = (0, 69, 77, 255) if solid else (255, 255, 255, 40)  # solid & opak: terbaca di atas video & aman untuk Chroma Key
    d.rounded_rectangle([px * SS, py * SS, (px + pw) * SS, (py + ph) * SS], ph // 2 * SS,
                        fill=pill_fill, outline=(255, 255, 255, 255) if solid else (255, 255, 255, 90), width=2 * SS)
    cy = py + ph / 2
    dx = px + padx - 2 + dot / 2
    d.ellipse([(dx - dot / 2) * SS, (cy - dot / 2) * SS, (dx + dot / 2) * SS, (cy + dot / 2) * SS], fill=GREEN + (255,))
    d.text(((px + padx + dot + 10) * SS, cy * SS), label, font=f, fill=(255, 255, 255, 255), anchor="lm")
    if sub:
        f2 = font("Medium", 24 * SS)
        if solid:  # pil kecil gelap di belakang keterangan bawah
            sw_ = d.textlength(sub, font=f2) / SS + 36
            d.rounded_rectangle([(W / 2 - sw_ / 2) * SS, (sub_y - 20) * SS, (W / 2 + sw_ / 2) * SS, (sub_y + 20) * SS],
                                20 * SS, fill=(0, 69, 77, 255))
        d.text((W // 2 * SS, sub_y * SS), sub, font=f2,
               fill=(255, 255, 255, 235 if solid else 200), anchor="mm")
    big.resize((W, H), Image.LANCZOS).save(p)
    return p


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height:stream_side_data=rotation", "-of", "json", path])
    s = json.loads(out)["streams"][0]
    w, h = s["width"], s["height"]
    rot = abs(int((s.get("side_data_list") or [{}])[0].get("rotation", 0)))
    return (h, w) if rot in (90, 270) else (w, h)


def duration(path):
    """Container duration; webm from browsers often lacks it, so fall back to a decode pass."""
    try:
        d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                           "-of", "csv=p=0", path]).decode().strip())
        if d > 0:
            return d
    except Exception:
        pass
    r = subprocess.run(["ffmpeg", "-nostdin", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
    import re
    t = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr)[-1]
    return int(t[0]) * 3600 + int(t[1]) * 60 + float(t[2])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw"); ap.add_argument("out")
    ap.add_argument("--kind", choices=["mobile", "desktop"], required=True)
    ap.add_argument("--label", required=True); ap.add_argument("--sub", default="")
    ap.add_argument("--key-color", default="",
                    help="latar warna solid untuk Chroma Key (mis. FF00FF), tanpa bayangan; keluaran .mp4")
    ap.add_argument("--transparent", action="store_true",
                    help="latar transparan: keluaran .webm VP9 dengan alpha (bingkai + label tetap ada)")
    a = ap.parse_args()
    iw, ih = probe(a.raw)
    os.makedirs(ASSETS, exist_ok=True)
    bgp = os.path.join(ASSETS, "bg.png")
    if not os.path.exists(bgp):
        background(bgp)
    fp, mp, sx, sy, sw, sh = device(a.kind, iw, ih, shadow=not a.key_color)
    if a.kind == "mobile":
        pill_y, sub_y = 34, H - 30
    else:
        pill_y, sub_y = sy - 46 - 90, sy + sh + 56
    lp = labels(a.label, a.sub, a.kind, pill_y, sub_y, solid=a.transparent or bool(a.key_color))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    fmt = "rgb" if a.transparent else "auto"
    final = "format=yuva420p" if a.transparent else "format=yuv420p"
    fc = (f"[1:v]fps=30,scale={sw}:{sh}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={sw}:{sh}:(ow-iw)/2:(oh-ih)/2:color=0x0b1114,format=rgba[v];"
          f"[3:v]format=gray[m];[v][m]alphamerge[vm];"
          f"[0:v]format=rgba[bg];[bg][vm]overlay={sx}:{sy}:shortest=1:format={fmt}[a];"
          f"[a][2:v]overlay=0:0:format={fmt}[b];[b][4:v]overlay=0:0:format={fmt},{final}[o]")
    if a.transparent:
        bg_in = ["-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r=30,format=rgba"]
    elif a.key_color:
        bg_in = ["-f", "lavfi", "-i", f"color=c=0x{a.key_color}:s={W}x{H}:r=30"]
    else:
        bg_in = ["-loop", "1", "-framerate", "30", "-i", bgp]
    enc = (["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-row-mt", "1",
            "-auto-alt-ref", "0", "-deadline", "good", "-cpu-used", "2"] if a.transparent
           else ["-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
    cmd = (["ffmpeg", "-nostdin", "-y", "-v", "error"] + bg_in + ["-i", a.raw,
           "-loop", "1", "-framerate", "30", "-i", fp, "-loop", "1", "-framerate", "30", "-i", mp,
           "-loop", "1", "-framerate", "30", "-i", lp,
           "-filter_complex", fc, "-map", "[o]", "-t", f"{duration(a.raw):.3f}", "-an", "-r", "30"] + enc + [a.out])
    subprocess.check_call(cmd)


if __name__ == "__main__":
    main()
