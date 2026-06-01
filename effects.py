"""Hiệu ứng TĨNH rắc lên thumbnail (tuyết, hoa anh đào, lá, đốm sáng).

Tất cả vẽ bằng Pillow, deterministic (seed cố định) -> không ảnh hưởng tốc độ
ghép video (ảnh vẫn tĩnh, vẫn copy thẳng MP3).
"""
import math
import random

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
