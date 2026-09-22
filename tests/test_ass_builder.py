import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyrics_format import Word, LyricsGroup, assign_end_times
from ass_builder import build_ass_from_lyrics, _format_ass_time, _escape_ass_text


def test_format_ass_time():
    assert _format_ass_time(0) == "0:00:00.00"
    assert _format_ass_time(1500) == "0:00:01.50"
    assert _format_ass_time(61250) == "0:01:01.25"
    assert _format_ass_time(3661000) == "1:01:01.00"


def test_escape_ass_text():
    assert _escape_ass_text("a{b}c") == "a\\{b\\}c"
    assert _escape_ass_text("plain") == "plain"


def test_build_ass_contains_style_and_events_sections():
    groups = [LyricsGroup(words=[Word("Hello", 1000), Word("world", 1500)])]
    assign_end_times(groups, video_duration_ms=5000)
    ass_text = build_ass_from_lyrics(groups, video_width=1280, video_height=720)
    assert "[Script Info]" in ass_text
    assert "PlayResX: 1280" in ass_text
    assert "PlayResY: 720" in ass_text
    assert "[V4+ Styles]" in ass_text
    assert "[Events]" in ass_text
    assert "Style: Karaoke," in ass_text


def test_build_ass_karaoke_tags_and_durations():
    groups = [LyricsGroup(words=[Word("Hello", 1000), Word("world", 1500)])]
    assign_end_times(groups, video_duration_ms=5000)
    # Hello: 1000-1500ms(=50cs), world: 1500-2000ms(=50cs, last-word-holdでクランプ)
    ass_text = build_ass_from_lyrics(groups, lead_in_ms=0)
    dialogue_line = [l for l in ass_text.splitlines() if l.startswith("Dialogue:")][0]
    assert "\\k50}Hello" in dialogue_line
    assert "\\k50}world" in dialogue_line


def test_build_ass_lead_in_adds_initial_k_segment():
    groups = [LyricsGroup(words=[Word("Hi", 2000)])]
    assign_end_times(groups, video_duration_ms=5000, last_word_hold_ms=500)
    ass_text = build_ass_from_lyrics(groups, lead_in_ms=500)
    dialogue_line = [l for l in ass_text.splitlines() if l.startswith("Dialogue:")][0]
    # 500msのリード時間 => 先頭に空の\k50セグメントが入り、行の開始は1500ms
    assert dialogue_line.count("{\\k50}") >= 1
    assert dialogue_line.startswith("Dialogue: 0,0:00:01.50,")


def test_build_ass_raises_without_end_times():
    groups = [LyricsGroup(words=[Word("Hi", 1000)])]  # assign_end_times未呼び出し
    try:
        build_ass_from_lyrics(groups)
    except ValueError:
        return
    raise AssertionError("end_ms未設定でも例外が出なかった")


def _run_all() -> None:
    import traceback

    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK   {name}")
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    _run_all()
