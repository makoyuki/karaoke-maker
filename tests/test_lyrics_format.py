import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyrics_format import (
    Word,
    LyricsGroup,
    format_timestamp,
    parse_timestamp,
    parse_lyrics_text,
    render_lyrics_text,
    assign_end_times,
    group_time_range,
    shift_timestamps,
)


def test_format_and_parse_timestamp_roundtrip():
    for ms in [0, 500, 1000, 12340, 61999, 359999]:
        assert parse_timestamp(format_timestamp(ms)) == ms


def test_parse_timestamp_rejects_bad_format():
    for bad in ["12.340", "1:2.340", "abc", "[12:34.560]"]:
        try:
            parse_timestamp(bad)
        except ValueError:
            continue
        raise AssertionError(f"不正な形式が例外を出さなかった: {bad!r}")


def test_parse_lyrics_text_groups_and_comments():
    text = (
        "# header comment\n"
        "# more comment\n"
        "\n"
        "[00:01.000] Hello\n"
        "[00:01.500] world\n"
        "\n"
        "\n"
        "[00:03.000] how\n"
        "[00:03.200] are\n"
        "[00:03.400] you\n"
    )
    groups = parse_lyrics_text(text)
    assert len(groups) == 2
    assert [w.text for w in groups[0].words] == ["Hello", "world"]
    assert [w.text for w in groups[1].words] == ["how", "are", "you"]
    assert groups[0].words[0].start_ms == 1000
    assert groups[1].words[-1].start_ms == 3400


def test_write_then_parse_roundtrip():
    groups = [
        LyricsGroup(words=[Word("Hello", 1000), Word("world", 1500)]),
        LyricsGroup(words=[Word("again", 4000)]),
    ]
    text = render_lyrics_text(groups, header_comment="test header\nsecond line")
    reparsed = parse_lyrics_text(text)
    assert len(reparsed) == 2
    assert [w.text for w in reparsed[0].words] == ["Hello", "world"]
    assert reparsed[1].words[0].start_ms == 4000


def test_assign_end_times_within_group():
    groups = [LyricsGroup(words=[Word("a", 1000), Word("b", 1500), Word("c", 2000)])]
    assign_end_times(groups, video_duration_ms=10000)
    assert groups[0].words[0].end_ms == 1500
    assert groups[0].words[1].end_ms == 2000


def test_assign_end_times_last_word_of_group_clamped_to_next_group():
    groups = [
        LyricsGroup(words=[Word("a", 1000)]),
        LyricsGroup(words=[Word("b", 1200)]),  # 200ms後に次グループが始まる
    ]
    assign_end_times(groups, video_duration_ms=10000, last_word_hold_ms=500)
    # 500msホールドしたいが次グループが1200msで始まるのでそこでクランプされる
    assert groups[0].words[0].end_ms == 1200


def test_assign_end_times_last_word_of_file_clamped_to_duration():
    groups = [LyricsGroup(words=[Word("a", 9800)])]
    assign_end_times(groups, video_duration_ms=10000, last_word_hold_ms=500)
    assert groups[0].words[0].end_ms == 10000


def test_group_time_range_padding_and_clamping():
    groups = [LyricsGroup(words=[Word("a", 1000), Word("b", 1300)])]
    assign_end_times(groups, video_duration_ms=10000)
    start, end = group_time_range(groups[0], pre_roll_ms=200, post_roll_ms=150, clamp_max_ms=10000)
    assert start == 800
    assert end == 1950


def test_group_time_range_does_not_go_below_zero():
    groups = [LyricsGroup(words=[Word("a", 100)])]
    assign_end_times(groups, video_duration_ms=10000)
    start, _ = group_time_range(groups[0], pre_roll_ms=500, post_roll_ms=150, clamp_max_ms=10000)
    assert start == 0


def test_parse_explicit_end_range_syntax():
    text = "[01:00.240-01:03.500] Daydreamer\n"
    groups = parse_lyrics_text(text)
    w = groups[0].words[0]
    assert w.start_ms == 60240
    assert w.end_ms == 63500


def test_parse_rejects_end_not_after_start():
    try:
        parse_lyrics_text("[01:00.240-00:59.000] bad\n")
    except ValueError:
        return
    raise AssertionError("終了<=開始でも例外が出なかった")


def test_assign_end_times_respects_explicit_end():
    groups = [LyricsGroup(words=[Word("Daydreamer", 60240, end_ms=63500)])]
    assign_end_times(groups, video_duration_ms=70000, last_word_hold_ms=1200)
    assert groups[0].words[0].end_ms == 63500  # 500msホールドで上書きされない


def test_assign_end_times_still_clamps_explicit_end_to_next_group():
    groups = [
        LyricsGroup(words=[Word("Daydreamer", 60240, end_ms=99999)]),  # 明示値が過大
        LyricsGroup(words=[Word("next", 61000)]),
    ]
    assign_end_times(groups, video_duration_ms=100000)
    assert groups[0].words[0].end_ms == 61000  # 次グループ開始でクランプ


def test_shift_timestamps_positive_offset():
    groups = [LyricsGroup(words=[Word("a", 1000), Word("b", 1500)])]
    shift_timestamps(groups, 300)
    assert groups[0].words[0].start_ms == 1300
    assert groups[0].words[1].start_ms == 1800
    assert groups[0].words[0].end_ms is None  # 再計算が必要なためリセットされる


def test_shift_timestamps_negative_offset_clamps_at_zero():
    groups = [LyricsGroup(words=[Word("a", 100)])]
    shift_timestamps(groups, -300)
    assert groups[0].words[0].start_ms == 0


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
