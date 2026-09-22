"""歌詞グループから \\k カラオケタグ付きASS字幕(テキスト)を生成する。"""
from __future__ import annotations

import config
from lyrics_format import LyricsGroup


def _escape_ass_text(text: str) -> str:
    return text.replace("{", "\\{").replace("}", "\\}")


def _format_ass_time(ms: int) -> str:
    ms = max(0, ms)
    cs_total = round(ms / 10)
    hours, rem = divmod(cs_total, 360000)
    minutes, rem = divmod(rem, 6000)
    seconds, centis = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _build_dialogue_line(group: LyricsGroup, lead_in_ms: int) -> str:
    words = group.words
    if not words:
        raise ValueError("空のグループにはDialogue行を生成できません")
    first, last = words[0], words[-1]
    if last.end_ms is None:
        raise ValueError(
            "Word.end_ms が未設定です。build_ass_from_lyrics の前に "
            "lyrics_format.assign_end_times を呼んでください。"
        )

    line_start = max(0, first.start_ms - lead_in_ms)
    lead_gap_ms = first.start_ms - line_start

    parts: list[str] = []
    if lead_gap_ms > 0:
        # 実際の歌唱が始まる前に行を表示しておくための空セグメント。
        # ハイライトは開始しないが、行自体はこの分だけ早く画面に出る。
        parts.append(f"{{\\k{round(lead_gap_ms / 10)}}}")
    for word in words:
        if word.end_ms is None:
            raise ValueError("Word.end_ms が未設定の単語があります")
        dur_ms = max(0, word.end_ms - word.start_ms)
        parts.append(f"{{\\k{round(dur_ms / 10)}}}{_escape_ass_text(word.text)} ")

    text = "".join(parts).rstrip()
    start_ts = _format_ass_time(line_start)
    end_ts = _format_ass_time(last.end_ms)
    return f"Dialogue: 0,{start_ts},{end_ts},Karaoke,,0,0,0,,{text}"


def build_ass_from_lyrics(
    groups: list[LyricsGroup],
    video_width: int = 1920,
    video_height: int = 1080,
    font_name: str = config.ASS_FONT_NAME,
    font_size: int = config.ASS_FONT_SIZE,
    fill_color: str = config.ASS_FILL_COLOR,
    base_color: str = config.ASS_BASE_COLOR,
    outline_color: str = config.ASS_OUTLINE_COLOR,
    back_color: str = config.ASS_BACK_COLOR,
    lead_in_ms: int = config.ASS_LEAD_IN_MS,
) -> str:
    """歌詞グループ(要 assign_end_times 済み)からASS字幕テキスト全体を組み立てる。

    PrimaryColour=fill_color(歌唱済み), SecondaryColour=base_color(未歌唱) という
    libassの \\k カラオケタグの標準的な色割り当てに従う。
    """
    header = f"""[Script Info]
Title: karaoke-maker generated
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,{font_name},{font_size},{fill_color},{base_color},{outline_color},{back_color},1,0,0,0,100,100,0,0,1,2,1,2,10,10,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [_build_dialogue_line(g, lead_in_ms) for g in groups if g.words]
    return header + "\n".join(lines) + "\n"
