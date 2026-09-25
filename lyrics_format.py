"""編集可能な歌詞タイミングファイルのパーサ/ライタ。

フォーマット:
    [MM:SS.mmm] word
空行は歌詞の表示行(グループ)の区切り。`#` で始まる行はコメントとして無視される。
ユーザーはタイムスタンプ部分はそのままに、各行の単語テキストだけを
聞き取り結果に合わせて修正することを想定している。

任意で、単語が実際にどこまで伸ばされて歌われているかを明示したい場合は
`[開始-終了]` の範囲形式も使える:
    [01:00.240-01:03.500] Daydreamer
これを指定すると、その単語の終了時刻は(自動推定ではなく)明示した値が使われる。
単独で長く伸ばして歌われる単語(特にグループ最後の単語)は、既定の自動推定
(次の単語の開始時刻、またはグループ最後なら固定のホールド時間)だと実際より
早く歌い終わったと判定されてボーカルダッキングが早く終わり、原音のボーカルが
そのぶん残ってしまうことがある。この記法はその場合の手動修正用。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_WORD_LINE_RE = re.compile(r"^\[(\d+:\d{2}\.\d{1,3})(?:-(\d+:\d{2}\.\d{1,3}))?\]\s?(.*)$")
_TIMESTAMP_RE = re.compile(r"^(\d+):(\d{2})\.(\d{1,3})$")


@dataclass
class Word:
    text: str
    start_ms: int
    end_ms: int | None = None


@dataclass
class LyricsGroup:
    words: list[Word] = field(default_factory=list)


def format_timestamp(ms: int) -> str:
    if ms < 0:
        raise ValueError(f"タイムスタンプは0以上である必要があります: {ms}")
    total_seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


def parse_timestamp(s: str) -> int:
    m = _TIMESTAMP_RE.match(s)
    if not m:
        raise ValueError(f"不正なタイムスタンプ形式です: {s!r}")
    minutes, seconds, millis_str = m.groups()
    millis = int(millis_str.ljust(3, "0"))
    return (int(minutes) * 60 + int(seconds)) * 1000 + millis


def parse_lyrics_file(path) -> list[LyricsGroup]:
    text = Path(path).read_text(encoding="utf-8")
    return parse_lyrics_text(text)


def parse_lyrics_text(text: str) -> list[LyricsGroup]:
    groups: list[LyricsGroup] = []
    current: list[Word] = []

    def flush() -> None:
        nonlocal current
        if current:
            groups.append(LyricsGroup(words=current))
            current = []

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            continue
        if stripped == "":
            flush()
            continue
        m = _WORD_LINE_RE.match(stripped)
        if not m:
            raise ValueError(f"歌詞行の形式が不正です: {raw_line!r}")
        start_str, end_str, word_text = m.groups()
        start_ms = parse_timestamp(start_str)
        end_ms = parse_timestamp(end_str) if end_str else None
        if end_ms is not None and end_ms <= start_ms:
            raise ValueError(
                f"終了時刻が開始時刻以前になっています: {raw_line!r}"
            )
        current.append(Word(text=word_text, start_ms=start_ms, end_ms=end_ms))
    flush()
    return groups


def write_lyrics_file(path, groups: list[LyricsGroup], header_comment: str = "") -> None:
    Path(path).write_text(render_lyrics_text(groups, header_comment), encoding="utf-8")


def render_lyrics_text(groups: list[LyricsGroup], header_comment: str = "") -> str:
    lines: list[str] = []
    if header_comment:
        for line in header_comment.splitlines():
            lines.append(f"# {line}" if line else "#")
        lines.append("")
    for i, group in enumerate(groups):
        for word in group.words:
            lines.append(f"[{format_timestamp(word.start_ms)}] {word.text}")
        if i != len(groups) - 1:
            lines.append("")
    return "\n".join(lines) + "\n"


def shift_timestamps(groups: list[LyricsGroup], offset_ms: int) -> None:
    """全単語の開始時刻を一律に offset_ms だけずらす(0未満にはクランプする)。

    音と字幕(カラオケの色送り)がAIの単語タイムスタンプの精度限界により
    一定方向に系統的にズレている場合の簡易補正用。offset_msが正なら遅く、
    負なら早くなる方向にずらす。assign_end_times を呼ぶ前に使うこと
    (end_msは開始時刻から再計算されるため)。
    """
    for group in groups:
        for word in group.words:
            word.start_ms = max(0, word.start_ms + offset_ms)
            word.end_ms = None


def assign_end_times(
    groups: list[LyricsGroup],
    video_duration_ms: int,
    last_word_hold_ms: int = 500,
) -> None:
    """各 Word.end_ms を埋める。

    - 歌詞ファイルで `[開始-終了]` 形式により終了時刻が明示されている単語は、
      その値を尊重し上書きしない(次グループの開始時刻でのクランプのみ行う)。
    - グループ内の単語(終了時刻未指定): 次の単語の開始時刻を終了時刻とする。
    - グループ最後の単語(終了時刻未指定): (開始 + last_word_hold_ms) を、
      次グループの開始時刻または動画終端でクランプした値とする
      (次の単語が存在せず無限に伸びるのを防ぐ)。
    """
    for group in groups:
        words = group.words
        for i, word in enumerate(words):
            if word.end_ms is not None:
                continue  # 歌詞ファイルで明示的に指定された終了時刻を尊重する
            if i < len(words) - 1:
                word.end_ms = words[i + 1].start_ms
            else:
                word.end_ms = min(word.start_ms + last_word_hold_ms, video_duration_ms)

    for i in range(len(groups) - 1):
        if not groups[i].words or not groups[i + 1].words:
            continue
        last_word = groups[i].words[-1]
        next_start = groups[i + 1].words[0].start_ms
        if last_word.end_ms is not None and last_word.end_ms > next_start:
            last_word.end_ms = next_start


def group_time_range(
    group: LyricsGroup,
    pre_roll_ms: int,
    post_roll_ms: int,
    clamp_max_ms: int,
) -> tuple[int, int]:
    """歌詞グループのボーカルダッキング対象時間窓(パディング込み)を返す。
    事前に assign_end_times を呼んで Word.end_ms を埋めておく必要がある。"""
    if not group.words:
        raise ValueError("空のグループには時間窓を計算できません")
    first, last = group.words[0], group.words[-1]
    if last.end_ms is None:
        raise ValueError("Word.end_ms が未設定です。先に assign_end_times を呼んでください。")
    start = max(0, first.start_ms - pre_roll_ms)
    end = min(clamp_max_ms, last.end_ms + post_roll_ms)
    return start, end
