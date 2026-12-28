import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyrics_format import Word
from transcribe import _split_into_groups, find_large_gaps, _format_mmss, _looks_like_hallucination


def test_split_into_groups_returns_single_group_when_within_limit():
    words = [Word(str(i), i * 300) for i in range(5)]
    groups = _split_into_groups(words, max_words_per_group=7)
    assert len(groups) == 1
    assert len(groups[0].words) == 5


def test_split_into_groups_splits_evenly_when_over_limit():
    # 実機で報告された事例の再現: 間が詰まって1セグメントにまとまった14単語。
    starts = [53300, 53860, 54400, 54580, 54820, 55120, 55460,
              55620, 55880, 56280, 56560, 56740, 57100, 57340]
    texts = ["Walking", "down", "the", "road", "I", "see", "a",
             "light", "in", "the", "window", "over", "there", "again"]
    words = [Word(t, s) for t, s in zip(texts, starts)]

    groups = _split_into_groups(words, max_words_per_group=7)
    assert len(groups) == 2
    assert all(len(g.words) <= 7 for g in groups)
    assert sum(len(g.words) for g in groups) == 14


def test_split_into_groups_avoids_lopsided_split():
    # 8単語/上限7 は 7+1 ではなく 4+4 のような均等な分割が望ましい。
    words = [Word(str(i), i * 100) for i in range(8)]
    groups = _split_into_groups(words, max_words_per_group=7)
    assert len(groups) == 2
    sizes = sorted(len(g.words) for g in groups)
    assert sizes == [4, 4]


def test_split_into_groups_empty_input():
    assert _split_into_groups([], max_words_per_group=7) == []


def test_find_large_gaps_detects_gap_between_groups():
    from lyrics_format import LyricsGroup

    groups = [
        LyricsGroup(words=[Word("a", 1000)]),
        LyricsGroup(words=[Word("b", 3000)]),   # 2秒差 -> 閾値未満
        LyricsGroup(words=[Word("c", 5500)]),    # 2.5秒差 -> 閾値未満
        LyricsGroup(words=[Word("d", 25000)]),   # 約19.5秒差 -> 検出されるはず
    ]
    gaps = find_large_gaps(groups, threshold_ms=4000)
    assert gaps == [(5500, 25000)]


def test_looks_like_hallucination_detects_known_patterns():
    assert _looks_like_hallucination("作詞・作曲・編曲　初音ミク")
    assert _looks_like_hallucination("ご視聴ありがとうございました")


def test_looks_like_hallucination_does_not_flag_normal_lyrics():
    assert not _looks_like_hallucination("Slowly shifting, gently drifting")
    assert not _looks_like_hallucination("今日はいい天気だね")


def test_format_mmss():
    assert _format_mmss(0) == "00:00.000"
    assert _format_mmss(65500) == "01:05.500"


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
