"""ffmpeg/ffprobe まわりの共通ユーティリティ。"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


def escape_ffmpeg_filter_path(path) -> str:
    """subtitles/assフィルタの引数として安全に渡せるようパスを変換する。

    (video_translator/subtitle_adder.py から移植)
    このフィルタは独自の':'区切りパーサーを持ち、汎用のシングルクォートや
    "\\:" (バックスラッシュ1つ)によるエスケープが効かず、ドライブレターの
    ':'でパスが分割されて次の引数に誤って割り当てられる不具合が実機のffmpegで
    確認されている。"\\\\:" (バックスラッシュ2つ)でのみ正しく1文字のコロンとして
    扱われる。
    """
    normalized = str(path).replace("\\", "/")
    return normalized.replace(":", "\\\\:")


def find_ffmpeg() -> str:
    """カレントディレクトリの ffmpeg/ffmpeg(.exe) を優先し、なければPATH上のものを使う。"""
    local = Path("ffmpeg") / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if local.exists():
        return str(local)
    return "ffmpeg"


def find_ffprobe() -> str:
    local = Path("ffmpeg") / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if local.exists():
        return str(local)
    return "ffprobe"


def run_ffmpeg(args: list[str]) -> subprocess.CompletedProcess:
    """`args` を ffmpeg のオプション列として実行する(先頭にバイナリ名は含めない)。"""
    cmd = [find_ffmpeg()] + args
    print(f"実行: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        print(result.stderr)
        raise RuntimeError(f"ffmpegの実行に失敗しました (code={result.returncode})")
    return result


def probe_duration_ms(path) -> int:
    cmd = [
        find_ffprobe(), "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffprobeの実行に失敗しました: {result.stderr}")
    data = json.loads(result.stdout)
    return int(round(float(data["format"]["duration"]) * 1000))


def probe_video_size(path) -> tuple[int, int]:
    cmd = [
        find_ffprobe(), "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "json", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"ffprobeの実行に失敗しました: {result.stderr}")
    data = json.loads(result.stdout)
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"])


def extract_audio(video_path, out_wav_path) -> Path:
    """動画から可逆(PCM)のWAV音声を抽出する。ASR・ボーカル分離の両方の入力として使う。"""
    out_wav_path = Path(out_wav_path)
    out_wav_path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(["-y", "-i", str(video_path), "-vn", "-acodec", "pcm_s24le", str(out_wav_path)])
    return out_wav_path
