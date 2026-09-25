"""フェーズ2 CLI: 目視確認・修正済みの歌詞ファイルから最終的なカラオケ動画を生成する。

使い方:
    python build_karaoke.py <video> [lyrics_file]

lyrics_file を省略した場合は transcribe.py が出力した "<video>.lyrics.txt" を使う。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import config
import ffmpeg_utils
import lyrics_format
import ass_builder
import subtitle_burner
import audio_mixer
import separate_vocals


def main() -> None:
    parser = argparse.ArgumentParser(description="編集済み歌詞ファイルからカラオケ動画を生成します")
    parser.add_argument("video", help="元の動画ファイル")
    parser.add_argument("lyrics", nargs="?", default=None, help="編集済み歌詞ファイル (省略時は <video>.lyrics.txt)")
    parser.add_argument("--crossfade-ms", type=int, default=config.CROSSFADE_MS)
    parser.add_argument("--pre-roll-ms", type=int, default=config.PRE_ROLL_MS)
    parser.add_argument("--post-roll-ms", type=int, default=config.POST_ROLL_MS)
    parser.add_argument(
        "--offset-ms", type=int, default=0,
        help="字幕(カラオケ色送り)とボーカルダッキングのタイミングを全体で一律にずらす"
             "補正値(ミリ秒)。音より字幕が早い(先行している)場合は正の値、"
             "遅い場合は負の値を指定する。例: --offset-ms 200",
    )
    args = parser.parse_args()

    video_path = Path(args.video)
    if not video_path.exists():
        print(f"動画ファイルが見つかりません: {video_path}")
        sys.exit(1)

    paths = config.resolve_paths(video_path)
    lyrics_path = Path(args.lyrics) if args.lyrics else paths.lyrics_draft
    if not lyrics_path.exists():
        print(f"歌詞ファイルが見つかりません: {lyrics_path}")
        print("先に transcribe.py を実行し、生成された歌詞ファイルを確認・修正してください。")
        sys.exit(1)

    paths.cache_dir.mkdir(parents=True, exist_ok=True)

    print("=== 1/6: 動画の長さを取得 ===")
    duration_ms = ffmpeg_utils.probe_duration_ms(video_path)

    print("=== 2/6: 歌詞ファイルを読み込み ===")
    groups = lyrics_format.parse_lyrics_file(lyrics_path)
    if not groups:
        print("歌詞ファイルに有効な行がありません。")
        sys.exit(1)
    if args.offset_ms:
        lyrics_format.shift_timestamps(groups, args.offset_ms)
    lyrics_format.assign_end_times(groups, duration_ms, last_word_hold_ms=config.LAST_WORD_HOLD_MS)

    print("=== 3/6: 音声を抽出 (未抽出の場合) ===")
    if not paths.audio_wav.exists():
        ffmpeg_utils.extract_audio(video_path, paths.audio_wav)

    print("=== 4/6: ボーカル分離 (キャッシュ済みならスキップ) ===")
    instrumental_path, _vocals_path = separate_vocals.separate_stems(paths.audio_wav, paths.cache_dir)

    print("=== 5/6: 歌詞区間のみボーカルを下げた音声を合成 ===")
    windows_ms = [
        lyrics_format.group_time_range(g, args.pre_roll_ms, args.post_roll_ms, duration_ms)
        for g in groups
    ]
    audio_mixer.build_mixed_audio(
        paths.audio_wav, instrumental_path, windows_ms, paths.mixed_audio,
        crossfade_ms=args.crossfade_ms,
    )

    print("=== 6/6: カラオケ字幕を焼き込み、音声を差し替え ===")
    width, height = ffmpeg_utils.probe_video_size(video_path)
    ass_text = ass_builder.build_ass_from_lyrics(groups, video_width=width, video_height=height)
    paths.ass_file.write_text(ass_text, encoding="utf-8")

    subtitle_burner.burn_subtitles(video_path, paths.ass_file, paths.video_subtitled)
    subtitle_burner.mux_audio(paths.video_subtitled, paths.mixed_audio, paths.output_video)

    print(f"完成: {paths.output_video}")


if __name__ == "__main__":
    main()
