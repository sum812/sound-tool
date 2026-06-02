"""Hiệu ứng TĨNH rắc lên thumbnail (tuyết, hoa anh đào, lá, đốm sáng).

Tất cả vẽ bằng Pillow, deterministic (seed cố định) -> không ảnh hưởng tốc độ
ghép video (ảnh vẫn tĩnh, vẫn copy thẳng MP3).
"""
import math
import os
import random
import subprocess

import procutil
from PIL import Image, ImageDraw, ImageFilter

EFFECTS = ("snow", "sakura", "leaves", "bokeh")
EFFECT_LABELS = {
    "snow": "Tuyết rơi",
    "sakura": "Hoa anh đào",
    "leaves": "Lá rơi",
    "bokeh": "Đốm sáng bokeh",
}


def _petal(size, color):
    """Vẽ 1 cánh hoa/lá đơn giản (ellipse nghiêng) trên ảnh RGBA nhỏ."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([size * 0.18, size * 0.05, size * 0.82, size * 0.95], fill=color)
    return img.rotate(random.uniform(0, 360), expand=False)


def apply_effects(img, names, log=print):
    """Phủ các hiệu ứng (list tên) lên ảnh RGB. Trả ảnh RGB mới."""
    names = [n for n in (names or []) if n in EFFECTS]
    if not names:
        return img
    rnd = random.Random(1234)
    random.seed(1234)
    W, H = img.size
    canvas = img.convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    for name in names:
        if name == "bokeh":
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            for _ in range(26):
                r = rnd.randint(18, 60)
                x = rnd.randint(0, W); y = rnd.randint(0, H)
                a = rnd.randint(25, 70)
                d.ellipse([x - r, y - r, x + r, y + r],
                          fill=(255, 255, 235, a))
            overlay = Image.alpha_composite(overlay, layer.filter(
                ImageFilter.GaussianBlur(6)))
            continue

        n = 90 if name == "snow" else 55
        for _ in range(n):
            x = rnd.randint(0, W); y = rnd.randint(0, H)
            if name == "snow":
                r = rnd.randint(2, 7)
                a = rnd.randint(120, 235)
                ImageDraw.Draw(overlay).ellipse(
                    [x - r, y - r, x + r, y + r], fill=(255, 255, 255, a))
            else:
                s = rnd.randint(10, 22)
                if name == "sakura":
                    col = (255, rnd.randint(150, 190), rnd.randint(200, 225),
                           rnd.randint(150, 220))
                else:  # leaves
                    col = (rnd.randint(200, 245), rnd.randint(90, 150),
                           rnd.randint(20, 60), rnd.randint(150, 220))
                overlay.alpha_composite(_petal(s, col), (x, y))

    out = Image.alpha_composite(canvas, overlay).convert("RGB")
    log(f"  ❄ Hiệu ứng: {', '.join(EFFECT_LABELS[n] for n in names)}")
    return out


# --------------------------------------------------------------------------- #
# Hiệu ứng ĐỘNG: tạo clip overlay trong suốt, lặp liền mạch (seamless loop).
# --------------------------------------------------------------------------- #
def _sprite(kind, size, color):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == "snow":
        d.ellipse([1, 1, size - 1, size - 1], fill=color)
    else:  # cánh hoa / lá: ellipse thuôn
        d.ellipse([size * 0.2, size * 0.04, size * 0.8, size * 0.96], fill=color)
    return img


def _make_specs(names, W, H, rnd):
    specs = []
    for name in names:
        if name == "bokeh":
            for _ in range(22):
                specs.append(dict(kind="bokeh", x=rnd.randint(0, W),
                                  y=rnd.randint(0, H), r=rnd.randint(16, 52),
                                  cyc=rnd.randint(1, 3), ph=rnd.random()))
            continue
        cnt = 75 if name == "snow" else 48
        for _ in range(cnt):
            if name == "snow":
                sz = rnd.randint(3, 8)
                col = (255, 255, 255, rnd.randint(150, 240))
            elif name == "sakura":
                sz = rnd.randint(12, 24)
                col = (255, rnd.randint(150, 190), rnd.randint(200, 225), 220)
            else:  # leaves
                sz = rnd.randint(12, 24)
                col = (rnd.randint(205, 245), rnd.randint(95, 150),
                       rnd.randint(25, 60), 220)
            specs.append(dict(kind=name, x=rnd.randint(0, W),
                              y0=rnd.uniform(0, H), sz=sz, col=col,
                              passes=rnd.randint(1, 3),
                              drift=rnd.randint(15, 60),
                              dcyc=rnd.randint(1, 2), ph=rnd.random(),
                              rot=rnd.choice([-2, -1, 1, 2])))
    return specs


def make_overlay_clip(names, out_path, ffmpeg_dir=None, size=(1280, 720),
                      fps=15, dur=4, log=print):
    """Tạo clip overlay trong suốt (.mov, qtrle) lặp liền mạch. Trả path/None."""
    names = [n for n in (names or []) if n in EFFECTS]
    if not names:
        return None
    import tempfile
    W, H = size
    span = H + 80
    rnd = random.Random(99)
    specs = _make_specs(names, W, H, rnd)
    nframes = max(2, int(fps * dur))
    tmpdir = tempfile.mkdtemp(prefix="fxframes_")
    for f in range(nframes):
        t = f / nframes
        frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bok = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bok)
        for s in specs:
            if s["kind"] == "bokeh":
                a = int(70 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * s["cyc"] + s["ph"]))))
                r = s["r"]
                bd.ellipse([s["x"] - r, s["y"] - r, s["x"] + r, s["y"] + r],
                           fill=(255, 255, 235, max(0, a)))
                continue
            y = (s["y0"] + s["passes"] * span * t) % span - 40
            x = s["x"] + s["drift"] * math.sin(2 * math.pi * (t * s["dcyc"] + s["ph"]))
            sp = _sprite(s["kind"], s["sz"], s["col"])
            if s["kind"] != "snow":
                sp = sp.rotate(360 * s["rot"] * t, expand=False)
            frame.alpha_composite(sp, (int(x), int(y)))
        if any(s["kind"] == "bokeh" for s in specs):
            frame = Image.alpha_composite(frame, bok.filter(ImageFilter.GaussianBlur(6)))
        frame.save(os.path.join(tmpdir, f"f{f:04d}.png"))

    ff = os.path.join(ffmpeg_dir, "ffmpeg") if ffmpeg_dir else "ffmpeg"
    cmd = [ff, "-y", "-framerate", str(fps),
           "-i", os.path.join(tmpdir, "f%04d.png"),
           "-c:v", "qtrle", "-pix_fmt", "argb", out_path]
    try:
        subprocess.run(cmd, check=True, capture_output=True,
                       **procutil.spawn_kwargs())
        log(f"  ❄ Tạo overlay hiệu ứng: {', '.join(EFFECT_LABELS[n] for n in names)}")
        return out_path
    except subprocess.CalledProcessError as ex:
        err = (ex.stderr or b"").decode("utf-8", "ignore")[-300:]
        log(f"  ⚠ Lỗi tạo overlay hiệu ứng: {err}")
        return None
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
