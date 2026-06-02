"""Ghép một ảnh tĩnh + file MP3 thành video MP4 (dùng cho YouTube)."""
import os
import subprocess


def _ffmpeg(ffmpeg_dir, name="ffmpeg"):
    return os.path.join(ffmpeg_dir, name) if ffmpeg_dir else name


def _spawn_kwargs():
    """Ẩn cửa sổ console của ffmpeg khi app GUI chạy trên Windows."""
    if os.name != "nt":
        return {}
    kwargs = {}
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if create_no_window:
        kwargs["creationflags"] = create_no_window
    startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
    startf_flag = getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
    sw_hide = getattr(subprocess, "SW_HIDE", 0)
    if startupinfo_cls is not None and startf_flag:
        info = startupinfo_cls()
        info.dwFlags |= startf_flag
        info.wShowWindow = sw_hide
        kwargs["startupinfo"] = info
    return kwargs


def _looks_like_clean_stop(returncode, stderr, out_path):
    """Một số build ffmpeg trên Windows trả mã thoát lạ khi `-shortest` kết thúc.

    Nếu stderr ghi rõ "Exiting normally, received signal 15" và file đầu ra đã
    được đóng xong, coi đây là thành công để không báo lỗi giả.
    """
    if returncode == 0:
        return True
    if not (out_path and os.path.exists(out_path)):
        return False
    try:
        if os.path.getsize(out_path) <= 0:
            return False
    except OSError:
        return False
    msg = (stderr or "").lower()
    return "exiting normally, received signal 15" in msg


def make_video(image_path, audio_path, out_path, ffmpeg_dir=None,
               size="1280x720", effects=None, log=print):
    """Tạo video MP4 từ 1 ảnh tĩnh + nhạc/lời nói.

    - Ảnh được scale vừa khung `size`, thêm viền đen nếu lệch tỉ lệ.
    - Độ dài video = độ dài audio (-shortest).
    - Video H.264 (ảnh tĩnh, fps thấp) + COPY thẳng audio MP3 -> rất nhanh,
      kể cả với audio dài vài tiếng. Tương thích YouTube.
    Trả về out_path nếu thành công, None nếu lỗi.
    """
    if not (image_path and os.path.exists(image_path)):
        log("  ⚠ Không có ảnh để ghép video.")
        return None
    if not (audio_path and os.path.exists(audio_path)):
        log("  ⚠ Không có file audio để ghép video.")
        return None

    w, h = size.split("x")
    scalepad = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    ff = _ffmpeg(ffmpeg_dir)

    # Tạo overlay hiệu ứng động (nếu có). Lỗi -> quay về video tĩnh.
    overlay = None
    if effects:
        try:
            import effects as _fx
            overlay = _fx.make_overlay_clip(
                effects, out_path + ".fxov.mov", ffmpeg_dir=ffmpeg_dir,
                size=(int(w), int(h)), fps=15, dur=4, log=log)
        except ImportError:
            pass

    if overlay:
        # Có hiệu ứng động: phải ENCODE lại video (không copy được) -> chậm hơn.
        # 15fps cho audio dài để cân bằng mượt/tốc độ. Audio vẫn copy.
        fc = (f"[0:v]{scalepad}[bg];"
              f"[bg][1:v]overlay=shortest=0,format=yuv420p[v]")
        cmd = [
            ff, "-y", "-nostdin",
            "-loop", "1", "-framerate", "15", "-i", image_path,
            "-stream_loop", "-1", "-i", overlay,
            "-i", audio_path,
            "-filter_complex", fc, "-map", "[v]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "25",
            "-pix_fmt", "yuv420p", "-r", "15", "-g", "150",
            "-c:a", "copy", "-shortest", "-movflags", "+faststart",
            out_path,
        ]
        log("  Đang ghép video kèm hiệu ứng động (encode lại, sẽ lâu hơn)...")
    else:
        # Ảnh TĨNH + audio dài: fps thấp + GOP lớn + COPY thẳng MP3 -> rất nhanh.
        cmd = [
            ff, "-y", "-nostdin",
            "-loop", "1", "-framerate", "2", "-i", image_path,
            "-i", audio_path,
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage",
            "-crf", "26", "-pix_fmt", "yuv420p",
            "-vf", scalepad + ",format=yuv420p", "-g", "240",
            "-c:a", "copy", "-shortest", "-movflags", "+faststart",
            out_path,
        ]
        log("  Đang ghép ảnh + audio thành video...")
    res = subprocess.run(
        cmd, check=False, capture_output=True, text=True, **_spawn_kwargs()
    )
    if overlay and os.path.exists(overlay):
        try:
            os.remove(overlay)
        except OSError:
            pass
    err = (res.stderr or "").strip()
    if _looks_like_clean_stop(res.returncode, err, out_path):
        if res.returncode != 0:
            log("  ⚠ ffmpeg kết thúc kiểu signal 15 nhưng video đã xuất xong; vẫn dùng file tạo được.")
        log(f"  🎬 Đã xuất video: {os.path.basename(out_path)}")
        return out_path
    if err:
        err = "\n".join(err.splitlines()[-8:])
    else:
        err = f"ffmpeg exited with code {res.returncode}"
    log(f"  ⚠ Lỗi ffmpeg khi ghép video: {err}")
    return None
