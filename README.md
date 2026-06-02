# SoundTool

Tool GUI đơn giản để tải **audio (MP3)** từ các video của một kênh YouTube, kèm
tuỳ chọn **tạo video YouTube**: tự động làm mới thumbnail (tách nền + nền mới +
vẽ lại tiêu đề) rồi ghép với MP3 thành video `.mp4`.

Nhập URL kênh (ví dụ `https://www.youtube.com/@channelABC`), chọn cách sắp xếp
rồi bấm **Lấy danh sách video**. Tool liệt kê **toàn bộ** video của kênh; bạn
**tích chọn** đúng những video muốn tải rồi bấm **Tải video đã chọn**.

## Tính năng

- Sắp xếp danh sách theo **Mới nhất / Phổ biến (nhiều view) / Cũ nhất**
- Liệt kê **toàn bộ** video kênh, **chọn từng video** bằng checkbox
  (kèm nút *Chọn tất cả / Bỏ chọn*); chế độ "Phổ biến" hiển thị lượt xem
- Thanh tiến trình + vùng log realtime
- Xuất ra **MP3 192kbps** (ưu tiên tải luồng audio-only, không tải cả video)
- Tải kèm **thumbnail** (ảnh bìa .jpg)
- Bỏ qua livestream đang phát
- **Tạo video YouTube**: làm mới thumbnail bằng **rembg + Pillow** (chạy CPU,
  **không cần GPU**, không cần ComfyUI/API key) — tách chủ thể khỏi nền, đặt lên
  nền mới (gradient/blur/đơn sắc), vẽ lại tiêu đề màu tươi cỡ chuẩn 1280×720, rồi
  ghép với MP3 thành `.mp4`. Mỗi thumbnail chỉ mất ~0.2 giây.
- Chạy trên **Windows** và **Linux (Ubuntu)**

---

## Cách dùng nhanh (Windows)

Tải `SoundTool.exe` ở mục [Releases](../../releases) về và chạy trực tiếp —
**không cần cài Python hay ffmpeg** (ffmpeg đã nhúng sẵn trong exe). Lần đầu bật
tính năng tạo video, tool sẽ tự tải model tách nền (~170MB) về máy.

## Chạy từ mã nguồn (Linux / Windows / macOS)

Yêu cầu: **Python 3.9+** và **ffmpeg**.

### Ubuntu

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip ffmpeg

cd sound-tool
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python main.py
```

### Windows (từ mã nguồn)

```powershell
# 1. Cài Python 3.9+ từ https://www.python.org  (tích "Add to PATH")
# 2. Cài ffmpeg: tải tại https://www.gyan.dev/ffmpeg/builds/ rồi thêm bin\ vào PATH

cd sound-tool
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python main.py
```

> Lần đầu dùng tính năng "Tạo video", `rembg` sẽ tự tải model `u2net_human_seg`
> (~170MB) về thư mục `~/.u2net`. Cần mạng cho lần đầu, sau đó chạy offline.

---

## Tạo video hoạt động thế nào

1. **Tải** audio-only → MP3 192kbps + thumbnail gốc (.jpg).
2. **Làm mới thumbnail** (nếu tích "Tạo video"):
   - Phát hiện mặt người để cắt vùng chính, loại danh sách chữ ở 2 mép (kiểu
     thumbnail podcast), rồi `rembg` tách chủ thể khỏi nền.
   - Dựng nền mới theo "Kiểu nền" (Tự động / 6 gradient: Cam→Hồng, Xanh dương→Tím,
     Xanh ngọc, Đỏ→Đen, Vàng→Cam, Xanh lá / Nền mờ từ ảnh gốc).
   - Vẽ lại tiêu đề bằng font đậm, có viền tối, **chọn màu chữ** từ danh sách
     (Vàng / Trắng / Đỏ / Cam / Xanh lá / Xanh dương / Hồng / Đen).
   - **Giữ tracklist (timeline)**: OCR tìm vị trí từng dòng (mốc theo số 01-20,
     nội suy dòng OCR bỏ sót), cắt **pixel gốc** nên giữ đúng chữ Nhật/Việt, rồi
     **xếp lại 3 cột**. Ảnh không có tracklist thì tự bỏ qua.
3b. **Chèn nhạc của bạn** (tuỳ chọn): chọn "Thư mục nhạc" + số bài (2-5). Tool
    chèn ngẫu nhiên các bài vào mốc **~70-80%** của audio trước khi ghép video
    (file MP3 tải về vẫn giữ nguyên bản gốc).
3c. **Hiệu ứng động trong video** (chọn nhiều): Tuyết / Hoa anh đào / Lá rơi /
    Đốm sáng — rơi chuyển động thật. Khi bật, video phải encode lại nên **chậm
    hơn** (chấp nhận được); không bật thì giữ tốc độ ghép cực nhanh.
   - Nếu ảnh không có chủ thể rõ (vd thumbnail lyric) → tự fallback: giữ ảnh gốc +
     tăng tương phản/độ tươi + dải tiêu đề.
3. **Ghép video** ảnh tĩnh + MP3 → `.mp4` 1280×720. Tối ưu cho audio dài: encode
   ở fps thấp + **copy thẳng MP3** (không re-encode) → nhanh kể cả video 2 tiếng.

Mỗi video lưu trong **một thư mục riêng, đánh số từ 01**, gồm: MP3, thumbnail gốc
(`.jpg`), thumbnail mới (`_thumb.jpg`) và video (`.mp4`). Log hiển thị thời gian
từng bước (tải / làm thumbnail / ghép video) và tổng thời gian.

---

## Build file exe trên máy Windows (tùy chọn)

```powershell
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --windowed --name SoundTool --add-binary "ffmpeg.exe;." `
  --add-data "assets;assets" `
  --hidden-import make_video --hidden-import thumb_gen `
  --hidden-import tracklist --hidden-import effects `
  --copy-metadata pymatting `
  --collect-all PIL --collect-all rembg --collect-all onnxruntime `
  --collect-all cv2 --collect-all rapidocr_onnxruntime main.py
# Kết quả: dist/SoundTool.exe
```

> File `.exe` chính thức được build tự động bằng **GitHub Actions** mỗi khi push
> một tag dạng `v*` (ví dụ `v1.1.0`), xem `.github/workflows/build.yml`.

---

## Cấu trúc

```text
sound-tool/
├── main.py           # Khởi động app
├── ui.py             # Giao diện PySide6
├── downloader.py     # Worker QThread: yt-dlp + điều phối tạo video
├── thumb_gen.py      # Làm mới thumbnail: rembg (tách nền) + Pillow (nền + chữ)
├── tracklist.py      # OCR + cắt pixel gốc, xếp lại tracklist theo cột
├── effects.py        # Hiệu ứng động: clip overlay lặp liền mạch (tuyết/hoa/lá/bokeh)
├── audio_mix.py      # Chèn nhạc của user vào ~70-80% audio
├── make_video.py     # Ghép ảnh + audio thành MP4 (tĩnh nhanh / có hiệu ứng động)
├── assets/font.ttc   # Font đậm Noto Sans CJK (vẽ tiêu đề: Việt + Nhật/Trung/Hàn)
├── requirements.txt
└── .github/workflows/build.yml   # CI build exe + release
```

## Bị YouTube chặn? ("Sign in to confirm you're not a bot" / không lấy được luồng)

YouTube hiện chặn các yêu cầu tự động và cần JS runtime để giải mã format:

1. Cài **JS runtime deno** (bắt buộc với YouTube hiện tại):
   `curl -fsSL https://deno.land/install.sh | sh`. Tool tự thêm `~/.deno/bin` vào
   PATH và tải "EJS solver script" từ GitHub (1 lần, cache lại).
2. Chọn **"Cookie trình duyệt"** = trình duyệt **đã đăng nhập YouTube** (vd Chrome)
   để vượt qua chặn bot. Linux cần gói `secretstorage` (có trong requirements).
3. Ưu tiên **"Phổ biến"** (lấy 1 request top theo view) / **"Mới nhất"** để tránh
   bị giới hạn tần suất (HTTP 429).

## Lưu ý

- Chỉ dùng để tải nội dung bạn có quyền sử dụng; tôn trọng bản quyền và
  Điều khoản dịch vụ của YouTube.
