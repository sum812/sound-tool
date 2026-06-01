"""Nhận diện tracklist (timeline) trên thumbnail rồi xếp lại theo nhiều cột.

Ý tưởng giữ CHỮ GỐC chính xác: OCR chỉ để tìm SỐ thứ tự (01-20) làm mốc dòng
(số luôn đọc đúng), sau đó CẮT nguyên dải pixel của từng dòng từ ảnh gốc -> giữ
đúng kiểu chữ Nhật/Việt, không phụ thuộc độ chính xác OCR phần chữ. Số bị thiếu
được nội suy theo khoảng cách dòng đều. Cuối cùng xếp lại thành N cột.
"""
import re

_ocr = None


def _get_ocr():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def _anchors(img, W, log):
    """Tìm mốc dòng = box chứa số thứ tự 1..20. Trả list dict(num,x,cy,col)."""
    res, _ = _get_ocr()(_to_np(img))
    out = []
    for box, txt, _conf in (res or []):
        m = re.match(r"^\s*(\d{1,2})\s*[.．。、:]?", txt)
        if not m:
            continue
        n = int(m.group(1))
        if not 1 <= n <= 20:
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        out.append(dict(num=n, x=min(xs), cy=(min(ys) + max(ys)) / 2,
                        col=0 if min(xs) < W * 0.5 else 1))
    # mỗi số giữ box trái nhất
    uniq = {}
    for a in sorted(out, key=lambda a: a["x"]):
        uniq.setdefault(a["num"], a)
    return sorted(uniq.values(), key=lambda a: a["num"])


def _to_np(pil_img):
    import numpy as np
    return np.array(pil_img.convert("RGB"))


def _interp(anchors):
    """Nội suy các số bị OCR bỏ sót trong từng cột."""
    filled = {a["num"]: a for a in anchors}
    for col in (0, 1):
        arr = sorted((a for a in anchors if a["col"] == col), key=lambda a: a["num"])
        for i in range(len(arr) - 1):
            gap = arr[i + 1]["num"] - arr[i]["num"]
            for k in range(1, gap):
                t = k / gap
                num = arr[i]["num"] + k
                filled.setdefault(num, dict(
                    num=num, col=col,
                    x=arr[i]["x"] * (1 - t) + arr[i + 1]["x"] * t,
                    cy=arr[i]["cy"] * (1 - t) + arr[i + 1]["cy"] * t))
    return sorted(filled.values(), key=lambda a: a["num"])


def _row_height(anchors, col):
    import numpy as np
    ys = sorted(a["cy"] for a in anchors if a["col"] == col)
    d = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
    return int(np.median(d)) if d else 52


def _strip(img, a, W, H, rh):
    """Cắt 1 dải dòng + tách nền tối + bỏ mảnh người (mảng lớn), giữ nét chữ."""
    import cv2
    import numpy as np
    from PIL import Image
    h = rh
    x1 = max(0, int(a["x"]) - 6)
    x2 = int(W * 0.5) if a["col"] == 0 else W
    y1 = max(0, int(a["cy"] - h * 0.46))
    y2 = min(H, int(a["cy"] + h * 0.46))
    crop = np.array(img.crop((x1, y1, x2, y2)).convert("RGBA"))
    lum = crop[..., :3].max(axis=2)
    al = np.clip((lum.astype(int) - 85) * 3, 0, 255).astype("uint8")
    binm = (al > 80).astype("uint8")
    nn, lab, st, _ = cv2.connectedComponentsWithStats(binm, 8)
    for i in range(1, nn):
        if st[i, cv2.CC_STAT_AREA] > 1600 or st[i, cv2.CC_STAT_HEIGHT] >= (y2 - y1) * 0.95:
            al[lab == i] = 0
    crop[..., 3] = al
    return Image.fromarray(crop, "RGBA")


def build_block(original_path, size, ncols=3, log=print):
    """Tạo khối tracklist xếp `ncols` cột, kích thước `size` (w,h), nền trong suốt.

    Trả (PIL RGBA, số_dòng) hoặc (None, 0) nếu không nhận ra tracklist.
    """
    try:
        import cv2  # noqa: F401
        from PIL import Image
    except ImportError:
        return None, 0
    try:
        img = Image.open(original_path).convert("RGB")
    except Exception:  # noqa: BLE001
        return None, 0
    W, H = img.size
    try:
        anchors = _anchors(img, W, log)
    except Exception as ex:  # noqa: BLE001
        log(f"  ⚠ OCR tracklist lỗi: {ex}")
        return None, 0
    if len(anchors) < 6:
        return None, 0  # không giống thumbnail có tracklist
    anchors = _interp(anchors)
    rh = {0: _row_height(anchors, 0), 1: _row_height(anchors, 1)}
    strips = [(a["num"], _strip(img, a, W, H, rh[a["col"]])) for a in anchors]
    strips.sort(key=lambda s: s[0])

    bw, bh = size
    per = (len(strips) + ncols - 1) // ncols
    colw = bw // ncols
    rowh = bh // per
    block = Image.new("RGBA", size, (0, 0, 0, 0))
    for i, (_num, s) in enumerate(strips):
        col, row = divmod(i, per)
        sc = min((colw - 16) / s.width, (rowh - 6) / s.height, 1.4)
        s2 = s.resize((max(1, int(s.width * sc)), max(1, int(s.height * sc))))
        x = col * colw + 8
        y = row * rowh + (rowh - s2.height) // 2
        block.alpha_composite(s2, (x, y))
    log(f"  📋 Tracklist: {len(strips)} mục -> {ncols} cột.")
    return block, len(strips)
