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
               size="1280x720", log=print):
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
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
    )
    ff = _ffmpeg(ffmpeg_dir)
    # Tối ưu cho ảnh TĨNH + audio dài (vd video 2 tiếng):
    # - framerate 2 + KHÔNG ép -r cao  -> chỉ encode ~2 frame/giây thay vì 24
    #   (video 2h: ~14k frame thay vì 172k) -> nhanh hơn nhiều lần.
    # - tune stillimage + ultrafast      -> encode frame tĩnh cực nhanh.
    # - -c:a copy: COPY thẳng MP3, KHÔNG re-encode audio 2h -> gần như tức thì.
    #   (mp3-in-mp4 hợp lệ; YouTube tự re-encode khi upload.)
    cmd = [
        ff, "-y",
        "-nostdin",
        "-loop", "1", "-framerate", "2", "-i", image_path,
        "-i", audio_path,
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage",
        # GOP lớn: ảnh tĩnh giống hệt nhau -> P-frame gần như rỗng -> file rất nhỏ.
        "-crf", "26", "-pix_fmt", "yuv420p", "-vf", vf, "-g", "240",
        "-c:a", "copy",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    log("  Đang ghép ảnh + audio thành video...")
    res = subprocess.run(
        cmd, check=False, capture_output=True, text=True, **_spawn_kwargs()
    )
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
