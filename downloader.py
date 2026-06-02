"""Worker chạy trên luồng riêng (QThread) để liệt kê và tải audio bằng yt-dlp.

Phát signal log/progress/finished về cho GUI để cập nhật realtime mà không treo UI.
"""
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from PySide6.QtCore import QThread, Signal

try:
    from yt_dlp import YoutubeDL
except ImportError:  # yt-dlp chưa cài
    YoutubeDL = None

# CHỈ dùng cho bước LẤY LƯỢT XEM (metadata, không tải file): player client
# "android" nhẹ và tránh lỗi "Sign in to confirm you're not a bot" khi quét nhiều
# video. KHÔNG dùng cho bước tải vì android không cấp luồng audio-only.
YT_VIEWCOUNT_EXTRACTOR_ARGS = {"youtube": {"player_client": ["android"]}}

# yt-dlp 2026 cần "EJS challenge solver" (tải 1 lần từ GitHub, cache lại) + JS
# runtime (deno) để giải mã chữ ký format YouTube. Thiếu nó -> "format not
# available"/chỉ còn ảnh. Bật remote_components để yt-dlp tự tải solver script.
YT_REMOTE_COMPONENTS = {"ejs:github"}


def _ensure_js_runtime_on_path():
    """Đưa deno (JS runtime) vào PATH để yt-dlp tự tìm thấy (kể cả bản exe)."""
    cur = os.environ.get("PATH", "")
    cands = [os.path.expanduser("~/.deno/bin"), "/usr/local/bin",
             os.path.expanduser("~/.local/bin")]
    if getattr(sys, "frozen", False):
        cands.insert(0, getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    for p in cands:
        if p and os.path.isdir(p) and p not in cur.split(os.pathsep):
            os.environ["PATH"] = p + os.pathsep + cur
            cur = os.environ["PATH"]


_ensure_js_runtime_on_path()


def has_js_runtime():
    """yt-dlp cần JS runtime (deno/node/bun) để giải mã format YouTube."""
    return any(shutil.which(x) for x in ("deno", "node", "bun", "qjs"))


def cookie_opts(browser):
    """Trả về dict tuỳ chọn cookie cho yt-dlp (đọc cookie từ trình duyệt).

    YouTube ngày càng chặn bot ('Sign in to confirm you're not a bot'); dùng
    cookie của trình duyệt đã ĐĂNG NHẬP YouTube sẽ vượt qua được.
    """
    b = (browser or "").strip().lower()
    return {"cookiesfrombrowser": (b,)} if b else {}


def resolve_cookies(browser, log=print):
    """Kiểm tra đọc được cookie trình duyệt không; nếu KHÔNG thì bỏ qua (không lỗi).

    Trên Windows, Chrome 127+ mã hoá cookie (App-Bound Encryption) nên yt-dlp
    thường không đọc được -> trả "" để chạy tiếp KHÔNG dùng cookie, thay vì làm
    đổ cả thao tác với 'failed to load cookies'.
    """
    b = (browser or "").strip()
    if not b:
        return ""
    try:
        from yt_dlp.cookies import extract_cookies_from_browser

        class _Silent:
            def debug(self, *a, **k):
                pass
            info = warning = error = debug

        extract_cookies_from_browser(b, logger=_Silent())
        return b
    except Exception as ex:  # noqa: BLE001
        tail = (str(ex).strip().splitlines() or [str(ex)])[-1][:120]
        log(f"  ⚠ Không đọc được cookie '{b}' ({tail}). Tiếp tục KHÔNG dùng "
            "cookie. (Windows: Chrome 127+ mã hoá cookie nên thường không đọc "
            "được — có thể bỏ qua, hoặc thử Firefox.)")
        return ""


def friendly_error(msg):
    """Đổi lỗi yt-dlp khó hiểu thành gợi ý tiếng Việt cho người dùng."""
    low = (msg or "").lower()
    if "not a bot" in low or "sign in to confirm" in low:
        return ("YouTube chặn bot. Hãy chọn 'Cookie trình duyệt' = trình duyệt "
                "mà bạn ĐÃ đăng nhập YouTube (vd Chrome), rồi thử lại.")
    if "429" in low or "too many requests" in low:
        return ("Bị giới hạn tần suất (HTTP 429). Đợi vài phút rồi thử lại, "
                "và nên bật 'Cookie trình duyệt'.")
    if "requested format is not available" in low:
        return ("Không lấy được luồng audio (thiếu JS runtime 'deno' hoặc bị "
                "YouTube giới hạn). Cài deno và/hoặc bật 'Cookie trình duyệt'.")
    return "\n".join((msg or "").strip().splitlines()[-3:])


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


def _skip_live_filter(info):
    """match_filter cho yt-dlp: bỏ qua video đang phát/sắp phát trực tiếp.

    Trả về chuỗi lý do (=> bỏ qua) hoặc None (=> tải bình thường).
    """
    if info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        return "Bỏ qua: video đang/sắp phát trực tiếp (livestream)."
    return None


class ListWorker(QThread):
    """Liệt kê TOÀN BỘ video của kênh (đã sắp xếp) để user tự chọn video tải.

    Tách riêng khỏi DownloadWorker: bước này có thể chậm (nhất là 'popular' phải
    lấy lượt xem của mọi video), nên chạy nền và trả danh sách về cho GUI.
    """
    log = Signal(str)
    listed = Signal(list)     # danh sách entry (dict) đã sắp xếp
    failed = Signal(str)

    def __init__(self, channel_url, sort_mode, cookies_browser=""):
        super().__init__()
        self.channel_url = channel_url
        self.sort_mode = sort_mode    # 'newest' | 'popular' | 'oldest'
        self.cookies_browser = cookies_browser
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        if YoutubeDL is None:
            self.failed.emit("Chưa cài đặt yt-dlp (pip install yt-dlp).")
            return
        try:
            self.cookies_browser = resolve_cookies(
                self.cookies_browser, self.log.emit)
            if self.sort_mode == "popular":
                ordered = self._popular_videos()
            else:
                entries = self._list_videos()
                ordered = (list(reversed(entries))
                           if self.sort_mode == "oldest" else entries)
            if self._cancel:
                self.failed.emit("Đã hủy.")
                return
            if not ordered:
                self.failed.emit("Không tìm thấy video nào trong kênh.")
                return
            self.listed.emit(ordered)
        except Exception as ex:  # noqa: BLE001
            self.failed.emit(friendly_error(str(ex)))

    def _list_videos(self):
        url = normalize_channel_url(self.channel_url)
        self.log.emit(f"Đang lấy danh sách video từ: {url}")
        opts = {
            "extract_flat": "in_playlist",
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            **cookie_opts(self.cookies_browser),
        }
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        entries = [e for e in (info.get("entries") or []) if e]
        self.log.emit(f"Tìm thấy {len(entries)} video.")
        return entries

    def _channel_id(self):
        """Lấy channel_id (rẻ) để dựng playlist 'popular uploads'."""
        url = normalize_channel_url(self.channel_url)
        opts = {
            "extract_flat": "in_playlist", "skip_download": True,
            "quiet": True, "no_warnings": True, "ignoreerrors": True,
            "playlistend": 1, **cookie_opts(self.cookies_browser),
        }
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
        return info.get("channel_id")

    def _popular_videos(self):
        """Lấy video PHỔ BIẾN qua playlist 'popular uploads' (UULP...) của kênh.

        Playlist này đã sắp theo lượt xem giảm dần và kèm view_count, chỉ tốn 1
        request -> KHÔNG quét từng video nên tránh bị YouTube chặn (429/bot).
        YouTube giới hạn playlist này ở ~200 video phổ biến nhất.
        """
        cid = self._channel_id()
        if self._cancel:
            return []
        if cid and len(cid) > 2:
            pid = "UULP" + cid[2:]
            self.log.emit("Đang lấy danh sách video phổ biến (top theo view)...")
            opts = {
                "extract_flat": "in_playlist", "skip_download": True,
                "quiet": True, "no_warnings": True, "ignoreerrors": True,
                **cookie_opts(self.cookies_browser),
            }
            try:
                with YoutubeDL(opts) as ydl:
                    p = ydl.extract_info(
                        f"https://www.youtube.com/playlist?list={pid}",
                        download=False) or {}
                ents = [e for e in (p.get("entries") or []) if e]
                if ents:
                    self.log.emit(
                        f"Tìm thấy {len(ents)} video phổ biến nhất (sắp theo view).")
                    return ents
            except Exception as ex:  # noqa: BLE001
                self.log.emit(f"  ⚠ Không lấy được playlist phổ biến ({ex}).")
        # Fallback: quét lượt xem từng video (chậm + dễ bị giới hạn).
        self.log.emit("Chuyển sang quét lượt xem từng video (chậm hơn)...")
        entries = self._list_videos()
        return self._rank_by_views(entries) if entries else []

    def _rank_by_views(self, entries):
        """Lấy lượt xem của TẤT CẢ video (đa luồng), gán vào entry rồi xếp giảm dần."""
        total = len(entries)
        self.log.emit(
            f"Đang phân tích lượt xem của {total} video để xếp hạng phổ biến "
            f"(có thể mất vài chục giây)..."
        )
        views = {}
        done = 0
        ok = 0
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {pool.submit(self._fetch_view_count, e): e for e in entries}
            for fut in as_completed(futures):
                if self._cancel:
                    break
                vid, vc = fut.result()
                views[vid] = vc or 0
                if vc is not None:
                    ok += 1
                done += 1
                if done % 20 == 0 or done == total:
                    self.log.emit(f"  Đã phân tích {done}/{total} video...")
        if ok == 0:
            self.log.emit(
                "  ⚠ Không lấy được lượt xem của video nào (có thể bị YouTube chặn). "
                "Sẽ giữ thứ tự mới nhất."
            )
        elif ok < total:
            self.log.emit(f"  ⚠ Chỉ lấy được lượt xem của {ok}/{total} video.")
        # Gán view_count vào entry để GUI hiển thị.
        for e in entries:
            e["view_count"] = views.get(e.get("id"), 0)
        return sorted(entries, key=lambda e: e.get("view_count", 0), reverse=True)

    def _fetch_view_count(self, entry):
        """Trả về (video_id, view_count) cho 1 video."""
        vid = entry.get("id")
        opts = {
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            "extractor_args": YT_VIEWCOUNT_EXTRACTOR_ARGS,
            **cookie_opts(self.cookies_browser),
        }
        try:
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(
                    f"https://www.youtube.com/watch?v={vid}", download=False
                )
            return vid, (info or {}).get("view_count")
        except Exception:  # noqa: BLE001
            return vid, None


class DownloadWorker(QThread):
    log = Signal(str)
    progress = Signal(int, int)        # (đã xong, tổng)
    finished_signal = Signal(bool, str)  # (thành công?, thông điệp)

    def __init__(self, entries, out_dir,
                 download_thumbnail=False, make_video=False,
                 bg_style="gradient", text_color="",
                 keep_tracklist=False, effects=None,
                 music_dir="", n_songs=0, cookies_browser=""):
        super().__init__()
        self.entries = list(entries)  # danh sách video user đã chọn để tải
        self.out_dir = out_dir
        self.cookies_browser = cookies_browser
        # Tạo video cần có thumbnail -> tự bật tải thumbnail khi tạo video.
        self.make_video = make_video
        self.download_thumbnail = download_thumbnail or make_video
        self.bg_style = bg_style      # 'gradient' | 'blur' | 'solid'
        self.text_color = (text_color or "").strip()
        self.keep_tracklist = keep_tracklist
        self.effects = effects or []
        self.music_dir = music_dir
        self.n_songs = int(n_songs)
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
            selected = self.entries
            if not selected:
                self.finished_signal.emit(False, "Chưa chọn video nào để tải.")
                return
            self.cookies_browser = resolve_cookies(
                self.cookies_browser, self.log.emit)
            total = len(selected)
            os.makedirs(self.out_dir, exist_ok=True)
            if not has_js_runtime():
                self.log.emit(
                    "⚠ Chưa thấy JS runtime (deno). YouTube hiện cần deno để giải "
                    "mã format — nếu tải lỗi 'không lấy được luồng', hãy cài: "
                    "curl -fsSL https://deno.land/install.sh | sh")
            self.log.emit(f"==> Sẽ tải audio của {total} video vào: {self.out_dir}")
            self.progress.emit(0, total)

            ok = 0
            batch_start = time.time()
            for i, entry in enumerate(selected, 1):
                if self._cancel:
                    break
                title = entry.get("title") or entry.get("id") or "video"
                self.log.emit(f"\n[{i}/{total}] {title}")
                t0 = time.time()
                if self._download_one(entry, i):
                    ok += 1
                self.log.emit(f"  ⏱ Tổng video này: {time.time() - t0:.1f}s")
                self.progress.emit(i, total)

            elapsed = time.time() - batch_start
            mm, ss = divmod(int(elapsed), 60)
            if self._cancel:
                self.finished_signal.emit(
                    False, f"Đã hủy. Hoàn tất {ok}/{total} video trong {mm}m{ss:02d}s.")
            else:
                self.finished_signal.emit(
                    True, f"Xong! Đã tải {ok}/{total} video trong {mm}m{ss:02d}s.")
        except Exception as ex:  # noqa: BLE001
            self.finished_signal.emit(False, f"Lỗi: {ex}")
        finally:
            self._cleanup_tmp()

    def _cleanup_tmp(self):
        """Xóa thư mục tạm sau khi xong (chứa file trung gian khi convert)."""
        tmp = os.path.join(self.out_dir, ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------------ #
    def _download_one(self, entry, index=1):
        vid = entry.get("url") or entry.get("webpage_url") or entry.get("id")
        if vid and not str(vid).startswith("http"):
            vid = f"https://www.youtube.com/watch?v={vid}"
        if not vid:
            self.log.emit("  Bỏ qua: không xác định được URL video.")
            return False

        # Mỗi video một thư mục riêng, đánh số từ 01: "01 - <tiêu đề>/".
        folder = f"{index:02d} - %(title).70B"
        opts = {
            # Ưu tiên luồng AUDIO-ONLY (m4a/webm) - tải nhẹ & nhanh, không tải cả video.
            # Chỉ khi không có audio-only mới chịu lấy bản video gộp rồi tách nhạc.
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": os.path.join(folder, "%(title)s.%(ext)s"),
            # File tải/convert trung gian nằm trong .tmp; chỉ file .mp3 cuối cùng
            # mới xuất hiện ở thư mục đích -> user không thấy file lạ lúc convert.
            "paths": {
                "home": self.out_dir,
                "temp": os.path.join(self.out_dir, ".tmp"),
            },
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            "quiet": True,
            "no_warnings": True,
            # ignoreerrors=False để lỗi (vd chặn bot) NỔI lên cho ta báo cho user,
            # thay vì âm thầm trả None rồi tưởng nhầm là thành công.
            "ignoreerrors": False,
            "progress_hooks": [self._hook],
            # Bỏ qua video đang LIVE / sắp phát (stream không có điểm kết thúc,
            # nếu tải sẽ chạy mãi không dừng).
            "match_filter": _skip_live_filter,
            # Bật EJS solver để yt-dlp giải mã chữ ký format (cần JS runtime deno).
            "remote_components": YT_REMOTE_COMPONENTS,
            **cookie_opts(self.cookies_browser),
            # KHÔNG ép player_client=android ở đây: client android chỉ trả về bản
            # video gộp (itag 18) nên sẽ tải cả video. Dùng client mặc định để
            # YouTube cấp luồng audio-only đúng như mong muốn.
        }
        if self.download_thumbnail:
            # Tải kèm ảnh thumbnail và convert sang .jpg cho dễ xem trên Windows.
            opts["writethumbnail"] = True
            opts["postprocessors"].append(
                {"key": "FFmpegThumbnailsConvertor", "format": "jpg"}
            )
        ff = get_ffmpeg_location()
        if ff:
            opts["ffmpeg_location"] = ff

        self._last_pct = -1
        try:
            t = time.time()
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(vid, download=True)
            if self._cancel:
                return False
            # info=None nghĩa là KHÔNG tải được (vd bị match_filter bỏ qua, hoặc
            # YouTube không trả luồng) -> báo lỗi, KHÔNG tính là thành công.
            if not info:
                self.log.emit("  ⚠ Không tải được video (bị bỏ qua hoặc YouTube "
                              "không trả luồng audio).")
                return False
            self.log.emit(f"  ⏱ Tải + tách MP3: {time.time() - t:.1f}s")
            if self.make_video:
                self._make_video(info)
            return True
        except Exception as ex:  # noqa: BLE001
            if self._cancel:
                return False
            self.log.emit("  ❌ Lỗi khi tải: " + friendly_error(str(ex)))
            return False

    def _make_video(self, info):
        """Sau khi tải: làm mới thumbnail (rembg + Pillow) rồi ghép với MP3."""
        if not info:
            return
        mp3_path = None
        for d in (info.get("requested_downloads") or []):
            fp = d.get("filepath")
            if fp and fp.lower().endswith(".mp3"):
                mp3_path = fp
                break
        if not mp3_path or not os.path.exists(mp3_path):
            self.log.emit("  ⚠ Không tìm thấy file MP3 — bỏ qua tạo video.")
            return

        stem = os.path.splitext(mp3_path)[0]
        thumb = stem + ".jpg"
        if not os.path.exists(thumb):
            self.log.emit("  ⚠ Không tìm thấy thumbnail — bỏ qua tạo video.")
            return

        ff = get_ffmpeg_location()
        emit = lambda m: self.log.emit(m)  # noqa: E731
        title = info.get("title") or os.path.basename(stem)

        # Thumbnail mới lưu NGAY cạnh MP3 (đuôi _thumb.jpg) để user xem được,
        # không cất vào .tmp nữa.
        final_thumb = stem + "_thumb.jpg"

        # --- Làm mới thumbnail: tách nền + nền mới + vẽ lại tiêu đề ---
        try:
            import thumb_gen
            t = time.time()
            # Hiệu ứng giờ áp vào VIDEO (động), không rắc lên thumbnail nữa.
            made = thumb_gen.regenerate(
                thumb, final_thumb, title=title,
                bg_style=self.bg_style, text_color=self.text_color,
                keep_tracklist=self.keep_tracklist, log=emit)
            self.log.emit(f"  ⏱ Làm thumbnail: {time.time() - t:.1f}s")
            if not made:
                final_thumb = thumb  # lỗi -> dùng ảnh gốc
        except ImportError:
            self.log.emit("  ⚠ Thiếu module thumb_gen — dùng ảnh gốc.")
            final_thumb = thumb

        # --- Chèn nhạc của user vào ~70-80% (nếu có) -> audio cho video ---
        video_audio = mp3_path
        if self.music_dir and self.n_songs > 0:
            try:
                import audio_mix
                t = time.time()
                combined = os.path.join(self.out_dir, ".tmp",
                                        os.path.basename(stem) + "_mix.mp3")
                os.makedirs(os.path.dirname(combined), exist_ok=True)
                video_audio = audio_mix.insert_songs(
                    mp3_path, info.get("duration"), self.music_dir,
                    self.n_songs, combined, ffmpeg_dir=ff, log=emit)
                self.log.emit(f"  ⏱ Chèn nhạc: {time.time() - t:.1f}s")
            except ImportError:
                self.log.emit("  ⚠ Thiếu module audio_mix.")

        # --- Ghép ảnh + audio thành video MP4 (kèm hiệu ứng động nếu chọn) ---
        try:
            import make_video as mv
            t = time.time()
            mv.make_video(
                final_thumb, video_audio, stem + ".mp4",
                ffmpeg_dir=ff, effects=self.effects, log=emit,
            )
            self.log.emit(f"  ⏱ Ghép video: {time.time() - t:.1f}s")
        except ImportError:
            self.log.emit("  ⚠ Thiếu module make_video — bỏ qua tạo video.")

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
