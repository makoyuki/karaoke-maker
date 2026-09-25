"""karaoke-maker 共通設定・パス解決。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# --- ASR (歌詞の自動書き起こし) ---
WHISPER_MODEL_SIZE = "large-v3"

# --- ボーカル分離 ---
DEMUCS_MODEL = "htdemucs_ft"

# --- 音声ミキシング (歌詞区間のみボーカルを下げるダッキング処理) ---
CROSSFADE_MS = 200        # 原音<->インストゥルメンタル切り替えのクロスフェード長
PRE_ROLL_MS = 200         # 歌唱開始よりどれだけ早くボーカルを下げ始めるか
POST_ROLL_MS = 150        # 歌唱終了後どれだけ経ってからボーカルを戻し始めるか
LAST_WORD_HOLD_MS = 500   # 歌詞グループ最後の単語のハイライトを保持する時間

# --- カラオケ字幕(ASS)の見た目 ---
ASS_FONT_NAME = "Arial"
ASS_FONT_SIZE = 48
ASS_FILL_COLOR = "&H0000FFFF"     # 歌唱済み(ハイライト): 黄色
ASS_BASE_COLOR = "&H00FFFFFF"     # 未歌唱: 白
ASS_OUTLINE_COLOR = "&H00000000"  # 黒縁取り
ASS_BACK_COLOR = "&H80000000"     # 半透明の影
ASS_LEAD_IN_MS = 500              # 実際に歌われる前から行を表示し始めるリード時間


@dataclass
class Paths:
    video: Path
    cache_dir: Path
    audio_wav: Path
    instrumental_wav: Path
    vocals_wav: Path
    lyrics_draft: Path
    ass_file: Path
    mixed_audio: Path
    video_subtitled: Path
    output_video: Path


def resolve_paths(video_path) -> Paths:
    """動画パスから、このプロジェクトが使う中間/出力ファイルのパスを導出する。"""
    video = Path(video_path)
    cache_dir = video.parent / f"{video.stem}.karaoke_cache"
    return Paths(
        video=video,
        cache_dir=cache_dir,
        audio_wav=cache_dir / "audio.wav",
        instrumental_wav=cache_dir / "instrumental.wav",
        vocals_wav=cache_dir / "vocals.wav",
        lyrics_draft=video.parent / f"{video.stem}.lyrics.txt",
        ass_file=cache_dir / "karaoke.ass",
        mixed_audio=cache_dir / "mixed_audio.wav",
        video_subtitled=cache_dir / "video_subtitled.mp4",
        output_video=video.parent / f"{video.stem}.karaoke.mp4",
    )
