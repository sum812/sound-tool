"""Làm mới thumbnail KHÔNG cần AI diffusion (ComfyUI/FLUX).

Quy trình:
  1. Tách chủ thể (người/vật nổi bật) khỏi nền bằng rembg (model nhẹ, chạy CPU).
  2. Nếu có chủ thể rõ -> đặt lên NỀN MỚI (gradient/blur/đơn sắc) + viền/đổ bóng,
     rồi VẼ LẠI tiêu đề bằng font đậm, màu tươi, có viền tối -> dễ đọc.
  3. Nếu không có chủ thể rõ (vd thumbnail lyric) -> fallback: giữ ảnh gốc, tăng
     tương phản/độ tươi + phủ tối nhẹ + vẽ dải tiêu đề.
  4. Luôn xuất 1280x720 (chuẩn YouTube 16:9).

Chỉ phụ thuộc: rembg (+onnxruntime CPU), Pillow, numpy. KHÔNG cần GPU.
"""
import hashlib
import os
import re
import sys
from contextlib import contextmanager

from PIL import (
    Image,
    ImageDraw,
    ImageEnhance,
    ImageFilter,
    ImageFont,
    ImageOps,
)

CANVAS = (1280, 720)
MODEL = "u2net_human_seg"  # tách người sạch, không dính chữ/logo gốc

# Các kiểu nền gradient (key -> cặp màu c1,c2). UI cho chọn theo tên.
GRADIENTS = {
    "grad_orange_pink": ((255, 81, 47), (221, 36, 118)),   # cam -> hồng
    "grad_blue_purple": ((36, 52, 190), (150, 40, 165)),   # xanh dương -> tím
    "grad_teal":        ((0, 176, 155), (90, 210, 225)),   # xanh ngọc
    "grad_red_black":   ((200, 22, 34), (22, 22, 26)),     # đỏ -> đen (drama)
    "grad_gold":        ((247, 151, 30), (255, 210, 0)),   # vàng -> cam
    "grad_green":       ((0, 158, 76), (130, 200, 46)),    # xanh lá
}
# Khi chọn "tự động": đổi tông theo hash tiêu đề -> mỗi video một màu.
PALETTES = list(GRADIENTS.values())

_session = None


# --------------------------------------------------------------------------- #
def _ensure_pymatting_metadata():
    """PyInstaller có thể bỏ sót dist-info của pymatting trong bản .exe Windows.

    `pymatting` chỉ đọc version từ metadata để gán `__version__`; nếu metadata
    bị thiếu thì rembg import sẽ nổ dù code chạy bình thường. Shim này chỉ can
    thiệp khi đúng lỗi đó xảy ra.
    """
    try:
        import importlib.metadata as importlib_metadata
    except ImportError:
        return
    try:
        importlib_metadata.version("pymatting")
        return
    except importlib_metadata.PackageNotFoundError:
        pass
    except Exception:  # noqa: BLE001
        return
    if getattr(importlib_metadata, "_soundtool_pymatting_shim", False):
        return

    original_version = importlib_metadata.version

    def _version(name):
        if name == "pymatting":
            try:
                return original_version(name)
            except importlib_metadata.PackageNotFoundError:
                return "0"
        return original_version(name)

    importlib_metadata.version = _version
    importlib_metadata._soundtool_pymatting_shim = True


@contextmanager
def _silent_pooch_progress():
    """rembg tải model qua pooch+tqdm; app GUI Windows không có stderr hợp lệ."""
    try:
        import pooch
    except ImportError:
        yield
        return

    original_retrieve = pooch.retrieve

    def _retrieve(*args, **kwargs):
        kwargs["progressbar"] = False
        return original_retrieve(*args, **kwargs)

    pooch.retrieve = _retrieve
    try:
        yield
    finally:
        pooch.retrieve = original_retrieve


def _base_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _font(size):
    # (đường dẫn, index trong file .ttc). Noto Sans CJK JP phủ cả Latin/Việt + CJK
    # + kana -> 1 font dùng cho mọi ngôn ngữ (tránh ô vuông với tiêu đề Nhật/Trung).
    candidates = [
        (os.path.join(_base_dir(), "assets", "font.ttc"), 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
        ("C:\\Windows\\Fonts\\YuGothB.ttc", 0),
        ("C:\\Windows\\Fonts\\msgothic.ttc", 0),
        ("C:\\Windows\\Fonts\\arialbd.ttf", 0),
    ]
    for path, idx in candidates:
        try:
            if os.path.exists(path):
                return ImageFont.truetype(path, size, index=idx)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


def _hex_rgb(value, default):
    s = (value or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return default


_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF"
    "⬀-⯿←-⇿✀-➿️‍]"
)


def _clean_title(text):
    text = _EMOJI.sub("", text or "")
    # Cắt phần mô tả/tên kênh phía sau các dấu phân tách phổ biến, giữ phần tiêu
    # đề chính (vd "ナイツ 傑作漫才#10【睡眠用…】" -> "ナイツ 傑作漫才#10";
    # "Tiêu đề | Channel" -> "Tiêu đề").
    for sep in ("|", "｜", "【", "（", "(", "["):
        if sep in text:
            text = text.split(sep, 1)[0]
    text = re.sub(r"\s+", " ", text).strip(" |-–—·•_")
    return text


def _palette_for(title):
    h = int(hashlib.md5((title or "x").encode("utf-8")).hexdigest(), 16)
    return PALETTES[h % len(PALETTES)]


# --------------------------------------------------------------------------- #
def _get_session():
    global _session
    if _session is None:
        _ensure_pymatting_metadata()
        from rembg import new_session
        with _silent_pooch_progress():
            _session = new_session(MODEL)
    return _session


def _face_crop(img_rgb):
    """Cắt ảnh quanh vùng MẶT NGƯỜI để loại danh sách chữ ở 2 mép (kiểu thumbnail
    podcast). Không thấy mặt -> trả None (giữ nguyên ảnh).
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    try:
        clf = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        gray = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)
        faces = clf.detectMultiScale(gray, 1.1, 6, minSize=(60, 60))
    except Exception:  # noqa: BLE001
        return None
    if len(faces) == 0:
        return None
    W, H = img_rgb.size
    fw = max(w for (_, _, w, _) in faces)
    x1 = min(x for (x, _, _, _) in faces) - int(0.35 * fw)
    x2 = max(x + w for (x, _, w, _) in faces) + int(0.35 * fw)
    y1 = min(y for (_, y, _, _) in faces) - int(0.7 * fw)
    return (max(0, x1), max(0, y1), min(W, x2), H)  # xuống hết đáy để lấy thân


def _cut_subject(img_rgb):
    """Trả ảnh RGBA chỉ còn chủ thể (nền trong suốt)."""
    from rembg import remove
    return remove(img_rgb.convert("RGBA"), session=_get_session())


def _clean_subject_mask(rgba):
    """Giữ các mảng chủ thể LỚN (người), bỏ mảng nhỏ rời rạc (chữ/logo bị dính).

    rembg đôi khi giữ lại vùng chữ sáng nằm sát người -> lọc bằng connected
    components: chỉ giữ những vùng đủ lớn so với vùng lớn nhất.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return rgba
    arr = np.array(rgba)
    alpha = arr[..., 3]
    # Chữ/logo bị dính thường MỜ (alpha ~40-128), còn người thì ĐẶC (alpha>128).
    # -> Tìm vùng đặc (>=200) làm "lõi", chỉ giữ các lõi LỚN (người), rồi giãn nhẹ
    # để lấy lại viền mềm. Vùng chữ mờ không nằm trong lõi nên bị loại.
    solid = (alpha >= 200).astype("uint8")
    n, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if n <= 1:
        return rgba
    areas = stats[1:, cv2.CC_STAT_AREA]
    floor = max(0.12 * int(areas.max()), 0.004 * alpha.size)
    keep = [i + 1 for i, a in enumerate(areas) if a >= floor]
    if not keep:
        return rgba
    core = np.isin(labels, keep).astype("uint8")
    # Giãn lõi để phủ phần viền bán trong suốt của người (không chạm tới chữ ở xa).
    core = cv2.dilate(core, np.ones((9, 9), "uint8"), iterations=2)
    final_mask = (core > 0) & (alpha > 20)
    arr[..., 3] = np.where(final_mask, alpha, 0).astype("uint8")
    return Image.fromarray(arr, "RGBA")


def _coverage(rgba):
    import numpy as np
    alpha = np.asarray(rgba.split()[-1])
    return float((alpha > 128).mean())


# --------------------------------------------------------------------------- #
def _gradient(size, c1, c2):
    import numpy as np
    w, h = size
    t = (np.linspace(0, 1, w)[None, :] * 0.5 + np.linspace(0, 1, h)[:, None] * 0.5)
    arr = np.empty((h, w, 3), np.uint8)
    for i in range(3):
        arr[..., i] = (c1[i] + (c2[i] - c1[i]) * t).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def _make_bg(style, original_rgb, title):
    if style == "blur":
        bg = ImageOps.fit(original_rgb, CANVAS, Image.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(30))
        bg = ImageEnhance.Brightness(bg).enhance(0.62)
        return ImageEnhance.Color(bg).enhance(1.25)
    if style in GRADIENTS:
        c1, c2 = GRADIENTS[style]
    else:  # 'grad_auto' hoặc không rõ -> đổi tông theo tiêu đề
        c1, c2 = _palette_for(title)
    return _gradient(CANVAS, c1, c2)


def _bottom_shade():
    import numpy as np
    w, h = CANVAS
    a = np.clip((np.linspace(0, 1, h) - 0.35) / 0.65, 0, 1)[:, None] * 200
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., 3] = np.repeat(a.astype(np.uint8), w, axis=1)
    return Image.fromarray(arr, "RGBA")


# --------------------------------------------------------------------------- #
def _wrap(draw, text, font, max_w):
    # Tách theo từ; với chữ CJK (ít/không có dấu cách) thì từ quá dài sẽ được
    # tách tiếp theo từng ký tự để vẫn vừa khung.
    lines, cur = [], ""
    for w in text.split():
        while draw.textlength(w, font=font) > max_w and len(w) > 1:
            cut = len(w)
            while cut > 1 and draw.textlength(w[:cut], font=font) > max_w:
                cut -= 1
            piece = w[:cut]
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(piece)
            w = w[cut:]
        test = (cur + " " + w).strip()
        if not cur or draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit_text(draw, text, max_w, max_h, max_size=120, min_size=38):
    for size in range(max_size, min_size - 1, -6):
        font = _font(size)
        lines = _wrap(draw, text, font, max_w)
        line_h = size * 1.18
        if line_h * len(lines) <= max_h and all(
            draw.textlength(ln, font=font) <= max_w for ln in lines
        ):
            return font, lines, line_h, size
    font = _font(min_size)
    return font, _wrap(draw, text, font, max_w), min_size * 1.18, min_size


def _draw_block(img, text, fill, area, anchor_top=None):
    """Vẽ tiêu đề (nhiều dòng, có viền tối) trong vùng area=(x,w,max_h)."""
    if not text:
        return
    draw = ImageDraw.Draw(img)
    x, area_w, max_h = area
    font, lines, line_h, size = _fit_text(draw, text, area_w, max_h)
    total = line_h * len(lines)
    y = anchor_top if anchor_top is not None else (CANVAS[1] - total) / 2
    stroke = max(2, size // 11)
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill,
                  stroke_width=stroke, stroke_fill=(12, 12, 12))
        y += line_h


def _place_subject(canvas, subject_rgba):
    """Đặt chủ thể bên phải canvas, có đổ bóng. Trả về x trái của chủ thể."""
    bbox = subject_rgba.getbbox()
    if bbox:
        subject_rgba = subject_rgba.crop(bbox)
    target_h = int(CANVAS[1] * 0.98)
    ratio = target_h / subject_rgba.height
    subj = subject_rgba.resize(
        (max(1, int(subject_rgba.width * ratio)), target_h), Image.LANCZOS
    )
    x = CANVAS[0] - subj.width
    y = CANVAS[1] - target_h

    alpha = subj.split()[-1]
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    blob = Image.new("RGBA", subj.size, (0, 0, 0, 0))
    blob.putalpha(alpha.point(lambda a: int(a * 0.55)))
    shadow.paste(blob, (x + 14, y + 10), blob)
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas.alpha_composite(shadow)
    canvas.alpha_composite(subj.convert("RGBA"), (x, y))
    return x


# --------------------------------------------------------------------------- #
def _layout_subject(original, title, fill, bg_style, subject):
    canvas = _make_bg(bg_style, original, title).convert("RGBA")
    subj_x = _place_subject(canvas, subject)
    text_area_w = max(360, subj_x - 90)
    _draw_block(canvas, title, fill, (50, text_area_w, CANVAS[1] * 0.82))
    return canvas.convert("RGB")


def _layout_postprocess(original, title, fill):
    img = ImageOps.fit(original, CANVAS, Image.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=1)
    img = ImageEnhance.Color(img).enhance(1.18)
    img = ImageEnhance.Contrast(img).enhance(1.1).convert("RGBA")
    img.alpha_composite(_bottom_shade())
    img = img.convert("RGB")
    draw = ImageDraw.Draw(img)
    _, lines, line_h, _ = _fit_text(draw, title, CANVAS[0] - 100,
                                    CANVAS[1] * 0.36, max_size=96)
    _draw_block(img, title, fill, (50, CANVAS[0] - 100, CANVAS[1] * 0.36),
                anchor_top=CANVAS[1] - line_h * len(lines) - 48)
    return img


def _layout_tracklist(original, title, fill, bg_style, subject, cov, block):
    """Bố cục: tiêu đề (trái) + người (phải) ở dải trên, tracklist 3 cột bên dưới."""
    W, H = CANVAS
    canvas = _make_bg(bg_style, original, title).convert("RGBA")
    top_h = int(H * 0.30)
    title_w = W - 100
    if subject is not None and 0.02 <= cov <= 0.95:
        bbox = subject.getbbox()
        s = subject.crop(bbox) if bbox else subject
        th = int(H * 0.42)
        s = s.resize((max(1, int(s.width * th / s.height)), th), Image.LANCZOS)
        px = W - s.width - 8
        canvas.alpha_composite(s.convert("RGBA"), (px, 0))
        title_w = max(360, px - 70)
    _draw_block(canvas, title, fill, (50, title_w, top_h * 0.95), anchor_top=18)
    canvas.alpha_composite(block, (40, top_h))
    return canvas.convert("RGB")


def regenerate(original_path, out_path, title="", bg_style="gradient",
               text_color="", keep_tracklist=False, effects=None, log=print):
    """Làm mới thumbnail -> lưu ra out_path (1280x720 .jpg). Trả out_path/None."""
    if not (original_path and os.path.exists(original_path)):
        log("  ⚠ Không có ảnh gốc để làm thumbnail.")
        return None

    fill = _hex_rgb(text_color, (255, 215, 0))  # vàng tươi mặc định
    clean = _clean_title(title)
    original = Image.open(original_path).convert("RGB")

    try:
        crop = _face_crop(original)              # loại danh sách chữ 2 mép
        src = original.crop(crop) if crop else original
        subject = _cut_subject(src)
        subject = _clean_subject_mask(subject)   # bỏ chữ/logo nhỏ còn dính
        cov = _coverage(subject)
    except Exception as ex:  # noqa: BLE001
        log(f"  ⚠ Tách nền lỗi ({ex}) — dùng chế độ hậu kỳ ảnh gốc.")
        subject, cov = None, 0.0

    block = None
    if keep_tracklist:
        try:
            import tracklist
            block, _ = tracklist.build_block(
                original_path, (CANVAS[0] - 80, int(CANVAS[1] * 0.66)),
                ncols=3, log=log)
        except ImportError:
            log("  ⚠ Thiếu module tracklist — bỏ qua giữ tracklist.")

    has_subject = subject is not None and 0.04 <= cov <= 0.92
    if block is not None:
        result = _layout_tracklist(original, clean, fill, bg_style, subject, cov, block)
    elif has_subject:
        log(f"  Tách được chủ thể ({cov*100:.0f}% ảnh) — dựng nền mới.")
        result = _layout_subject(original, clean, fill, bg_style, subject)
    else:
        log("  Không có chủ thể rõ — hậu kỳ ảnh gốc + dải tiêu đề.")
        result = _layout_postprocess(original, clean, fill)

    if effects:
        try:
            import effects as _fx
            result = _fx.apply_effects(result, effects, log=log)
        except ImportError:
            log("  ⚠ Thiếu module effects.")

    result.save(out_path, quality=92)
    log(f"  🖼  Đã tạo thumbnail mới: {os.path.basename(out_path)}")
    return out_path
