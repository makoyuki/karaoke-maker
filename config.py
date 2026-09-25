"""karaoke-maker 共通設定・パス解決。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# --- ASR (歌詞の自動書き起こし) ---
WHISPER_MODEL_SIZE = "large-v3"
# faster-whisperの既定(0.6)だと、曲終盤のフェードアウト等で小さくなったボーカルを
# 「無音/非音声」と誤判定して読み飛ばすことが実機で確認されたため、緩めている
# (無音判定の確信度がこの値を超えない限りスキップしないようにする)。
WHISPER_NO_SPEECH_THRESHOLD = 0.9
# 上記でno_speech_thresholdを緩めた副作用として、前奏・間奏(楽器のみ)の区間で
# Whisperが「もっともらしい」文章をでっち上げる幻覚(hallucination)が実機で
# 確認された(日本語曲で「作詞・作曲・編曲・初音ミク」等、Whisperで頻発することが
# 知られている定型幻覚パターンが実際に出現)。word_timestamps=True使用時、
# この長さ(秒)を超える無音区間で幻覚が疑われる場合にスキップするfaster-whisper
# 側の専用機能。
WHISPER_HALLUCINATION_SILENCE_THRESHOLD_SEC = 2.0
# 上記だけでは防げない場合の安全網。この一覧のいずれかを含むセグメントは
# 丸ごと幻覚と判断して除外する(既知のWhisper定型幻覚パターン。曲によって
# 別のパターンが出た場合はこの一覧に追記する)。
WHISPER_HALLUCINATION_PHRASES = [
    "作詞", "作曲", "編曲", "初音ミク",
    "ご視聴ありがとう", "字幕", "チャンネル登録", "高評価",
]
# faster-whisperの既定(2.4)は、デコード結果のテキストが繰り返しの多い(圧縮率が
# 高い)場合に幻覚と判断してセグメントを破棄する仕組みだが、実際に繰り返しの多い
# 掛け声・フレーズ(「ドイ、ドイドイ、ツクドイ...」等)を歌っている場合、これが
# 正規の歌詞であっても幻覚と誤判定され、音声分離自体は成功しているのに書き起こし
# 結果には一切現れない、という事象が実機で確認された。緩めることでこの種の
# 正当な繰り返しコンテンツを通すようにする(その分、本物の幻覚(無意味な繰り返し)を
# 通してしまうリスクは上がるが、WHISPER_HALLUCINATION_PHRASESによる既知パターンの
# 除外や、condition_on_previous_text=Falseによる抑制と合わせて運用する想定)。
WHISPER_COMPRESSION_RATIO_THRESHOLD = 4.0
# この長さ(ms)以上、単語が検出されない区間があった場合、間奏等ではなく
# ASRが歌声を読み飛ばした可能性を歌詞ドラフトファイルに警告として書き出す。
GAP_WARNING_THRESHOLD_MS = 4000
# 歌詞の表示行(グループ)の無音間隔ベースの区切りだけでは、元の歌詞で複数行に
# 分かれている部分が(間が詰まって歌われたことで)1グループに混ざり、字幕が
# 画面からはみ出すほど長くなることが実機で確認された。無音間隔が閾値未満でも、
# この単語数を超えたら強制的にグループを分割する。
MAX_WORDS_PER_GROUP = 7

# --- ボーカル分離 ---
DEMUCS_MODEL = "htdemucs_ft"

# --- 音声ミキシング (歌詞区間のみボーカルを下げるダッキング処理) ---
CROSSFADE_MS = 200        # 原音<->インストゥルメンタル切り替えのクロスフェード長
PRE_ROLL_MS = 200         # 歌唱開始よりどれだけ早くボーカルを下げ始めるか
POST_ROLL_MS = 150        # 歌唱終了後どれだけ経ってからボーカルを戻し始めるか
LAST_WORD_HOLD_MS = 1200  # 歌詞グループ最後の単語のハイライト/ダッキングを保持する時間。
                          # 実機で「グループ最後の単語が長く伸ばして歌われるとこの
                          # 時間で打ち切られ、原音のボーカルが残る」事象が確認されたため
                          # 500msから拡大。それでも足りない場合は歌詞ファイル側で
                          # [開始-終了]形式により該当単語の終了時刻を明示指定できる
                          # (lyrics_format.pyのモジュールdocstring参照)。

# --- カラオケ字幕(ASS)の見た目 ---
# Windows標準搭載のフォントで、日本語(かな漢字)・英語の両方を問題なく描画できる。
# Arial等の英語圏フォントは日本語グリフを持たないため、日本語歌詞では文字が
# 表示されない(いわゆる文字化け/tofu)。日英どちらの曲でも共通して使えるよう、
# 言語ごとに切り替える設計ではなくこの1フォントに統一している。
ASS_FONT_NAME = "Yu Gothic"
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
