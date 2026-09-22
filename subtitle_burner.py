"""ffmpegでのカラオケ字幕(ASS)焼き込みと、音声トラックの差し替え。"""
from __future__ import annotations

from pathlib import Path

import ffmpeg_utils


def burn_subtitles(video_path, ass_path, out_path) -> Path:
    """動画にASSカラオケ字幕を焼き込む(音声は元のまま維持する)。"""
    ass_arg = ffmpeg_utils.escape_ffmpeg_filter_path(Path(ass_path).resolve())
    vf = f"ass={ass_arg}"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_utils.run_ffmpeg([
        "-y", "-i", str(video_path),
        "-vf", vf,
        "-c:a", "copy",
        "-c:v", "libx264", "-crf", "18",
        str(out_path),
    ])
    return out_path


def mux_audio(video_path, audio_path, out_path) -> Path:
    """字幕焼き込み済み動画の映像に、ボーカルダッキング済み音声を差し替えて結合する。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_utils.run_ffmpeg([
        "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
        "-shortest",
        str(out_path),
    ])
    return out_path
