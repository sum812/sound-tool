# SoundTool

Tool GUI đơn giản để tải **audio (MP3)** từ các video của một kênh YouTube.

Nhập URL kênh (ví dụ `https://www.youtube.com/@channelABC`), chọn cách sắp xếp
và số lượng, tool sẽ tải audio của các video tương ứng.

## Tính năng

- Tải audio theo **Mới nhất / Phổ biến (nhiều view) / Cũ nhất**
- Số lượng: **5 / 10 / 20 / Toàn bộ**
- Thanh tiến trình + vùng log realtime
- Xuất ra **MP3 192kbps**
- Chạy trên **Windows** và **Linux (Ubuntu)**

## Cách dùng nhanh (Windows)

Tải file `SoundTool.exe` ở mục [Releases](../../releases) về và chạy trực tiếp —
**không cần cài Python hay ffmpeg** (ffmpeg đã được nhúng sẵn trong file exe).

## Chạy từ mã nguồn (Linux / Windows / macOS)

Yêu cầu: **Python 3.9+** và **ffmpeg**.

```bash
# 1. Cài ffmpeg
#    Ubuntu:  sudo apt install ffmpeg
#    Windows: tải tại https://www.gyan.dev/ffmpeg/builds/ rồi thêm vào PATH
#    macOS:   brew install ffmpeg

# 2. Cài thư viện Python
pip install -r requirements.txt

# 3. Chạy
python main.py
```

## Build file exe trên máy Windows (tùy chọn)

```powershell
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --windowed --name SoundTool --add-binary "ffmpeg.exe;." main.py
# Kết quả: dist/SoundTool.exe
```

> File `.exe` chính thức được build tự động bằng **GitHub Actions** mỗi khi push
> một tag dạng `v*` (ví dụ `v1.0.0`), xem `.github/workflows/build.yml`.

## Cấu trúc

```
sound-tool/
├── main.py          # Khởi động app
├── ui.py            # Giao diện PySide6
├── downloader.py    # Worker QThread bọc yt-dlp
├── requirements.txt
└── .github/workflows/build.yml   # CI build exe + release
```

## Lưu ý

- Chỉ dùng để tải nội dung bạn có quyền sử dụng; tôn trọng bản quyền và
  Điều khoản dịch vụ của YouTube.
