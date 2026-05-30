"""Worker chạy trên luồng riêng (QThread) để liệt kê và tải audio bằng yt-dlp.

Phát signal log/progress/finished về cho GUI để cập nhật realtime mà không treo UI.
"""
import os
import sys

from PySide6.QtCore import QThread, Signal

try:
    from yt_dlp import YoutubeDL
except ImportError:  # yt-dlp chưa cài
    YoutubeDL = None


def get_ffmpeg_location():
    """Trả về thư mục chứa ffmpeg khi chạy bản đóng gói (.exe), ngược lại None.

    Khi đóng gói bằng PyInstaller, ffmpeg.exe được nhúng vào _MEIPASS.
    Khi chạy mã nguồn, trả về None để yt-dlp dùng ffmpeg của hệ thống.
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return None


def normalize_channel_url(url):
    """Chuẩn hoá URL kênh để luôn trỏ tới tab /videos."""
    url = (url or "").strip().rstrip("/")
    if not url:
        return url
    for tab in ("/videos", "/streams", "/shorts", "/featured", "/playlists", "/community"):
        if url.endswith(tab):
            url = url[: -len(tab)]
            break
    return url + "/videos"


class DownloadWorker(QThread):
    log = Signal(str)
    progress = Signal(int, int)        # (đã xong, tổng)
    finished_signal = Signal(bool, str)  # (thành công?, thông điệp)

    def __init__(self, channel_url, sort_mode, count, out_dir):
        super().__init__()
        self.channel_url = channel_url
        self.sort_mode = sort_mode    # 'newest' | 'popular' | 'oldest'
        self.count = int(count)       # 0 = toàn bộ
        self.out_dir = out_dir
        self._cancel = False
        self._last_pct = -1

    def cancel(self):
        self._cancel = True

    # ------------------------------------------------------------------ #
    def run(self):
        if YoutubeDL is None:
            self.finished_signal.emit(False, "Chưa cài đặt yt-dlp (pip install yt-dlp).")
            return
        try:
            entries = self._list_videos()
            if self._cancel:
                self.finished_signal.emit(False, "Đã hủy.")
                return
            if not entries:
                self.finished_signal.emit(False, "Không tìm thấy video nào trong kênh.")
                return

            selected = self._select(entries)
            total = len(selected)
            os.makedirs(self.out_dir, exist_ok=True)
            self.log.emit(f"==> Sẽ tải audio của {total} video vào: {self.out_dir}")
            self.progress.emit(0, total)

            ok = 0
            for i, entry in enumerate(selected, 1):
                if self._cancel:
                    break
                title = entry.get("title") or entry.get("id") or "video"
                self.log.emit(f"\n[{i}/{total}] {title}")
                if self._download_one(entry):
                    ok += 1
                self.progress.emit(i, total)

            if self._cancel:
                self.finished_signal.emit(False, f"Đã hủy. Hoàn tất {ok}/{total} video.")
            else:
                self.finished_signal.emit(True, f"Xong! Đã tải {ok}/{total} video thành MP3.")
        except Exception as ex:  # noqa: BLE001
            self.finished_signal.emit(False, f"Lỗi: {ex}")

    # ------------------------------------------------------------------ #
    def _list_videos(self):
        url = normalize_channel_url(self.channel_url)
        self.log.emit(f"Đang lấy danh sách video từ: {url}")
        opts = {
            "extract_flat": "in_playlist",
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
        }
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        entries = [e for e in (info.get("entries") or []) if e]
        self.log.emit(f"Tìm thấy {len(entries)} video.")
        return entries

    def _select(self, entries):
        if self.sort_mode == "oldest":
            ordered = list(reversed(entries))
        elif self.sort_mode == "popular":
            ordered = sorted(entries, key=lambda e: e.get("view_count") or 0, reverse=True)
        else:  # newest
            ordered = list(entries)
        if self.count > 0:
            ordered = ordered[: self.count]
        return ordered

    def _download_one(self, entry):
        vid = entry.get("url") or entry.get("webpage_url") or entry.get("id")
        if vid and not str(vid).startswith("http"):
            vid = f"https://www.youtube.com/watch?v={vid}"
        if not vid:
            self.log.emit("  Bỏ qua: không xác định được URL video.")
            return False

        opts = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(self.out_dir, "%(title)s.%(ext)s"),
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            "progress_hooks": [self._hook],
        }
        ff = get_ffmpeg_location()
        if ff:
            opts["ffmpeg_location"] = ff

        self._last_pct = -1
        try:
            with YoutubeDL(opts) as ydl:
                ydl.download([vid])
            return True
        except Exception as ex:  # noqa: BLE001
            if self._cancel:
                return False
            self.log.emit(f"  Lỗi khi tải: {ex}")
            return False

    def _hook(self, d):
        if self._cancel:
            raise RuntimeError("cancelled")
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            if total:
                pct = int(done * 100 / total)
                if pct >= self._last_pct + 10:  # log mỗi ~10% để tránh spam
                    self._last_pct = pct
                    spd = (d.get("_speed_str") or "").strip()
                    self.log.emit(f"  Tải: {pct}%  {spd}")
        elif status == "finished":
            self.log.emit("  Đã tải xong, đang chuyển sang MP3...")
