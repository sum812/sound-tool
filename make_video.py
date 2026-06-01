"""Ghép một ảnh tĩnh + file MP3 thành video MP4 (dùng cho YouTube)."""
import os
import subprocess


def _ffmpeg(ffmpeg_dir, name="ffmpeg"):
    return os.path.join(ffmpeg_dir, name) if ffmpeg_dir else name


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
        "-loop", "1", "-framerate", "2", "-i", image_path,
        "-i", audio_path,
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage",
        # GOP lớn: ảnh tĩnh giống hệt nhau -> P-frame gần như rỗng -> file rất nhỏ.
        "-crf", "26", "-pix_fmt", "yuv420p", "-vf", vf, "-g", "240",
        "-c:a", "copy",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    try:
        log("  Đang ghép ảnh + audio thành video...")
        subprocess.run(cmd, check=True, capture_output=True)
        log(f"  🎬 Đã xuất video: {os.path.basename(out_path)}")
        return out_path
    except subprocess.CalledProcessError as ex:
        err = (ex.stderr or b"").decode("utf-8", "ignore")[-500:]
        log(f"  ⚠ Lỗi ffmpeg khi ghép video: {err}")
        return None
