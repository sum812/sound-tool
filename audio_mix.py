"""Chèn ngẫu nhiên vài bài nhạc của người dùng vào đoạn 70-80% của audio chính.

Kết quả: [phần đầu tới mốc ~70-80%] + [N bài nhạc ngẫu nhiên] + [phần còn lại].
Dùng ffmpeg concat filter (chuẩn hoá 44.1kHz stereo rồi nối) -> ghép mượt dù các
file khác định dạng/bitrate.
"""
import os
import random
import subprocess

import procutil

AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma")


def list_songs(folder):
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(AUDIO_EXTS):
            out.append(os.path.join(folder, name))
    return out


def _ffmpeg(ffmpeg_dir, name="ffmpeg"):
    return os.path.join(ffmpeg_dir, name) if ffmpeg_dir else name


def insert_songs(main_audio, main_duration, music_dir, n_songs, out_path,
                 ffmpeg_dir=None, pos_range=(0.70, 0.80), log=print):
    """Chèn `n_songs` bài ngẫu nhiên từ `music_dir` vào ~70-80% audio chính.

    Trả về out_path nếu có chèn; trả về main_audio nếu không có nhạc / lỗi.
    """
    songs = list_songs(music_dir)
    if not songs or n_songs <= 0:
        return main_audio
    if not main_duration or main_duration <= 0:
        log("  ⚠ Không rõ độ dài audio — bỏ qua chèn nhạc.")
        return main_audio

    pick = random.sample(songs, min(n_songs, len(songs)))
    t = round(random.uniform(*pos_range) * main_duration, 2)
    log(f"  🎵 Chèn {len(pick)} bài vào mốc {t:.0f}s (~{t/main_duration*100:.0f}%): "
        + ", ".join(os.path.basename(p) for p in pick))

    fmt = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    inputs = ["-i", main_audio]
    for p in pick:
        inputs += ["-i", p]

    fc = [
        f"[0:a]asplit=2[m1][m2]",
        f"[m1]atrim=0:{t},asetpts=PTS-STARTPTS,{fmt}[a0]",
        f"[m2]atrim=start={t},asetpts=PTS-STARTPTS,{fmt}[a1]",
    ]
    seg = ["[a0]"]
    for i in range(len(pick)):
        fc.append(f"[{i+1}:a]{fmt}[s{i}]")
        seg.append(f"[s{i}]")
    seg.append("[a1]")
    n = len(pick) + 2
    fc.append("".join(seg) + f"concat=n={n}:v=0:a=1[out]")

    cmd = [_ffmpeg(ffmpeg_dir), "-y", *inputs,
           "-filter_complex", ";".join(fc), "-map", "[out]",
           "-c:a", "libmp3lame", "-b:a", "192k", out_path]
    try:
        subprocess.run(cmd, check=True, capture_output=True,
                       **procutil.spawn_kwargs())
        return out_path
    except subprocess.CalledProcessError as ex:
        err = (ex.stderr or b"").decode("utf-8", "ignore")[-400:]
        log(f"  ⚠ Lỗi chèn nhạc (giữ audio gốc): {err}")
        return main_audio
